"""Resolution of the host-side ``snphost`` / ``snpguest`` binaries.

Every host-side invocation of these tools goes through this module, so a single
resolved path is used everywhere. By default the bare tool name is returned and
the shell / ``execvp`` resolves it from ``PATH`` as before. ``--snphost-path`` /
``--snpguest-path`` (see :mod:`sev_verify.cli`) call :func:`configure_tools` to
pin an explicit binary instead, e.g. to try a new release before bumping the
tag in ``versions.env``.

Scope: host only. Guest steps (``Step.for_guest``, ``run_guest_command``) run
the ``snpguest`` baked into the guest image; the vsock agent cannot receive
files, so an override is never pushed into the guest.

Usage in test modules::

    from sev_verify.tools import tool_cmd, tool_path

    Step.for_host(name="ok", type="required", command=f"{tool_cmd('snphost')} ok")
    subprocess.run([tool_path("snpguest"), "verify", ...])
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

SNPHOST = "snphost"
SNPGUEST = "snpguest"
TOOL_NAMES = (SNPHOST, SNPGUEST)

# Explicit overrides set from the CLI, keyed by tool name.
_overrides: dict[str, str] = {}


def validate_tool_path(name: str, path: str | Path) -> str:
    """Return the absolute path of ``path`` or raise ``ValueError``.

    The path must be an existing regular file with the execute bit set.
    """
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_file():
        raise ValueError(f"{name} binary not found: {path}")
    if not os.access(resolved, os.X_OK):
        raise ValueError(f"{name} binary is not executable: {resolved}")
    return str(resolved)


def configure_tools(
    *, snphost: str | Path | None = None, snpguest: str | Path | None = None,
) -> None:
    """Set (or, with ``None``, clear) the explicit tool paths.

    Raises ``ValueError`` if a given path is missing or not executable. Replaces
    any previous configuration.
    """
    new: dict[str, str] = {}
    for name, path in ((SNPHOST, snphost), (SNPGUEST, snpguest)):
        if path is not None:
            new[name] = validate_tool_path(name, path)
    _overrides.clear()
    _overrides.update(new)


def tool_path(name: str) -> str:
    """Executable to run for ``name``: the override if set, else the bare name (PATH lookup)."""
    return _overrides.get(name, name)


def tool_cmd(name: str) -> str:
    """:func:`tool_path` shell-quoted, for embedding in ``Step.for_host`` command strings."""
    return shlex.quote(tool_path(name))


def is_overridden(name: str) -> bool:
    return name in _overrides


def tool_location(name: str) -> str | None:
    """Absolute path that :func:`tool_path` will execute, or ``None`` if not on ``PATH``."""
    if name in _overrides:
        return _overrides[name]
    return shutil.which(name)


def tool_version(name: str) -> str | None:
    """First line of ``<tool> --version``, or ``None`` if it cannot be determined."""
    location = tool_location(name)
    if location is None:
        return None
    try:
        proc = subprocess.run(
            [location, "--version"], capture_output=True, text=True, timeout=5,
        )
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    lines = proc.stdout.strip().splitlines()
    return lines[0].strip() if lines else None
