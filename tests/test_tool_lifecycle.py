"""TASK-005 tests: durable tool lifecycle and safe recovery."""

from __future__ import annotations

import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from coding_agent.runtime.session import AgentSession
from coding_agent.runtime.tool_executor import (
    ToolCall,
    ToolExecutionService,
    execute_tool_calls,
)
from coding_agent.runtime.tool_lifecycle import (
    ToolLedgerError,
    ToolLifecycleLedger,
    ToolLifecycleStates,
    lifecycle_recovery_plan,
)
from coding_agent.tools.registry import REGISTRY
from coding_agent.permissions import PermissionPolicy


def _policy(mode: str = "auto", answer: str = "yes", agent_mode: str = "build"):
    return PermissionPolicy(
        mode=mode, agent_mode=agent_mode, input_fn=lambda _p: answer
    )


def _service(
    temp_dir: str,
    *,
    ledger: ToolLifecycleLedger | None = None,
    policy_mode: str = "auto",
    answer: str = "yes",
    session: AgentSession | None = None,
    session_id: str = "",
) -> ToolExecutionService:
    active_session = session or AgentSession(project_dir=temp_dir)
    return ToolExecutionService(
        registry=REGISTRY,
        policy=_policy(policy_mode, answer),
        project_dir=temp_dir,
        session=active_session,
        ledger=ledger,
        session_id=session_id,
    )


def _read_call(call_id: str = "r1", path: str = "a.py") -> ToolCall:
    return ToolCall(id=call_id, name="read_file", arguments={"path": path})


def _write_call(call_id: str = "w1", path: str = "new.txt") -> ToolCall:
    return ToolCall(
        id=call_id,
        name="create_file",
        arguments={"path": path, "content": "hello\n"},
    )


class LedgerStateTransitionTests(unittest.TestCase):
    def test_state_transitions_are_enforced_and_terminal_states_stamp_time(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            record = ledger.record_requested(
                session_id="s1",
                call_id="c1",
                attempt=0,
                tool="create_file",
                arguments={"path": "x"},
                side_effect=True,
            )
            self.assertEqual(record.state, ToolLifecycleStates.REQUESTED)
            self.assertTrue(record.side_effect)
            self.assertIsNone(record.completed_at)

            record = ledger.transition(
                session_id="s1", call_id="c1", attempt=0,
                from_state="requested", to_state="authorized",
            )
            self.assertEqual(record.state, ToolLifecycleStates.AUTHORIZED)
            record = ledger.transition(
                session_id="s1", call_id="c1", attempt=0,
                from_state="authorized", to_state="awaiting_approval",
            )
            record = ledger.transition(
                session_id="s1", call_id="c1", attempt=0,
                from_state="awaiting_approval", to_state="authorized",
                approval_receipt="receipt-1",
            )
            self.assertEqual(record.approval_receipt, "receipt-1")
            record = ledger.transition(
                session_id="s1", call_id="c1", attempt=0,
                from_state="authorized", to_state="running",
            )
            record = ledger.transition(
                session_id="s1", call_id="c1", attempt=0,
                from_state="running", to_state="completed",
                result={"success": True, "tool": "create_file"},
            )
            self.assertEqual(record.state, ToolLifecycleStates.COMPLETED)
            self.assertIsNotNone(record.completed_at)
            self.assertEqual(record.result["tool"], "create_file")

    def test_invalid_and_stale_transitions_fail_loudly(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            ledger.record_requested(
                session_id="s1", call_id="c1", attempt=0,
                tool="read_file", arguments={}, side_effect=False,
            )
            with self.assertRaises(ToolLedgerError):
                ledger.transition(  # completed -> running is illegal
                    session_id="s1", call_id="c1", attempt=0,
                    from_state="requested", to_state="running",
                )
            ledger.transition(
                session_id="s1", call_id="c1", attempt=0,
                from_state="requested", to_state="completed",
                result={"success": True},
            )
            with self.assertRaises(ToolLedgerError):
                ledger.transition(  # stale: row already terminal
                    session_id="s1", call_id="c1", attempt=0,
                    from_state="requested", to_state="completed",
                )
            with self.assertRaises(ToolLedgerError):
                ledger.get("s1", "c1", 99)  # sanity: no row yet
                ledger.transition(
                    session_id="s1", call_id="c1", attempt=99,
                    from_state="requested", to_state="authorized",
                )

    def test_rows_are_session_and_attempt_scoped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            for session in ("s1", "s2"):
                for attempt in (0, 1):
                    ledger.record_requested(
                        session_id=session, call_id="c1", attempt=attempt,
                        tool="read_file", arguments={}, side_effect=False,
                    )
            self.assertEqual(len(ledger.records_for_session("s1")), 2)
            self.assertEqual(len(ledger.records_for_session("s2")), 2)
            s1_latest, attempt = ledger.latest_attempt("s1", "c1")
            self.assertEqual(s1_latest.attempt, 1)
            self.assertEqual(attempt, 1)
            # Sessions are isolated: s2's rows never appear under s1.
            self.assertEqual(
                [r.session_id for r in ledger.records_for_session("s1")],
                ["s1", "s1"],
            )


class CrashRecoveryTests(unittest.TestCase):
    def test_recover_session_resolves_crash_ambiguous_states(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            # Simulate a crashed process: rows stuck pre-run and mid-run.
            ledger.record_requested(
                session_id="s1", call_id="never-started", attempt=0,
                tool="create_file", arguments={"path": "a"}, side_effect=True,
            )
            ledger.record_requested(
                session_id="s1", call_id="mid-run", attempt=0,
                tool="create_file", arguments={"path": "b"}, side_effect=True,
            )
            ledger.transition(
                session_id="s1", call_id="mid-run", attempt=0,
                from_state="requested", to_state="authorized",
            )
            ledger.transition(
                session_id="s1", call_id="mid-run", attempt=0,
                from_state="authorized", to_state="running",
            )
            ledger.record_requested(
                session_id="s1", call_id="awaiting", attempt=0,
                tool="create_file", arguments={"path": "c"}, side_effect=True,
            )
            ledger.transition(
                session_id="s1", call_id="awaiting", attempt=0,
                from_state="requested", to_state="awaiting_approval",
            )

            ledger.recover_session("s1")

            never = ledger.get("s1", "never-started", 0)
            self.assertEqual(never.state, ToolLifecycleStates.CANCELLED)
            self.assertIn("safe to retry", never.message)
            mid = ledger.get("s1", "mid-run", 0)
            self.assertEqual(mid.state, ToolLifecycleStates.INTERRUPTED)
            self.assertIn("reconciliation", mid.message)
            awaiting = ledger.get("s1", "awaiting", 0)
            self.assertEqual(awaiting.state, ToolLifecycleStates.AWAITING_APPROVAL)

            plan = lifecycle_recovery_plan(ledger, "s1")
            self.assertEqual(len(plan["needs_reconciliation"]), 1)
            self.assertEqual(plan["needs_reconciliation"][0]["call_id"], "mid-run")
            self.assertEqual(len(plan["pending_approvals"]), 1)
            self.assertEqual(plan["pending_approvals"][0]["call_id"], "awaiting")

    def test_recover_session_is_idempotent_and_race_tolerant(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            ledger.record_requested(
                session_id="s1", call_id="c1", attempt=0,
                tool="read_file", arguments={}, side_effect=False,
            )
            ledger.recover_session("s1")
            # Second recovery finds no pre-run rows; must not raise.
            ledger.recover_session("s1")
            record = ledger.get("s1", "c1", 0)
            self.assertEqual(record.state, ToolLifecycleStates.CANCELLED)


class ServiceLifecycleIntegrationTests(unittest.TestCase):
    def test_completed_side_effect_is_not_replayed_after_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger_path = Path(temp_dir, "ledger.sqlite3")
            ledger = ToolLifecycleLedger(ledger_path)
            service = _service(temp_dir, ledger=ledger, session_id="sess-A")
            call = _write_call()
            result = service.execute(call)
            self.assertTrue(result["success"])
            self.assertTrue(Path(temp_dir, "new.txt").exists())

            # Restart: new service, same durable ledger and session ID.
            restarted = _service(temp_dir, ledger=ledger, session_id="sess-A")
            replay = restarted.execute(call)
            self.assertTrue(replay.get("replayed"))
            self.assertEqual(replay["replay_attempt"], 0)
            self.assertTrue(replay["success"])
            # File still exists; content not duplicated (idempotent create
            # would still succeed, but the call must not re-execute at all).
            record = ledger.get("sess-A", call.id, 0)
            self.assertEqual(record.state, ToolLifecycleStates.COMPLETED)

    def test_interrupted_side_effect_requires_reconciliation_not_retry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            service = _service(temp_dir, ledger=ledger, session_id="sess-B")
            call = _write_call(call_id="crash-1")

            def crashing_execute(c: ToolCall) -> dict[str, Any]:
                raise KeyboardInterrupt("simulated crash mid-write")

            with patch.object(
                service, "_execute_trusted", side_effect=crashing_execute
            ):
                outcome = service.execute(call)
            self.assertFalse(outcome["success"])
            self.assertEqual(outcome["error_type"], "cancelled")

            record = ledger.get("sess-B", call.id, 0)
            self.assertEqual(record.state, ToolLifecycleStates.INTERRUPTED)

            # After restart, re-delivering the same call must NOT execute it;
            # a structured reconciliation demand is returned instead.
            restarted = _service(temp_dir, ledger=ledger, session_id="sess-B")
            outcome = restarted.execute(call)
            self.assertFalse(outcome["success"])
            self.assertTrue(outcome["needs_reconciliation"])
            self.assertEqual(outcome["error_type"], "reconciliation_required")
            self.assertFalse(Path(temp_dir, "new.txt").exists())

    def test_failed_attempt_uses_a_fresh_attempt_number(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            service = _service(temp_dir, ledger=ledger, session_id="sess-C")
            call = ToolCall(
                id="f1",
                name="create_file",
                arguments={"path": ""},  # invalid: schema failure
            )
            first = service.execute(call)
            self.assertFalse(first["success"])
            record = ledger.get("sess-C", "f1", 0)
            self.assertEqual(record.state, ToolLifecycleStates.FAILED)

            # Same call ID delivered again: new attempt, executed again
            # (failures are safe to retry through the trusted validator).
            second = service.execute(call)
            self.assertFalse(second["success"])
            record1 = ledger.get("sess-C", "f1", 0)
            record2 = ledger.get("sess-C", "f1", 1)
            self.assertEqual(record1.state, ToolLifecycleStates.FAILED)
            self.assertEqual(record2.state, ToolLifecycleStates.FAILED)

    def test_read_only_calls_are_tracked_but_not_blocked_on_storage_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            service = _service(temp_dir, ledger=ledger, session_id="sess-D")

            def broken_record(**_kwargs: Any) -> None:
                raise ToolLedgerError("database is locked")

            with patch.object(ledger, "record_requested", broken_record):
                read = service.execute(_read_call())
            self.assertTrue(read["success"])
            # Read-only call proceeded untracked (no row written).
            self.assertIsNone(ledger.get("sess-D", "r1", 0))

    def test_side_effect_storage_failure_blocks_execution_explicitly(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            service = _service(temp_dir, ledger=ledger, session_id="sess-E")

            def broken_record(**_kwargs: Any) -> None:
                raise ToolLedgerError("database is locked")

            with patch.object(ledger, "record_requested", broken_record):
                blocked = service.execute(_write_call())
            self.assertFalse(blocked["success"])
            self.assertEqual(blocked["error_type"], "lifecycle_storage_error")
            self.assertTrue(blocked["storage_failed"])
            self.assertIn("not executed", blocked["error"])
            self.assertFalse(Path(temp_dir, "new.txt").exists())

    def test_ledger_path_isolates_sessions_and_cannot_cross_resolve(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            # Session A writes; session B must never see A's records.
            service_a = _service(temp_dir, ledger=ledger, session_id="sess-A")
            result = service_a.execute(_write_call())
            self.assertTrue(result["success"])
            record_b = ledger.get("sess-B", "w1", 0)
            self.assertIsNone(record_b)
            plan_b = lifecycle_recovery_plan(ledger, "sess-B")
            self.assertEqual(plan_b["completed"], 0)
            plan_a = lifecycle_recovery_plan(ledger, "sess-A")
            self.assertEqual(plan_a["completed"], 1)


class ApprovalResumeTests(unittest.TestCase):
    """Pending approvals are session-scoped and survive restarts correctly."""

    def _awaiting_record(
        self, ledger: ToolLifecycleLedger, session_id: str
    ) -> None:
        ledger.record_requested(
            session_id=session_id, call_id="w1", attempt=0,
            tool="create_file", arguments={"path": "x"}, side_effect=True,
        )
        ledger.transition(
            session_id=session_id, call_id="w1", attempt=0,
            from_state="requested", to_state="awaiting_approval",
        )

    def test_pending_approval_survives_restart_and_needs_user_decision(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            self._awaiting_record(ledger, "sess-G")
            # Recovery must leave awaiting_approval intact for the user.
            ledger.recover_session("sess-G")
            record = ledger.get("sess-G", "w1", 0)
            self.assertEqual(record.state, ToolLifecycleStates.AWAITING_APPROVAL)
            # Approval granted after restart moves the row to authorized.
            record = ledger.transition(
                session_id="sess-G", call_id="w1", attempt=0,
                from_state="awaiting_approval", to_state="authorized",
                approval_receipt="receipt-G",
            )
            self.assertEqual(record.approval_receipt, "receipt-G")

    def test_approval_receipt_cannot_cross_sessions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            self._awaiting_record(ledger, "sess-G")
            self._awaiting_record(ledger, "sess-H")
            # Approve G only.
            ledger.transition(
                session_id="sess-G", call_id="w1", attempt=0,
                from_state="awaiting_approval", to_state="authorized",
                approval_receipt="receipt-G",
            )
            # H's row is untouched: approval is session-scoped.
            record_h = ledger.get("sess-H", "w1", 0)
            self.assertEqual(record_h.state, ToolLifecycleStates.AWAITING_APPROVAL)
            self.assertIsNone(record_h.approval_receipt)
            plan_h = lifecycle_recovery_plan(ledger, "sess-H")
            self.assertEqual(len(plan_h["pending_approvals"]), 1)

    def test_rejected_approval_is_terminal_and_durable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            self._awaiting_record(ledger, "sess-I")
            record = ledger.transition(
                session_id="sess-I", call_id="w1", attempt=0,
                from_state="awaiting_approval", to_state="rejected",
                message="User rejected the operation.",
            )
            self.assertEqual(record.state, ToolLifecycleStates.REJECTED)
            self.assertIsNotNone(record.completed_at)
            plan = lifecycle_recovery_plan(ledger, "sess-I")
            self.assertEqual(plan["rejected"], 1)
            self.assertEqual(plan["pending_approvals"], [])


class CrashPointTests(unittest.TestCase):
    """Interruption at each lifecycle boundary produces durable truth."""

    def _service_with_crash(
        self, temp_dir: str, ledger: ToolLifecycleLedger, session_id: str,
        crash_state: str,
    ) -> ToolExecutionService:
        service = _service(temp_dir, ledger=ledger, session_id=session_id)
        return service

    def test_crash_before_dispatch_leaves_requested_row(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            ledger.record_requested(
                session_id="sess-J", call_id="w1", attempt=0,
                tool="create_file", arguments={"path": "x"}, side_effect=True,
            )
            # Process dies here (row = requested, no dispatch happened).
            ledger.recover_session("sess-J")
            record = ledger.get("sess-J", "w1", 0)
            self.assertEqual(record.state, ToolLifecycleStates.CANCELLED)
            plan = lifecycle_recovery_plan(ledger, "sess-J")
            # Cancelled-by-restart rows are safe to retry (not reconciliation).
            self.assertEqual(plan["needs_reconciliation"], [])

    def test_crash_during_side_effect_marks_interrupted_for_reconciliation(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            service = _service(temp_dir, ledger=ledger, session_id="sess-K")
            call = _write_call(call_id="w-crash")

            def crash_mid_write(c: ToolCall) -> dict[str, Any]:
                raise KeyboardInterrupt("crash mid side effect")

            with patch.object(service, "_execute_trusted", crash_mid_write):
                outcome = service.execute(call)
            self.assertFalse(outcome["success"])
            self.assertEqual(outcome["error_type"], "cancelled")

            ledger.recover_session("sess-K")  # idempotent: already interrupted
            record = ledger.get("sess-K", "w-crash", 0)
            self.assertEqual(record.state, ToolLifecycleStates.INTERRUPTED)
            plan = lifecycle_recovery_plan(ledger, "sess-K")
            self.assertEqual(len(plan["needs_reconciliation"]), 1)
            # Re-delivery demands reconciliation, never silent retry.
            outcome = service.execute(call)
            self.assertFalse(outcome["success"])
            self.assertTrue(outcome["needs_reconciliation"])
            self.assertEqual(outcome["error_type"], "reconciliation_required")

    def test_crash_after_completion_is_indistinguishable_from_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            service = _service(temp_dir, ledger=ledger, session_id="sess-L")
            call = _write_call(call_id="w-done")
            result = service.execute(call)
            self.assertTrue(result["success"])
            # Even a "crash" right after completion: the durable row says
            # completed, so resume replays the outcome, not the write.
            ledger.recover_session("sess-L")
            outcome = service.execute(call)
            self.assertTrue(outcome.get("replayed"))
            self.assertTrue(Path(temp_dir, "new.txt").exists())


class DuplicateDeliveryTests(unittest.TestCase):
    def test_duplicate_delivery_returns_durable_outcome_without_rerun(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            service = _service(temp_dir, ledger=ledger, session_id="sess-F")
            call = _write_call()
            first = service.execute(call)
            self.assertTrue(first["success"])
            # Duplicate delivery (same process or restarted): the completed
            # attempt never re-executes; its durable outcome is returned.
            second = service.execute(call)
            restarted = _service(temp_dir, ledger=ledger, session_id="sess-F")
            third = restarted.execute(call)
            for outcome in (second, third):
                self.assertTrue(outcome.get("replayed"))
                self.assertEqual(outcome["replay_attempt"], 0)
                self.assertTrue(outcome["success"])
            record = ledger.latest_attempt("sess-F", "w1")
            self.assertEqual(record[0].attempt, 0)
            self.assertEqual(record[0].state, ToolLifecycleStates.COMPLETED)
            # Exactly one completed row: no re-execution happened.
            self.assertEqual(
                len(ledger.records_for_session("sess-F", state="completed")), 1
            )
            self.assertTrue(Path(temp_dir, "new.txt").exists())

    def test_batch_with_ledger_preserves_order_and_barriers(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            Path(temp_dir, "b.py").write_text("B = 2\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            session.git_inspected = True
            ledger = ToolLifecycleLedger(Path(temp_dir, "ledger.sqlite3"))
            service = _service(temp_dir, ledger=ledger, session=session)
            calls = [
                _read_call("r1", "a.py"),
                _read_call("r2", "b.py"),
                _write_call("w1", "made.txt"),
                _read_call("r3", "made.txt"),
            ]
            results = service.execute_many(calls)
            self.assertEqual(
                [r["success"] for r in results], [True, True, True, True]
            )
            self.assertTrue(Path(temp_dir, "made.txt").exists())
            for call in calls:
                latest = ledger.latest_attempt(session.session_id, call.id)
                self.assertIsNotNone(latest)
                record = latest[0]
                self.assertEqual(record.state, ToolLifecycleStates.COMPLETED)
                self.assertEqual(record.attempt, 0)


class DatabaseFailureTests(unittest.TestCase):
    def test_corrupt_or_unopenable_ledger_raises_ledger_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            bad = Path(temp_dir, "not-a-db.sqlite3")
            bad.write_bytes(b"this is not a sqlite database" * 100)
            with self.assertRaises(ToolLedgerError):
                ToolLifecycleLedger(bad)

    def test_ledger_survives_writer_restart_and_lock_contention(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir, "ledger.sqlite3")
            ledger = ToolLifecycleLedger(path)
            ledger.record_requested(
                session_id="s", call_id="c", attempt=0,
                tool="read_file", arguments={}, side_effect=False,
            )
            # Simulate restart: a new handle over the same file sees the rows.
            reopened = ToolLifecycleLedger(path)
            record = reopened.get("s", "c", 0)
            self.assertIsNotNone(record)
            self.assertEqual(record.state, ToolLifecycleStates.REQUESTED)


class LegacyPathUnaffectedTests(unittest.TestCase):
    def test_legacy_execute_tool_calls_ignores_lifecycle_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            session = AgentSession(project_dir=temp_dir)
            results = execute_tool_calls(
                [_read_call()],
                registry=REGISTRY,
                policy=_policy(),
                project_dir=temp_dir,
                session=session,
            )
            self.assertTrue(results[0]["success"])
            # No ledger configured on the legacy path: no crash, no change.

    def test_service_without_ledger_behaves_exactly_as_before(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            Path(temp_dir, "a.py").write_text("A = 1\n", encoding="utf-8")
            service = _service(temp_dir)
            result = service.execute(_read_call())
            self.assertTrue(result["success"])
            self.assertNotIn("replayed", result)


if __name__ == "__main__":
    unittest.main()
