from __future__ import annotations

import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from coding_agent.agent_factory import AgentFactory
from coding_agent.graph.builder import build_checkpoint_saver
from coding_agent.model_config import AgentConfig, ModelSettings


class _RecordingChatModel(BaseChatModel):
    response: str
    seen_messages: list[list[str]] = []

    @property
    def _llm_type(self) -> str:
        return "thread-session-test-model"

    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        self.seen_messages.append(
            [str(getattr(message, "content", "")) for message in messages]
        )
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.response))])


class AgentThreadSessionTests(unittest.TestCase):
    def _factory(self) -> AgentFactory:
        return AgentFactory(
            AgentConfig(
                model=ModelSettings(
                    provider="test-fake",
                    model="thread-session-test",
                    streaming=False,
                    max_retries=0,
                )
            )
        )

    def test_new_runs_get_uuid_threads_and_run_config_thread_is_preserved(self) -> None:
        factory = self._factory()
        first = factory.run("first", model=_RecordingChatModel(response="one"))
        second = factory.run("second", model=_RecordingChatModel(response="two"))
        self.assertEqual(str(uuid.UUID(first.thread_id)), first.thread_id)
        self.assertEqual(str(uuid.UUID(second.thread_id)), second.thread_id)
        self.assertNotEqual(first.thread_id, second.thread_id)

        resumed = factory.run(
            "third",
            model=_RecordingChatModel(response="three"),
            run_config={"configurable": {"thread_id": "chosen-session"}},
        )
        self.assertEqual(resumed.thread_id, "chosen-session")

    def test_sqlite_threads_isolate_history_resume_after_reopen_and_delete(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "sessions.sqlite3"
            factory = self._factory()
            first_saver = build_checkpoint_saver(database)
            session_a = str(uuid.uuid4())
            session_b = str(uuid.uuid4())

            first = factory.run(
                "A_ONLY_SENTINEL", model=_RecordingChatModel(response="A first"),
                checkpointer=first_saver, thread_id=session_a,
            )
            second = factory.run(
                "B_ONLY_SENTINEL", model=_RecordingChatModel(response="B first"),
                checkpointer=first_saver, thread_id=session_b,
            )
            self.assertEqual(first.thread_id, session_a)
            self.assertEqual(second.thread_id, session_b)
            self.assertTrue(first_saver.has_thread(session_a))
            self.assertTrue(first_saver.has_thread(session_b))

            reopened_saver = build_checkpoint_saver(database)
            resumed = factory.run(
                "A resumed request", model=_RecordingChatModel(response="A resumed"),
                checkpointer=reopened_saver, thread_id=session_a,
            )
            rendered = "\n".join(str(message.content) for message in resumed.messages)
            self.assertIn("A_ONLY_SENTINEL", rendered)
            self.assertIn("A resumed request", rendered)
            self.assertNotIn("B_ONLY_SENTINEL", rendered)
            self.assertEqual(resumed.thread_id, session_a)

            reopened_saver.delete_thread(session_a)
            self.assertFalse(reopened_saver.has_thread(session_a))
            self.assertTrue(reopened_saver.has_thread(session_b))

    def test_simultaneous_threads_do_not_share_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            saver = build_checkpoint_saver(Path(temp_dir) / "sessions.sqlite3")
            factory = self._factory()
            inputs = [(str(uuid.uuid4()), f"THREAD_{index}_SENTINEL") for index in range(4)]

            def invoke(item: tuple[str, str]) -> tuple[str, list[str]]:
                thread_id, request = item
                result = factory.run(
                    request,
                    model=_RecordingChatModel(response=f"reply {request}"),
                    checkpointer=saver,
                    thread_id=thread_id,
                )
                return result.thread_id, [str(message.content) for message in result.messages]

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(invoke, inputs))
            self.assertEqual({thread_id for thread_id, _ in results}, {item[0] for item in inputs})
            for (thread_id, sentinel), (result_thread, messages) in zip(inputs, results, strict=True):
                self.assertEqual(result_thread, thread_id)
                rendered = "\n".join(messages)
                self.assertIn(sentinel, rendered)
                for other_thread, other_sentinel in inputs:
                    if other_thread != thread_id:
                        self.assertNotIn(other_sentinel, rendered)


if __name__ == "__main__":
    unittest.main()
