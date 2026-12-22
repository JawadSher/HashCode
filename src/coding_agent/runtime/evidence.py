"""Versioned, bounded read-through evidence cache for safe read-only results.

The :class:`EvidenceStore` caches deterministic read-only tool results keyed by
the canonical tool signature (name + sorted arguments) and validated against a
target fingerprint (resolved path, mtime, size, content hash) before being
served. A workspace generation counter is bumped on mutating tool execution so
stale evidence is never returned after edits, command runs, or external file
changes.

Only an explicit allowlist of safe, deterministic read tools is cached. Write,
execute, destructive, and web tools are never cached. Permission is always
evaluated by the runtime before any cache lookup, so denied or secret results
are never stored or served. Events are content-free (hit/miss/invalidate counts
only) and never log file bodies.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import TOOL_OUTPUT_MAX_CHARS
from ..permissions import is_secret_path
from ..tools.path_utils import resolve_project_path
from ..tools.text_io import read_text_file

# Explicit allowlist of safe, deterministic read-only tools whose results may be
# cached. Write, execute, destructive, and web tools are deliberately excluded.
# ``validate_syntax`` is excluded because its result depends on the in-memory
# ``content`` argument, not just the on-disk file.
CACHEABLE_TOOLS: frozenset[str] = frozenset(
    {
        "read_file",
        "read_file_lines",
        "search_in_file",
        "search_project",
        "find_function_or_class",
        "list_directory",
        "get_project_structure",
        "get_file_metadata",
        "detect_language",
        "check_python_syntax",
        "check_source_syntax",
        "get_file_diff",
        "git_status",
        "git_diff",
        "git_log",
    }
)

_DEFAULT_MAX_ENTRIES = 256
# Keep one bounded result envelope large enough for the runtime's per-result
# cap so evidence references can resolve even when the model-facing message is
# truncated more tightly (for example a custom session cap).
_DEFAULT_MAX_ENTRY_CHARS = max(4000, int(TOOL_OUTPUT_MAX_CHARS))
_MAX_DIRECTORY_ENTRIES = 2000
_SKIP_DIRECTORY_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
    }
)


def _norm_path(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


@dataclass(frozen=True)
class EvidenceFingerprint:
    """Fingerprint describing the on-disk state of a cacheable target."""

    resolved_path: str
    mtime_ns: int
    size: int
    content_hash: str | None = None  # sha256 of file content (bounded)

    @property
    def version(self) -> str:
        """Short deterministic version derived from the fingerprint."""
        raw = (
            f"{self.resolved_path}\0{self.mtime_ns}\0{self.size}\0"
            f"{self.content_hash or ''}"
        )
        return hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:16]


@dataclass
class EvidenceEntry:
    """One cached read-only tool result."""

    key: str
    ref: str
    tool: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    fingerprint: EvidenceFingerprint | None
    target_paths: tuple[str, ...]
    created_at: float
    generation: int
    project_dir: str = ""
    version: str = ""
    hit_count: int = 0


class EvidenceStore:
    """Bounded, versioned, thread-safe read-through cache for read-only results.

    Entries are evicted LRU-style when ``max_entries`` is exceeded. Individual
    entries are invalidated when their target path is mutated, and the whole
    store is invalidated (generation bump) after command execution that could
    modify files.
    """

    def __init__(
        self,
        *,
        max_entries: int = _DEFAULT_MAX_ENTRIES,
        max_entry_chars: int = _DEFAULT_MAX_ENTRY_CHARS,
    ) -> None:
        self.max_entries = max_entries
        self.max_entry_chars = max_entry_chars
        self._entries: dict[str, EvidenceEntry] = {}
        self._order: deque[str] = deque()
        self._lock = threading.RLock()
        self.generation = 0
        self._next_ref = 0
        self.hits = 0
        self.misses = 0
        self.invalidations = 0

    # -- key / fingerprint -------------------------------------------------

    @staticmethod
    def _canonical_key(tool: str, arguments: dict[str, Any]) -> str:
        normalized = json.dumps(arguments, sort_keys=True, default=str)
        return f"{tool}:{normalized}"

    def _target_paths(
        self, tool: str, arguments: dict[str, Any], project_dir: str
    ) -> tuple[str, ...]:
        """Resolve the on-disk paths this call depends on.

        Explicit path arguments are used when present. Project-wide reads with
        no path argument depend on the approved project root so mutations
        anywhere inside the project still invalidate them.
        """
        paths: list[str] = []
        for key in ("path", "working_directory"):
            value = arguments.get(key)
            if isinstance(value, str) and value:
                resolved, error = resolve_project_path(value, project_dir)
                if not error and resolved is not None:
                    paths.append(str(resolved))
        if paths:
            return tuple(paths)
        if arguments.get("path"):
            # An explicit path was supplied but could not be safely resolved.
            return ()
        resolved_root, error = resolve_project_path(".", project_dir)
        if error or resolved_root is None:
            return ()
        return (str(resolved_root),)

    @staticmethod
    def _has_secret_target(paths: tuple[str, ...]) -> bool:
        return any(is_secret_path(Path(path)) for path in paths)

    def _fingerprint_file(self, resolved_path: str) -> EvidenceFingerprint | None:
        """Fingerprint a single file path (stat + bounded content hash)."""
        try:
            stat = os.stat(resolved_path)
        except OSError:
            return None
        content_hash: str | None = None
        if os.path.isfile(resolved_path):
            try:
                text_file = read_text_file(resolved_path)
                content_hash = hashlib.sha256(
                    text_file.text.encode("utf-8", errors="replace")
                ).hexdigest()
            except OSError:
                content_hash = None
        return EvidenceFingerprint(
            resolved_path=resolved_path,
            mtime_ns=stat.st_mtime_ns,
            size=stat.st_size,
            content_hash=content_hash,
        )

    def _directory_digest(self, resolved_path: str) -> str:
        """Bounded recursive digest of a directory tree's metadata."""
        hasher = hashlib.sha256()

        def _feed(prefix: str, stat_result: os.stat_result) -> None:
            hasher.update(
                f"{prefix}\0{stat_result.st_size}\0{stat_result.st_mtime_ns}\n".encode(
                    "utf-8", errors="replace"
                )
            )

        # Track repository metadata that changes without touching a source file.
        git_dir = os.path.join(resolved_path, ".git")
        if os.path.isdir(git_dir):
            for name in ("HEAD", "index", "packed-refs", "ORIG_HEAD"):
                meta = os.path.join(git_dir, name)
                try:
                    _feed(f".git/{name}", os.stat(meta))
                except OSError:
                    pass
        count = 0
        for root, dirs, files in os.walk(resolved_path, followlinks=False):
            dirs[:] = sorted(
                name
                for name in dirs
                if name not in _SKIP_DIRECTORY_NAMES
                and not os.path.islink(os.path.join(root, name))
            )
            rel_root = os.path.relpath(root, resolved_path)
            for name in sorted(files):
                if count >= _MAX_DIRECTORY_ENTRIES:
                    return hasher.hexdigest()
                full = os.path.join(root, name)
                rel = name if rel_root == "." else os.path.join(rel_root, name)
                try:
                    _feed(rel, os.stat(full))
                except OSError:
                    continue
                count += 1
        return hasher.hexdigest()

    def _fingerprint_directory(self, resolved_path: str) -> EvidenceFingerprint | None:
        """Fingerprint a directory (stat + bounded tree metadata digest)."""
        try:
            stat = os.stat(resolved_path)
        except OSError:
            return None
        return EvidenceFingerprint(
            resolved_path=resolved_path,
            mtime_ns=stat.st_mtime_ns,
            size=stat.st_size,
            content_hash=self._directory_digest(resolved_path),
        )

    def _fingerprint(
        self, tool: str, arguments: dict[str, Any], project_dir: str
    ) -> EvidenceFingerprint | None:
        paths = self._target_paths(tool, arguments, project_dir)
        if not paths:
            return None
        resolved = paths[0]
        if os.path.isdir(resolved):
            return self._fingerprint_directory(resolved)
        return self._fingerprint_file(resolved)

    def current_version(
        self, tool: str, arguments: dict[str, Any], project_dir: str
    ) -> str | None:
        """Return a content-free metadata version for a cacheable call target.

        The version is derived from the same resolved target path and stat
        metadata used by :class:`EvidenceFingerprint` (plus a bounded metadata
        digest for directories), but never reads file contents. It is therefore
        safe to call before permission evaluation for repetition/stagnation
        tracking. Secret, outside-project, or missing targets return ``None``.
        """
        if tool not in CACHEABLE_TOOLS:
            return None
        paths = self._target_paths(tool, arguments, project_dir)
        if not paths or self._has_secret_target(paths):
            return None
        resolved = paths[0]
        try:
            stat = os.stat(resolved)
        except OSError:
            return None
        content_hash: str | None = None
        if os.path.isdir(resolved):
            content_hash = self._directory_digest(resolved)
        fingerprint = EvidenceFingerprint(
            resolved_path=resolved,
            mtime_ns=stat.st_mtime_ns,
            size=stat.st_size,
            content_hash=content_hash,
        )
        return fingerprint.version

    # -- store operations --------------------------------------------------

    def lookup(
        self, tool: str, arguments: dict[str, Any], project_dir: str
    ) -> dict[str, Any] | None:
        """Return a cached result envelope if still valid, else ``None``.

        Permission is evaluated by the caller before this is invoked, so denied
        or secret results are never served from cache. The returned envelope is
        a copy annotated with ``cache_hit`` and ``cache_source`` metadata; no
        file bodies are logged by this method.
        """
        if tool not in CACHEABLE_TOOLS:
            return None
        with self._lock:
            key = self._canonical_key(tool, arguments)
            entry = self._entries.get(key)
            if entry is None:
                self.misses += 1
                return None
            if self._has_secret_target(entry.target_paths):
                self._evict_locked(key)
                self.misses += 1
                return None
            # Validate fingerprint freshness against the current on-disk state.
            current = self._fingerprint(tool, arguments, project_dir)
            if (
                current is None
                or entry.fingerprint is None
                or current != entry.fingerprint
            ):
                self._evict_locked(key)
                self.misses += 1
                return None
            entry.hit_count += 1
            self.hits += 1
            self._order.remove(key)
            self._order.append(key)
            cached = copy.deepcopy(entry.result)
            cached["cache_hit"] = True
            cached["cache_source"] = "evidence_store"
            cached["duration_ms"] = 0
            cached["evidence_ref"] = entry.ref
            cached["evidence_version"] = entry.version
            return cached

    def store(
        self,
        tool: str,
        arguments: dict[str, Any],
        project_dir: str,
        result: dict[str, Any],
    ) -> str | None:
        """Cache a successful read-only result and return its evidence ref."""
        if tool not in CACHEABLE_TOOLS:
            return None
        if not isinstance(result, dict) or not result.get("success"):
            return None
        result_body = result.get("result")
        if result_body is None:
            return None
        # Bound the size of cached results so large outputs cannot bloat the store.
        try:
            serialized = json.dumps(result_body, default=str)
        except TypeError, ValueError:
            return None
        if len(serialized) > self.max_entry_chars:
            return None
        with self._lock:
            target_paths = self._target_paths(tool, arguments, project_dir)
            if not target_paths or self._has_secret_target(target_paths):
                return None
            fingerprint = self._fingerprint(tool, arguments, project_dir)
            if fingerprint is None:
                return None
            key = self._canonical_key(tool, arguments)
            if key in self._entries:
                try:
                    self._order.remove(key)
                except ValueError:
                    pass
                existing = self._entries.get(key)
                ref = existing.ref if existing is not None else ""
            else:
                while len(self._entries) >= self.max_entries and self._order:
                    oldest = self._order.popleft()
                    self._entries.pop(oldest, None)
                ref = ""
            if not ref:
                self._next_ref += 1
                ref = f"ev-{self._next_ref}"
            entry = EvidenceEntry(
                key=key,
                ref=ref,
                tool=tool,
                arguments=copy.deepcopy(arguments),
                result=copy.deepcopy(result),
                fingerprint=fingerprint,
                target_paths=target_paths,
                created_at=time.perf_counter(),
                generation=self.generation,
                project_dir=str(project_dir),
                version=fingerprint.version,
            )
            self._entries[key] = entry
            self._order.append(key)
            return ref

    def version_for(self, ref: str) -> str | None:
        """Return the version string for an active evidence reference."""
        with self._lock:
            entry = self._entry_for_ref_locked(ref)
            return entry.version if entry is not None else None

    def resolve_reference(
        self, ref: str, *, validate: bool = True
    ) -> dict[str, Any] | None:
        """Resolve an evidence reference to a deep copy of its stored result.

        References are only returned when the target still exists and (by
        default) its fingerprint matches the stored version. Secret targets are
        rejected defensively even though they are never stored.
        """
        with self._lock:
            entry = self._entry_for_ref_locked(ref)
            if entry is None:
                return None
            if self._has_secret_target(entry.target_paths):
                self._evict_locked(entry.key)
                return None
            if validate:
                current = self._fingerprint(
                    entry.tool, entry.arguments, entry.project_dir
                )
                if (
                    current is None
                    or entry.fingerprint is None
                    or current != entry.fingerprint
                ):
                    self._evict_locked(entry.key)
                    return None
            resolved = copy.deepcopy(entry.result)
            resolved["evidence_ref"] = entry.ref
            resolved["evidence_version"] = entry.version
            return resolved

    def resolve(
        self, ref: str, *, validate: bool = True
    ) -> dict[str, Any] | None:
        """Alias for :meth:`resolve_reference`."""
        return self.resolve_reference(ref, validate=validate)

    def active_references(self) -> list[dict[str, Any]]:
        """List content-free metadata for active evidence entries."""
        with self._lock:
            references: list[dict[str, Any]] = []
            for key in self._order:
                entry = self._entries.get(key)
                if entry is None:
                    continue
                explicit_path = entry.arguments.get("path")
                path = (
                    str(explicit_path)
                    if isinstance(explicit_path, str) and explicit_path
                    else (entry.target_paths[0] if entry.target_paths else "")
                )
                references.append(
                    {
                        "ref": entry.ref,
                        "tool": entry.tool,
                        "path": path,
                        "version": entry.version,
                    }
                )
            return references

    def _entry_for_ref_locked(self, ref: str) -> EvidenceEntry | None:
        for entry in self._entries.values():
            if entry.ref == ref:
                return entry
        return None

    def invalidate_path(
        self, path: str | Path, project_dir: str | Path | None = None
    ) -> None:
        """Invalidate cached entries that depend on ``path`` (or its children)."""
        target = str(path)
        if project_dir is not None:
            resolved, error = resolve_project_path(path, project_dir)
            if not error and resolved is not None:
                target = str(resolved)
        target_norm = _norm_path(target)
        with self._lock:
            stale: list[str] = []
            for key, entry in self._entries.items():
                for p in entry.target_paths:
                    p_norm = _norm_path(p)
                    if target_norm == p_norm:
                        stale.append(key)
                        break
                    if target_norm.startswith(p_norm + os.sep) or p_norm.startswith(
                        target_norm + os.sep
                    ):
                        stale.append(key)
                        break
            for key in stale:
                self._evict_locked(key)
            self.invalidations += len(stale)

    def invalidate_all(self) -> None:
        """Bump the workspace generation, invalidating all cached evidence."""
        with self._lock:
            self.generation += 1
            self._entries.clear()
            self._order.clear()
            self.invalidations += 1

    def stats(self) -> dict[str, Any]:
        """Return content-free cache statistics for observability."""
        with self._lock:
            return {
                "entries": len(self._entries),
                "max_entries": self.max_entries,
                "hits": self.hits,
                "misses": self.misses,
                "invalidations": self.invalidations,
                "generation": self.generation,
            }

    def _evict_locked(self, key: str) -> None:
        self._entries.pop(key, None)
        try:
            self._order.remove(key)
        except ValueError:
            pass
