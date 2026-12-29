"""``python -m coding_agent.backend`` entry point (TASK-011).

Parses minimal backend-only arguments and hands off to
:func:`coding_agent.backend.runtime.run_backend`. The default ``hashcode``
CLI is unchanged; this module exists for the OpenTUI frontend, which launches
the backend as::

    python -m coding_agent.backend [--session ID | --new-session]

Stdout carries only JSONL protocol frames; diagnostics go to stderr.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m coding_agent.backend",
        description=(
            "Run the HashCode agent as a JSONL backend process for the "
            "OpenTUI frontend. Protocol frames go to stdout; diagnostics "
            "go to stderr."
        ),
    )
    session_group = parser.add_mutually_exclusive_group()
    session_group.add_argument(
        "--session",
        metavar="ID",
        help="resume or create a persistent session with this ID",
    )
    session_group.add_argument(
        "--new-session",
        action="store_true",
        help="start a new persistent session",
    )
    parser.add_argument(
        "--persist-sessions",
        action="store_true",
        help="enable persistent session checkpoints for this run",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    if not effective_argv:
        session_id = os.environ.get("HASHCODE_BACKEND_SESSION_ID")
        new_session = os.environ.get("HASHCODE_BACKEND_NEW_SESSION") == "1"
        if session_id:
            effective_argv.extend(("--session", session_id))
        elif new_session:
            effective_argv.append("--new-session")
    args = parser.parse_args(effective_argv)
    from .runtime import BackendOptions, run_backend

    return run_backend(
        options=BackendOptions(
            session_id=args.session,
            new_session=args.new_session,
            persist_sessions=args.persist_sessions,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
