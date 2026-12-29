"""Opt-in fake LLM for a manual installed-Windows-Terminal TASK-029 run.

Copy this file to a temporary directory outside the checkout, set that
directory as PYTHONPATH, and set HASHCODE_TASK29_FAKE_LLM=1 before launching
the installed hashcode-opentui.exe. Python imports this module in the backend
child as well as the launcher; patching the launcher process is harmless.
"""

from __future__ import annotations

import json
import os
import sys


if os.environ.get("HASHCODE_TASK29_FAKE_LLM") == "1":
    from coding_agent.graph import nodes

    class _Task29FakeLLM:
        def chat(self, _messages, **_kwargs) -> str:
            return "TASK-029 fake response."

        def stream_chat(self, _messages, *, on_content, **_kwargs) -> str:
            chunks = ("TASK-029 ", "fake response.")
            for chunk in chunks:
                on_content(chunk)
            return "".join(chunks)

        def chat_with_tools(self, messages, _tools, **_kwargs) -> dict:
            latest_user_index = next(
                (
                    index
                    for index in range(len(messages) - 1, -1, -1)
                    if messages[index].get("role") == "user"
                ),
                -1,
            )
            latest_user_text = (
                str(messages[latest_user_index].get("content") or "").casefold()
                if latest_user_index >= 0
                else ""
            )
            is_create_request = (
                "create a new python file" in latest_user_text
                and "task29-created.py" in latest_user_text
            )
            tool_result_seen = any(
                message.get("role") == "tool"
                for message in messages[latest_user_index + 1 :]
            )

            if is_create_request and not tool_result_seen:
                return {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "task29-create-file",
                            "name": "create_file",
                            "arguments": json.dumps(
                                {
                                    "path": "task29-created.py",
                                    "content": "VALUE = 42\n",
                                }
                            ),
                        }
                    ],
                }
            if is_create_request:
                return {
                    "content": "Created task29-created.py with VALUE = 42.",
                    "tool_calls": [],
                }
            return {
                "content": "TASK-029 fake response.",
                "tool_calls": [],
            }

    _fake_llm = _Task29FakeLLM()
    nodes.LLMClient = lambda *_args, **_kwargs: _fake_llm
    sys.stderr.write("[TASK-029] deterministic fake LLM enabled\n")
