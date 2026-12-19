"""T-005 regression tests for retry configuration and metadata-only retry events."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call, patch

from coding_agent import config, events
from coding_agent import llm as llm_module
from coding_agent.cli import create_initial_state
from coding_agent.events import read_events, reset_session_id, set_session_id
from coding_agent.llm import LLMClient
from coding_agent.state import AgentState, initial_task_state


class _TransientError(Exception):
    status_code = 503


class _PermanentError(Exception):
    status_code = 400


class _SequenceCompletions:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    def create(self, **kwargs: object) -> object:
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _response(content: str = "ok") -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=[]),
                finish_reason="stop",
            )
        ]
    )


def _client_with(
    outcomes: list[object],
) -> tuple[LLMClient, _SequenceCompletions]:
    client = LLMClient(api_key="test-key", model="test-model")
    completions = _SequenceCompletions(outcomes)
    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=completions)
    )
    return client, completions


class RetryConfigurationTests(unittest.TestCase):
    def test_config_max_retries_drives_state_defaults_and_initial_state(self) -> None:
        self.assertEqual(config.MAX_RETRIES, 5)
        self.assertEqual(AgentState().max_retries, 5)
        self.assertEqual(initial_task_state()["max_retries"], 5)
        self.assertEqual(create_initial_state()["max_retries"], 5)

        with patch.object(config, "MAX_RETRIES", 2):
            self.assertEqual(AgentState().max_retries, 2)
            self.assertEqual(initial_task_state()["max_retries"], 2)
            self.assertEqual(create_initial_state()["max_retries"], 2)

        self.assertEqual(AgentState().max_retries, 5)

    def test_explicit_initial_state_max_retries_override_is_respected(self) -> None:
        with patch.object(config, "MAX_RETRIES", 2):
            state = initial_task_state(max_retries=7)

        self.assertEqual(state["max_retries"], 7)


class LLMRetryMetadataTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.log_path = Path(self._temp.name) / "events.jsonl"
        path_patch = patch.object(events, "EVENTS_LOG_PATH", self.log_path)
        path_patch.start()
        self.addCleanup(path_patch.stop)
        session_token = set_session_id(None)
        self.addCleanup(reset_session_id, session_token)
        run_token = events._RUN_ID.set(None)
        self.addCleanup(events._RUN_ID.reset, run_token)

    def _events(self) -> list[dict]:
        return read_events(self.log_path)

    def test_transient_retry_success_emits_metadata_without_prompt_or_secret(self) -> None:
        error = _TransientError("rate limited for sk-secret-token-123456")
        client, completions = _client_with([error, _response("recovered")])

        with (
            patch.object(llm_module, "LLM_MAX_RETRIES", 2),
            patch.object(llm_module, "LLM_RETRY_BASE_DELAY", 0.5),
            patch.object(llm_module.time, "sleep") as sleep,
        ):
            result = client.chat(
                [{"role": "user", "content": "SECRET_PROMPT_TEXT"}],
                temperature=0.1,
            )

        self.assertEqual(result, "recovered")
        self.assertEqual(completions.calls, 2)
        sleep.assert_called_once_with(0.5)

        records = self._events()
        types = [record["type"] for record in records]
        self.assertEqual(types, ["llm_retry"])
        retry = records[0]
        self.assertEqual(retry["attempt"], 1)
        self.assertEqual(retry["max_retries"], 2)
        self.assertEqual(retry["delay"], 0.5)
        self.assertEqual(retry["error_type"], "_TransientError")
        self.assertIn("run_id", retry)
        raw_log = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("SECRET_PROMPT_TEXT", raw_log)
        self.assertNotIn("sk-secret-token", raw_log)
        self.assertNotIn("recovered", raw_log)

    def test_transient_retry_exhaustion_emits_attempts_and_reraises_provider_error(
        self,
    ) -> None:
        errors = [
            _TransientError("rate limit one"),
            _TransientError("rate limit two"),
            _TransientError("rate limit three"),
        ]
        client, completions = _client_with(list(errors))

        with (
            patch.object(llm_module, "LLM_MAX_RETRIES", 2),
            patch.object(llm_module, "LLM_RETRY_BASE_DELAY", 0.5),
            patch.object(llm_module.time, "sleep") as sleep,
            self.assertRaises(_TransientError) as raised,
        ):
            client.chat([{"role": "user", "content": "hello"}])

        self.assertIs(raised.exception, errors[-1])
        self.assertEqual(completions.calls, 3)
        self.assertEqual(sleep.call_args_list, [call(0.5), call(1.0)])

        retry_records = [
            record
            for record in self._events()
            if record["type"] == "llm_retry"
        ]
        self.assertEqual(
            [record["attempt"] for record in retry_records],
            [1, 2],
        )
        self.assertEqual(
            [record["delay"] for record in retry_records],
            [0.5, 1.0],
        )
        self.assertTrue(
            all(record["max_retries"] == 2 for record in retry_records)
        )
        self.assertTrue(
            all(
                record["error_type"] == "_TransientError"
                for record in retry_records
            )
        )

        exhausted = [
            record
            for record in self._events()
            if record["type"] == "llm_retry_exhausted"
        ]
        self.assertEqual(len(exhausted), 1)
        self.assertEqual(exhausted[0]["attempt"], 3)
        self.assertEqual(exhausted[0]["max_retries"], 2)
        self.assertEqual(exhausted[0]["error_type"], "_TransientError")
        self.assertNotIn("delay", exhausted[0])

    def test_non_transient_error_raises_immediately_without_retry_events(self) -> None:
        error = _PermanentError("bad request")
        client, completions = _client_with([error])

        with (
            patch.object(llm_module, "LLM_MAX_RETRIES", 2),
            patch.object(llm_module.time, "sleep") as sleep,
            self.assertRaises(_PermanentError) as raised,
        ):
            client.chat([{"role": "user", "content": "hello"}])

        self.assertIs(raised.exception, error)
        self.assertEqual(completions.calls, 1)
        sleep.assert_not_called()
        self.assertEqual(
            [
                record
                for record in self._events()
                if str(record["type"]).startswith("llm_retry")
            ],
            [],
        )

    def test_retry_event_hook_failure_never_breaks_success_or_exhaustion(self) -> None:
        success_client, success_completions = _client_with(
            [_TransientError("temporary outage"), _response("ok")]
        )
        exhaust_client, exhaust_completions = _client_with(
            [
                _TransientError("temporary outage one"),
                _TransientError("temporary outage two"),
            ]
        )

        with (
            patch.object(
                llm_module,
                "emit_event",
                side_effect=RuntimeError("logging unavailable"),
            ),
            patch.object(llm_module, "LLM_MAX_RETRIES", 1),
            patch.object(llm_module, "LLM_RETRY_BASE_DELAY", 0.25),
            patch.object(llm_module.time, "sleep") as sleep,
        ):
            self.assertEqual(
                success_client.chat([{"role": "user", "content": "hello"}]),
                "ok",
            )
            with self.assertRaises(_TransientError):
                exhaust_client.chat([{"role": "user", "content": "hello"}])

        self.assertEqual(success_completions.calls, 2)
        self.assertEqual(exhaust_completions.calls, 2)
        self.assertEqual(sleep.call_args_list, [call(0.25), call(0.25)])


if __name__ == "__main__":
    unittest.main()
