"""Backend console entrypoint startup argument coverage."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from coding_agent.backend import __main__ as backend_cli


class BackendCliTests(unittest.TestCase):
    def test_initial_session_environment_is_used_without_restart_arguments(
        self,
    ) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "HASHCODE_BACKEND_SESSION_ID": "resume-1",
                    "HASHCODE_BACKEND_NEW_SESSION": "",
                },
                clear=False,
            ),
            patch("coding_agent.backend.runtime.run_backend", return_value=0) as run,
        ):
            self.assertEqual(backend_cli.main([]), 0)

        options = run.call_args.kwargs["options"]
        self.assertEqual(options.session_id, "resume-1")
        self.assertFalse(options.new_session)

    def test_explicit_restart_arguments_override_initial_environment(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "HASHCODE_BACKEND_SESSION_ID": "resume-1",
                    "HASHCODE_BACKEND_NEW_SESSION": "",
                },
                clear=False,
            ),
            patch("coding_agent.backend.runtime.run_backend", return_value=0) as run,
        ):
            self.assertEqual(backend_cli.main(["--new-session"]), 0)

        options = run.call_args.kwargs["options"]
        self.assertIsNone(options.session_id)
        self.assertTrue(options.new_session)


if __name__ == "__main__":
    unittest.main(verbosity=2)
