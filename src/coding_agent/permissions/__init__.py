"""Centralized permission and approval engine.

Public API is re-exported here for backward compatibility with the previous
single-module ``permissions.py`` imports. The implementation is split into:

- ``rules.py`` — configurable path/command rules and saved-rule storage
- ``engine.py`` — ALLOW/ASK/DENY classification and policy facade
- ``approval.py`` — human approval prompts and approval outcomes
"""

from .approval import (
    ONCE,
    REJECTED,
    SESSION,
    ApprovalManager,
    ApprovalOutcome,
    ApprovalRequest,
    _format_bytes,
    _preview_value,
    derive_deletion_stage,
)
from .engine import (
    PermissionDecision,
    PermissionEngine,
    PermissionPolicy,
    PermissionRequest,
)
from .rules import (
    ALLOW,
    ASK,
    DANGEROUS_COMMAND_PATTERNS,
    DECISIONS,
    DENY,
    MODES,
    PermissionRules,
    PermissionRuleStore,
    is_dangerous_command,
    is_dependency_install_command,
    is_potentially_destructive_command,
    is_protected_path,
    is_safe_validation_command,
    is_secret_path,
)

__all__ = [
    "ALLOW",
    "ASK",
    "DANGEROUS_COMMAND_PATTERNS",
    "DECISIONS",
    "DENY",
    "MODES",
    "ONCE",
    "REJECTED",
    "SESSION",
    "ApprovalManager",
    "ApprovalOutcome",
    "ApprovalRequest",
    "PermissionDecision",
    "PermissionEngine",
    "PermissionPolicy",
    "PermissionRequest",
    "PermissionRules",
    "PermissionRuleStore",
    "derive_deletion_stage",
    "is_dangerous_command",
    "is_dependency_install_command",
    "is_potentially_destructive_command",
    "is_protected_path",
    "is_safe_validation_command",
    "is_secret_path",
]
