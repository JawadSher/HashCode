"""Installed-distribution commands: version, update, and uninstall helpers."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Sequence

from .paths import SESSION_STORE_FILENAME, user_config_dir
from .version import DISTRIBUTION_NAME, get_version

OFFICIAL_INDEX = "https://pypi.org/simple"
OWNED_CONFIG_FILES = (
    "config.env",
    "config.json",
    "history",
    SESSION_STORE_FILENAME,
    f"{SESSION_STORE_FILENAME}-journal",
    f"{SESSION_STORE_FILENAME}-wal",
    f"{SESSION_STORE_FILENAME}-shm",
)
_VERSION_RE = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,63}$")
_INDEX_ENV_VARS = (
    "UV_INDEX",
    "UV_INDEX_URL",
    "UV_EXTRA_INDEX_URL",
    "UV_DEFAULT_INDEX",
    "UV_FIND_LINKS",
    "UV_NO_INDEX",
)


def version_text() -> str:
    return f"hashcode {get_version()}"


def normalize_version(value: str) -> str:
    """Validate a user-supplied release version before passing it to uv."""
    text = value.strip()
    if text[:1] in {"v", "V"}:
        text = text[1:]
    if not _VERSION_RE.fullmatch(text):
        raise ValueError(
            "Version must look like 0.2.0 (letters, digits, '.', '+', '-')."
        )
    return text


def find_uv() -> str | None:
    """Locate uv on PATH or in its standard per-user install locations."""
    candidates: list[str] = []
    for name in ("uv", "uv.exe"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    home = Path.home()
    if os.name == "nt":
        install_dir = os.environ.get("UV_INSTALL_DIR", "").strip()
        if install_dir:
            candidates.append(str(Path(install_dir).expanduser() / "uv.exe"))
        candidates.append(str(home / ".local" / "bin" / "uv.exe"))
        cargo_home = Path(os.environ.get("CARGO_HOME", home / ".cargo"))
        candidates.append(str(cargo_home / "bin" / "uv.exe"))
    else:
        install_dir = os.environ.get("UV_INSTALL_DIR", "").strip()
        if install_dir:
            candidates.append(str(Path(install_dir).expanduser() / "uv"))
        candidates.append(str(home / ".local" / "bin" / "uv"))
        candidates.append(str(home / ".cargo" / "bin" / "uv"))
    for candidate in candidates:
        path = Path(candidate)
        if path.is_file():
            return str(path)
    return None


def _uv_environment() -> dict[str, str]:
    """Keep uv from silently resolving HashCode from a third-party index.

    Package indexes and find-links can be supplied through uv environment
    variables even when ``--default-index`` is passed, so remove those before
    invoking uv for an update.
    """
    environment = os.environ.copy()
    for name in list(environment):
        upper = name.upper()
        if not upper.startswith("UV_"):
            continue
        if "INDEX" in upper or upper in {
            "UV_FIND_LINKS",
            "UV_NO_INDEX",
            "UV_NO_SOURCES",
            "UV_CONFIG_FILE",
        }:
            environment.pop(name, None)
    return environment


def _base_python_executable() -> str:
    """Return the underlying interpreter uv should use for the tool env."""
    base = getattr(sys, "_base_executable", "") or ""
    if base and Path(base).is_file():
        return base
    return sys.executable


def _run(
    command: Sequence[str],
    *,
    capture_output: bool = False,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            list(command),
            check=False,
            capture_output=capture_output,
            text=True,
            env=environment,
        )
    except OSError as exc:
        print(f"Could not run {command[0]}: {exc}")
        return None


def _uv_tool_listing(
    uv: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> tuple[bool, str | None]:
    """Return (listing_succeeded, installed_hashcode_cli_version)."""
    run = runner or _run
    result = run(
        [uv, "tool", "list", "--no-config"],
        capture_output=True,
        environment=_uv_environment(),
    )
    if result is None or result.returncode != 0:
        return False, None
    for line in (result.stdout or "").splitlines():
        match = re.match(r"^\s*hashcode-cli\s+v?([0-9][^\s(]*)", line)
        if match:
            return True, match.group(1).strip()
    return True, None


def _installed_tool_version(
    uv: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> str | None:
    """Return the installed hashcode-cli version reported by uv, if any."""
    listing_ok, version = _uv_tool_listing(uv, runner=runner)
    if not listing_ok:
        return None
    return version


def update(
    version: str | None = None,
    *,
    output: Callable[[str], None] | None = None,
    uv_path: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    popen: Callable[..., subprocess.Popen] | None = None,
) -> int:
    """Update the installed HashCode tool, optionally pinned to a version."""
    write = output or print
    run = runner or _run
    target_version: str | None = None
    if version is not None:
        try:
            target_version = normalize_version(version)
        except ValueError as exc:
            write(str(exc))
            return 2

    uv = uv_path or find_uv()
    if not uv:
        write(
            "uv was not found. Install uv from https://docs.astral.sh/uv/ "
            "and run 'hashcode update' again."
        )
        return 1

    package = (
        f"{DISTRIBUTION_NAME}=={target_version}"
        if target_version
        else DISTRIBUTION_NAME
    )
    label = f"HashCode {target_version}" if target_version else "HashCode"
    if is_uv_tool_installation(uv, runner=runner):
        write(f"Scheduling an update to {label} after this process exits...")
        if not _schedule_deferred_update(
            uv,
            package=package,
            target_version=target_version,
            output=write,
            popen=popen,
        ):
            return 1
        write(
            "Update scheduled. HashCode will be updated when this process "
            "exits; existing user configuration will be preserved."
        )
        return 0

    command = [
        uv,
        "tool",
        "install",
        "--force",
        "--no-config",
        "--default-index",
        OFFICIAL_INDEX,
        "--python",
        _base_python_executable(),
    ]
    if target_version is None:
        command.append("--upgrade")
    command.append(package)
    write(
        f"Updating HashCode to {target_version}..."
        if target_version
        else "Updating HashCode to the latest release..."
    )
    result = run(command, environment=_uv_environment())
    if result is None:
        return 1
    if result.returncode != 0:
        write(
            f"Update failed (uv exit code {result.returncode}). "
            "Your existing configuration was not changed."
        )
        return int(result.returncode) or 1
    installed_version = _installed_tool_version(uv, runner=run)
    if installed_version is None:
        write(
            "Update could not verify the installed hashcode-cli version. "
            "Your existing configuration was not changed. Run 'hashcode --version' "
            "or rerun the installer."
        )
        return 1
    if target_version is not None and installed_version != target_version:
        write(
            f"Update verification failed: installed version '{installed_version}' "
            f"does not match requested version '{target_version}'. "
            "Your existing configuration was not changed."
        )
        return 1
    write(
        f"HashCode updated to {installed_version}. "
        "Existing user configuration was preserved."
    )
    return 0


def _uv_tools_directory(
    uv: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> Path | None:
    run = runner or _run
    result = run(
        [uv, "tool", "dir"],
        capture_output=True,
        environment=_uv_environment(),
    )
    if result is None or result.returncode != 0:
        return None
    directory = (result.stdout or "").strip()
    if not directory:
        return None
    try:
        return Path(directory).expanduser().resolve()
    except OSError:
        return None


def is_uv_tool_installation(
    uv: str,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> bool:
    """Return True when this process runs inside a uv-managed tool env."""
    tools_directory = _uv_tools_directory(uv, runner=runner)
    if tools_directory is None:
        return False
    try:
        prefix = Path(sys.prefix).resolve()
    except OSError:
        return False
    try:
        return prefix == tools_directory or prefix.is_relative_to(tools_directory)
    except ValueError:
        return False


def owned_config_paths() -> list[Path]:
    """Return only the files HashCode itself owns in the config directory."""
    directory = user_config_dir()
    paths = [directory / name for name in OWNED_CONFIG_FILES]
    for path in sorted(directory.glob(".config.env.*")):
        if path.is_file():
            paths.append(path)
    # Deduplicate while preserving deterministic order.
    seen: set[str] = set()
    unique: list[Path] = []
    for path in paths:
        key = str(path).lower()
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def purge_user_config() -> list[Path]:
    """Remove only HashCode-owned config files; preserve unrelated files."""
    directory = user_config_dir()
    removed: list[Path] = []
    if not directory.is_dir() or directory.is_symlink():
        return removed
    try:
        directory_resolved = directory.resolve()
    except OSError:
        return removed
    for name in OWNED_CONFIG_FILES:
        path = directory / name
        if path.parent.resolve() != directory_resolved:
            continue
        if path.is_symlink() or path.is_file():
            try:
                path.unlink()
                removed.append(path)
            except OSError:
                pass
    for path in directory.glob(".config.env.*"):
        if path.parent.resolve() == directory_resolved and (
            path.is_symlink() or path.is_file()
        ):
            try:
                path.unlink()
                removed.append(path)
            except OSError:
                pass
    try:
        if not any(directory.iterdir()):
            directory.rmdir()
    except OSError:
        pass
    return removed


def _powershell_quote(value: str) -> str:
    return value.replace("'", "''")


def _build_deferred_powershell(
    uv: str,
    *,
    purge_config: bool,
    parent_pid: int | None = None,
) -> str:
    pid = os.getpid() if parent_pid is None else parent_pid
    parts = [
        f"$targetPid = {pid};",
        "Wait-Process -Id $targetPid -Timeout 60 -ErrorAction SilentlyContinue;",
        "$uninstallExit = 1;",
        "for ($attempt = 0; $attempt -lt 10; $attempt++) {",
        f"$uninstallOutput = @(& '{_powershell_quote(uv)}' tool uninstall {DISTRIBUTION_NAME} 2>&1);",
        "if ($LASTEXITCODE -eq 0) { $uninstallExit = 0; break; }",
        "$uninstallText = [string]::Join(' ', @($uninstallOutput | ForEach-Object { [string]$_ }));",
        "if ($uninstallText -match 'is not installed') { $uninstallExit = 0; break; }",
        "Start-Sleep -Milliseconds 500;",
        "};",
    ]
    if purge_config:
        directory = user_config_dir()
        # Cleanup only runs after uv successfully uninstalls the tool.
        parts.append("if ($uninstallExit -eq 0) {")
        for name in OWNED_CONFIG_FILES:
            path = directory / name
            parts.append(
                f"Remove-Item -LiteralPath '{_powershell_quote(str(path))}' "
                "-Force -ErrorAction SilentlyContinue;"
            )
        parts.append(
            f"Get-ChildItem -LiteralPath '{_powershell_quote(str(directory))}' "
            "-Filter '.config.env.*' -File -Force -ErrorAction SilentlyContinue | "
            "Remove-Item -Force -ErrorAction SilentlyContinue;"
        )
        parts.append(
            f"if ((Test-Path -LiteralPath '{_powershell_quote(str(directory))}') "
            f"-and -not (Get-ChildItem -LiteralPath "
            f"'{_powershell_quote(str(directory))}' -Force | "
            "Select-Object -First 1)) { "
            f"Remove-Item -LiteralPath '{_powershell_quote(str(directory))}' "
            "-Force -ErrorAction SilentlyContinue };"
        )
        parts.append("};")
    return " ".join(parts)


def _build_deferred_posix(
    uv: str,
    *,
    purge_config: bool,
    parent_pid: int | None = None,
) -> str:
    pid = os.getpid() if parent_pid is None else parent_pid

    def shell_quote(value: str) -> str:
        return "'" + value.replace("'", "'\"'\"'") + "'"

    pieces = [
        f"while kill -0 {pid} 2>/dev/null; do sleep 1; done;",
        "attempts=0;",
        "uninstallExit=1;",
        'while [ "$attempts" -lt 5 ]; do',
        f"if out=$({shell_quote(uv)} tool uninstall {DISTRIBUTION_NAME} 2>&1); then "
        "uninstallExit=0; break; fi;",
        "if printf '%s' \"$out\" | grep -qi 'is not installed'; then "
        "uninstallExit=0; break; fi;",
        "attempts=$((attempts+1)); sleep 1;",
        "done;",
        'if [ "$uninstallExit" -ne 0 ]; then exit 1; fi;',
    ]
    if purge_config:
        directory = user_config_dir()
        for name in OWNED_CONFIG_FILES:
            pieces.append(f"rm -f -- {shell_quote(str(directory / name))};")
        pieces.append(f"rm -f -- {shell_quote(str(directory))}/.config.env.*;")
        pieces.append(f"rmdir -- {shell_quote(str(directory))} 2>/dev/null || true;")
    return " ".join(pieces)


def _build_deferred_update_powershell(
    uv: str,
    *,
    package: str,
    python: str,
    upgrade: bool,
    parent_pid: int | None = None,
) -> str:
    pid = os.getpid() if parent_pid is None else parent_pid
    expected_version = package.split("==", 1)[1] if "==" in package else None
    parts = [
        f"$targetPid = {pid};",
        "Wait-Process -Id $targetPid -Timeout 60 -ErrorAction SilentlyContinue;",
        "$updateExit = 1;",
        "for ($attempt = 0; $attempt -lt 10; $attempt++) {",
        f"& '{_powershell_quote(uv)}' tool install --force --no-config "
        f"--default-index '{OFFICIAL_INDEX}' --python "
        f"'{_powershell_quote(python)}'"
        + (" --upgrade" if upgrade else "")
        + f" '{_powershell_quote(package)}';",
        "if ($LASTEXITCODE -eq 0) { $updateExit = 0; break; }",
        "Start-Sleep -Milliseconds 500;",
        "};",
        "if ($updateExit -ne 0) { exit 1 };",
        f"$listed = @(& '{_powershell_quote(uv)}' tool list --no-config 2>$null);",
        "if ($LASTEXITCODE -ne 0) { exit 1 };",
        '$listedText = [string]::Join("`n", @($listed | ForEach-Object { [string]$_ }));',
        "$installedMatch = [regex]::Match($listedText, "
        "'(?m)^\\s*hashcode-cli\\s+v?([^\\s(]+)');",
        "if (-not $installedMatch.Success) { exit 1 };",
    ]
    if expected_version:
        parts.append(
            "if ($installedMatch.Groups[1].Value -ne "
            f"'{_powershell_quote(expected_version)}') {{ exit 1 }};"
        )
    return " ".join(parts)


def _build_deferred_update_posix(
    uv: str,
    *,
    package: str,
    python: str,
    upgrade: bool,
    parent_pid: int | None = None,
) -> str:
    pid = os.getpid() if parent_pid is None else parent_pid

    def shell_quote(value: str) -> str:
        return "'" + value.replace("'", "'\"'\"'") + "'"

    upgrade_flag = " --upgrade" if upgrade else ""
    expected_version = package.split("==", 1)[1] if "==" in package else None
    version_pattern = (
        "^[[:space:]]*hashcode-cli[[:space:]]+v?"
        + re.escape(expected_version)
        + "([[:space:](]|$)"
        if expected_version
        else "^[[:space:]]*hashcode-cli[[:space:]]"
    )
    pieces = [
        f"while kill -0 {pid} 2>/dev/null; do sleep 1; done;",
        "attempts=0;",
        f"until {shell_quote(uv)} tool install --force --no-config "
        f"--default-index {shell_quote(OFFICIAL_INDEX)} "
        f"--python {shell_quote(python)}{upgrade_flag} "
        f"{shell_quote(package)}; do "
        'attempts=$((attempts+1)); [ "$attempts" -ge 5 ] && exit 1; '
        "sleep 1; done;",
        f"listed=$({shell_quote(uv)} tool list --no-config 2>/dev/null) || exit 1;",
        "printf '%s\\n' \"$listed\" | grep -Eq "
        f"{shell_quote(version_pattern)} || exit 1;",
    ]
    return " ".join(pieces)


def _spawn_deferred_script(
    *,
    powershell_command: Callable[[], str],
    posix_command: Callable[[], str],
    failure_message: str,
    output: Callable[[str], None],
    popen: Callable[..., subprocess.Popen] | None = None,
) -> bool:
    spawn = popen or subprocess.Popen
    try:
        if os.name == "nt":
            powershell = shutil.which("powershell.exe") or shutil.which("pwsh")
            if not powershell:
                system_root = os.environ.get("SystemRoot", r"C:\Windows")
                candidate = (
                    Path(system_root)
                    / "System32"
                    / "WindowsPowerShell"
                    / "v1.0"
                    / "powershell.exe"
                )
                powershell = str(candidate) if candidate.is_file() else None
            if not powershell:
                output("PowerShell was not found; refer to the manual commands.")
                return False
            command = [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-Command",
                powershell_command(),
            ]
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
            spawn(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=creationflags,
            )
        else:
            shell = shutil.which("sh") or "/bin/sh"
            command = [shell, "-c", posix_command()]
            spawn(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                start_new_session=True,
            )
    except OSError as exc:
        output(f"{failure_message}: {exc}")
        return False
    return True


def _schedule_deferred_update(
    uv: str,
    *,
    package: str,
    target_version: str | None,
    output: Callable[[str], None] | None = None,
    popen: Callable[..., subprocess.Popen] | None = None,
) -> bool:
    """Replace the uv tool environment only after this process has exited.

    Windows locks the executable and Python imports from the tool environment
    while HashCode is still running. Replacing that environment in-process can
    corrupt the running installation, so the uv invocation is detached and
    waits for the current process first.
    """
    write = output or print
    python = _base_python_executable()
    upgrade = target_version is None
    return _spawn_deferred_script(
        powershell_command=lambda: _build_deferred_update_powershell(
            uv, package=package, python=python, upgrade=upgrade
        ),
        posix_command=lambda: _build_deferred_update_posix(
            uv, package=package, python=python, upgrade=upgrade
        ),
        failure_message="Could not schedule update",
        output=write,
        popen=popen,
    )


def _schedule_deferred_uninstall(
    uv: str,
    *,
    purge_config: bool,
    output: Callable[[str], None] | None = None,
    popen: Callable[..., subprocess.Popen] | None = None,
) -> bool:
    """Spawn a detached helper to uninstall after this process exits."""
    write = output or print
    return _spawn_deferred_script(
        powershell_command=lambda: _build_deferred_powershell(
            uv, purge_config=purge_config
        ),
        posix_command=lambda: _build_deferred_posix(uv, purge_config=purge_config),
        failure_message="Could not schedule uninstall cleanup",
        output=write,
        popen=popen,
    )


def uninstall(
    *,
    purge_config: bool = False,
    yes: bool = False,
    output: Callable[[str], None] | None = None,
    confirm: Callable[[str], str] | None = None,
    uv_path: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    popen: Callable[..., subprocess.Popen] | None = None,
) -> int:
    """Uninstall the uv-managed HashCode tool and optionally its config."""
    write = output or print
    if not yes:
        ask = confirm or input
        try:
            answer = ask("Uninstall HashCode? [y/N] ")
        except EOFError, KeyboardInterrupt:
            answer = ""
        if answer.strip().lower() not in {"y", "yes"}:
            write("Uninstall cancelled. Nothing was removed.")
            return 0

    uv = uv_path or find_uv()
    if not uv:
        write(
            "uv was not found. Install uv from https://docs.astral.sh/uv/ "
            "or run 'uv tool uninstall hashcode-cli' manually."
        )
        return 1

    run = runner or _run
    if is_uv_tool_installation(uv, runner=runner):
        if not _schedule_deferred_uninstall(
            uv, purge_config=purge_config, output=write, popen=popen
        ):
            return 1
        write("Uninstall scheduled. HashCode will be removed when this process exits.")
        if purge_config:
            write(
                "HashCode-owned configuration files will be removed as part of uninstall."
            )
        else:
            write("User configuration was preserved.")
        return 0

    result = run(
        [uv, "tool", "uninstall", DISTRIBUTION_NAME],
        capture_output=True,
        environment=_uv_environment(),
    )
    if result is None:
        return 1
    if result.returncode != 0:
        combined = "\n".join(
            part.strip() for part in (result.stdout or "", result.stderr or "") if part
        )
        if "not installed" in combined.lower():
            write("HashCode tool was already uninstalled.")
            if purge_config:
                removed = purge_user_config()
                write(f"Removed {len(removed)} HashCode-owned configuration file(s).")
            else:
                write("User configuration was preserved.")
            return 0
        if combined:
            write(combined)
        write(
            f"Uninstall failed (uv exit code {result.returncode}). "
            "User configuration was preserved."
        )
        return int(result.returncode) or 1

    listing_ok, remaining_version = _uv_tool_listing(uv, runner=run)
    if not listing_ok or remaining_version is not None:
        write(
            "Uninstall could not verify that hashcode-cli was removed. "
            "User configuration was preserved. Close all HashCode windows and "
            "run 'uv tool uninstall hashcode-cli' manually if needed."
        )
        return 1

    if purge_config:
        removed = purge_user_config()
        write(f"Removed {len(removed)} HashCode-owned configuration file(s).")
    else:
        write("User configuration was preserved.")
    write("HashCode uninstalled.")
    return 0


def format_help() -> str:
    return (
        "usage: hashcode [--version] [--help] <command>\n"
        "\n"
        "Start HashCode in the current project directory:\n"
        "  hashcode\n"
        "\n"
        "Commands:\n"
        "  setup                 Configure GROQ_API_KEY and TAVILY_API_KEY\n"
        "  update [VERSION]      Update to latest or pin a release version\n"
        "  uninstall             Remove HashCode (add --purge-config to remove config)\n"
        "\n"
        "Options:\n"
        "  -h, --help            Show this help\n"
        "  -V, --version         Show the installed version\n"
    )


def _is_console_script(argv0: str) -> bool:
    name = Path(argv0).name.lower()
    return name in {
        "hashcode",
        "hashcode.exe",
        "coding-agent",
        "coding-agent.exe",
        "main.py",
    }
