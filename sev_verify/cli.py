"""CLI arg parsing and entry point for sev_verify."""

from __future__ import annotations

import argparse
import sys
import time
import tomllib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .environment import detect_environment
from .processor import CpuidReadError, identify_host_processor
from .os_info import update_environment_with_guest_os
from .models import (
    CertificationDefinition,
    CertificationResult,
    StepContext,
    StepResult,
    TestDefinition,
    TestResult,
)
from .output import write_json, write_markdown
from .runner import (
    effective_vm_profile,
    import_test_module,
    invoke_steps,
    run_callable_step,
    run_guest_pull_step,
    run_guest_step,
    run_step,
    run_vm_launch_step,
    run_vm_stop_step,
    test_artifact_dir,
)
from .step_log import StepLogger
from .tools import SNPGUEST, SNPHOST, configure_tools, is_overridden
from .vm_profile import (
    DEFAULT_QEMU_BINARY,
    find_ovmf_path,
    VMLaunchResult,
    VMProfileError,
    stop_vm,
)
from .guest_vsock import fetch_guest_journal, GuestVsockError

_LINE_WIDTH = 80


def _load_test_entries(toml_path: Path, data: dict) -> list[TestDefinition]:
    """Parse tests array from TOML data and return TestDefinition instances."""
    raw_tests = data.get("tests", [])
    if not isinstance(raw_tests, list):
        raise ValueError(f"{toml_path}: 'tests' must be an array of tables")

    tests: list[TestDefinition] = []
    for i, entry in enumerate(raw_tests):
        if not isinstance(entry, dict):
            raise ValueError(f"{toml_path}: tests[{i}] must be a table")
        try:
            tests.append(TestDefinition(**entry))
        except TypeError as exc:
            raise ValueError(f"{toml_path}: tests[{i}] has invalid fields: {exc}") from exc
        except ValueError as exc:
            raise ValueError(f"{toml_path}: tests[{i}]: {exc}") from exc
    return tests


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    '''
    Parse optional flags
    '''
    parser = argparse.ArgumentParser(
        prog="sev_verify",
        description="SEV-SNP certification testing harness",
    )
    parser.add_argument(
        "path_to_guest",
        help="Path to the guest image/UKI",
    )
    parser.add_argument(
        "--version",
        "-v",
        dest="versions",
        action="append",
        default=[],
        help="Version filter(s). Accepts: 3.0 (all tests in cert 3.0), "
        "3.0.0 (all level 3.0.0-* tests), 3.0.0-0 (exact level). "
        "Comma-separated lists and repeated -v flags both work. "
        "If omitted, the host processor selects the certifications "
        "up to its generation.",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=Path,
        default=Path("results"),
        help="Directory for JSON and Markdown result files (default: results/)",
    )
    parser.add_argument(
        "--artifacts-dir",
        type=Path,
        default=Path("artifacts"),
        metavar="DIR",
        help="Base directory for per-test artifact folders (default: ./artifacts)",
    )
    parser.add_argument(
        "--qemu-binary",
        "--qemu",
        dest="qemu_binary",
        type=Path,
        default=None,
        metavar="PATH",
        help="Override QEMU executable (overrides test VMProfile and default qemu-system-x86_64)",
    )
    parser.add_argument(
        "--ovmf",
        dest="ovmf",
        type=Path,
        default=None,
        metavar="PATH",
        help="Override OVMF firmware .fd (overrides test VMProfile and host search paths)",
    )
    parser.add_argument(
        "--snphost-path",
        dest="snphost_path",
        type=Path,
        default=None,
        metavar="PATH",
        help="Use this snphost binary for all host-side invocations instead of the one on PATH "
        "(must exist and be executable)",
    )
    parser.add_argument(
        "--snpguest-path",
        dest="snpguest_path",
        type=Path,
        default=None,
        metavar="PATH",
        help="Use this snpguest binary for all host-side invocations instead of the one on PATH "
        "(must exist and be executable). Guest-side steps still use the snpguest in the guest image",
    )
    parser.add_argument(
        "--allow-host-changes",
        dest="allow_host_changes",
        action="store_true",
        default=False,
        help="Allow making host-level changes, such as changing FW TCB settings.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        default=False,
        help="Enable debug logging: create steps.log and per-guest log directories "
        "with qemu-boot.log, qemu-error.log, qemu-command.log, and guest-journal.log",
    )
    return parser.parse_args(argv)


def _parse_version_filters(raw: list[str]) -> list[str]:
    """Expand comma-separated -v values into a flat list of filters."""
    filters: list[str] = []
    for entry in raw:
        for part in entry.split(","):
            part = part.strip()
            if part:
                filters.append(part)
    return filters


def _manifest_version(version_filter: str) -> str:
    """Extract the manifest-level version (first two components) from a filter.

    '3.0'     -> '3.0'
    '3.0.0'   -> '3.0'
    '3.0.0-0' -> '3.0'
    """
    parts = version_filter.split(".")
    return ".".join(parts[:2])


def _matches_level(test_level: str, version_filter: str) -> bool:
    """Check whether a test level matches a version filter.

    Filter '3.0.0'   -> matches '3.0.0-0', '3.0.0-1', etc.
    Filter '3.0.0-0' -> matches only '3.0.0-0' (exact)

    Note: bare manifest versions like '3.0' are handled by the caller
    and do not reach this function.
    """
    if not test_level:
        return False
    # Exact match (fully-qualified level like '3.0.0-0')
    if version_filter == test_level:
        return True
    # '3.0.0' matches '3.0.0-*'
    if "-" not in version_filter and test_level.startswith(version_filter + "-"):
        return True
    # '3.0' matches everything in the manifest (handled by caller)
    return False


def _filter_tests(
    cert: CertificationDefinition, level_filters: list[str],
) -> CertificationDefinition:
    """Return a copy of cert with tests filtered to matching levels.

    Preserves all_levels from the original manifest so the summary can
    detect skipped prerequisite levels.
    """
    if not level_filters:
        return cert

    filtered = [
        t for t in cert.tests
        if any(_matches_level(t.level, f) for f in level_filters)
    ]

    return CertificationDefinition(
        version=cert.version,
        description=cert.description,
        tests=filtered,
        all_levels=list(cert.all_levels),  # defensive copy
        max_certification_level=cert.max_certification_level,
    )


def load_manifest(toml_path: Path) -> CertificationDefinition:
    """Load and validate a TOML certification manifest."""
    try:
        with open(toml_path, "rb") as f:
            data = tomllib.load(f)
    except OSError as exc:
        raise ValueError(f"Cannot read manifest {toml_path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"Malformed TOML in {toml_path}: {exc}") from exc

    for key in ("version", "description"):
        if key not in data:
            raise ValueError(f"{toml_path}: missing required key {key!r}")

    tests = _load_test_entries(toml_path, data)

    max_cert_level = data.get("max_certification_level")
    if max_cert_level is not None:
        max_cert_level = str(max_cert_level)

    return CertificationDefinition(
        version=str(data["version"]),
        description=str(data["description"]),
        tests=tests,
        max_certification_level=max_cert_level,
    )


def load_prereqs(cert_dir: Path) -> list[TestDefinition]:
    """Load prerequisite tests from cert_tests/common/prereqs.toml."""
    prereqs_path = cert_dir / "common" / "prereqs.toml"
    if not prereqs_path.exists():
        return []

    try:
        with open(prereqs_path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"Cannot load prereqs {prereqs_path}: {exc}") from exc

    return _load_test_entries(prereqs_path, data)


def discover_manifests(
    cert_dir: Path, version_filters: list[str],
) -> list[tuple[Path, list[str]]]:
    """Find manifest.toml files and associated level filters.

    Returns a list of (manifest_path, level_filters) tuples.
    level_filters is empty when the entire manifest should run.
    """
    if not cert_dir.is_dir():
        return []

    if not version_filters:
        return [(p, []) for p in sorted(cert_dir.glob("*/manifest.toml"))]

    # Group filters by manifest version (first two components).
    # A bare version like '3.0' means "run all tests" (no level filter).
    # A specific level like '3.0.0-0' filters within the manifest.
    run_all: set[str] = set()
    per_manifest: dict[str, list[str]] = {}
    for vf in version_filters:
        mv = _manifest_version(vf)
        if vf == mv:
            run_all.add(mv)
        else:
            per_manifest.setdefault(mv, []).append(vf)

    results: list[tuple[Path, list[str]]] = []

    for mv in dict.fromkeys(_manifest_version(vf) for vf in version_filters):
        subfolder = "c" + mv.replace(".", "_")
        mpath = cert_dir / subfolder / "manifest.toml"
        if not mpath.exists():
            print(f"Error: no manifest for version {mv!r} "
                  f"(expected {mpath})", file=sys.stderr)
            continue

        if mv in run_all:
            results.append((mpath, []))
        else:
            results.append((mpath, per_manifest.get(mv, [])))

    return results


def manifests_for_processor(cert_dir: Path) -> tuple[list[tuple[Path, list[str]]], str]:
    """Select manifests from the host CPU.

    Returns ``(entries, description)``. Missing generations are skipped so a
    processor can name a certification whose manifest is not in the tree yet.
    """
    try:
        processor = identify_host_processor()
    except CpuidReadError as exc:
        raise ValueError(
            f"{exc}. Pass -v to select certification versions."
        ) from exc
    if processor is None:
        raise ValueError(
            "Unrecognized processor. Pass -v to select certification versions."
        )
    if not processor.cert_versions:
        raise ValueError(
            f"{processor.name} (EPYC {processor.series}) has no certification "
            "manifests. Pass -v to select versions explicitly."
        )

    entries: list[tuple[Path, list[str]]] = []
    present: list[str] = []
    for version in processor.cert_versions:
        mpath = cert_dir / ("c" + version.replace(".", "_")) / "manifest.toml"
        if mpath.is_file():
            entries.append((mpath, []))
            present.append(version)
    if not entries:
        expected = ", ".join(processor.cert_versions)
        raise ValueError(
            f"No certification manifests are present for {processor.name} "
            f"(EPYC {processor.series}); expected {expected}."
        )
    description = (
        f"{processor.name} (EPYC {processor.series}, {processor.socket}); "
        f"certifications: {', '.join(present)}"
    )
    return entries, description


# ── Output helpers ───────────────────────────────────────────────

_RESULT_LABEL = {"pass": "PASS", "fail": "FAIL", "error": "ERR!", "skip": "SKIP"}
_IS_TTY = sys.stdout.isatty()


def _flush(msg: str, end: str = "\n") -> None:
    """Print and immediately flush so output appears in real time."""
    print(msg, end=end, flush=True)


def _section(label: str) -> None:
    """Print a section header with consistent width."""
    prefix = f"── {label} "
    _flush(f"{prefix}{'─' * (_LINE_WIDTH - len(prefix))}")


def _print_host_changes_notice(
    manifest_entries: list[tuple[Path, list[str]]], allow_host_changes: bool,
) -> None:
    """List selected tests that may change host state, grouped by level.

    Sourced from each test's ``host_changes`` manifest flag so the set stays
    authoritative. Prints nothing when no selected test touches the host.
    """
    by_level: dict[str, list[str]] = {}
    for manifest_path, level_filters in manifest_entries:
        try:
            cert = _filter_tests(load_manifest(manifest_path), level_filters)
        except ValueError:
            continue  # a malformed manifest surfaces later in the run loop
        for test in cert.tests:
            if test.host_changes:
                by_level.setdefault(test.level or cert.version, []).append(test.name)

    if not by_level:
        return

    state = "enabled" if allow_host_changes else "disabled (tests skipped/downgraded)"
    _flush(f"   Host changes: --allow-host-changes {state}")
    _flush("   Tests that may change host state (boot-session-only, reset on reboot):")
    for level in sorted(by_level):
        for name in by_level[level]:
            _flush(f"     • {level}  {name}")
    _flush("")


def _format_tool_line(tool: str, environment: dict[str, str | None]) -> str:
    """One header line naming the binary used for ``tool`` and its version."""
    label = f"{tool}:".ljust(10)
    path = environment.get(f"{tool}_path")
    version = environment.get(f"{tool}_version")
    if path is None:
        return f"   {label}not found on PATH"
    source = "--%s-path" % tool if is_overridden(tool) else "PATH"
    return f"   {label}{path} ({version or 'version unknown'}; from {source})"


def _fmt_duration(ms: int | None) -> str:
    """Format a duration for display."""
    if ms is None:
        return ""
    if ms >= 1000:
        return f"{ms / 1000:.1f}s"
    return f"{ms}ms"


def _step_result_line(sr: StepResult, is_last: bool) -> str:
    connector = "└─" if is_last else "├─"
    icon = _RESULT_LABEL.get(sr.result, "????")
    duration = _fmt_duration(sr.duration_ms)
    suffix = f" {duration} [{icon}]" if duration else f" [{icon}]"
    name_part = f"   {connector} {sr.step.name} "
    avail = _LINE_WIDTH - len(name_part) - len(suffix)
    dots = "·" * max(avail, 2)
    return f"{name_part}{dots}{suffix}"


# ── Live execution + output ──────────────────────────────────────


def execute_test(
    test: TestDefinition,
    guest_path: Path,
    *,
    artifacts_root: Path,
    certification_version: str | None = None,
    qemu_binary: str | None = None,
    ovmf_path: str | None = None,
    environment: dict[str, str | None] | None = None,
    allow_host_changes: bool = False,
    debug: bool = False,
) -> TestResult:
    """Run a test, printing each step live as it executes."""
    started_at = datetime.now(timezone.utc).isoformat()
    step_results: list[StepResult] = []
    launch: VMLaunchResult | None = None

    if test.description:
        name_part = f"   {test.name} "
        desc_part = f" {test.description}"
        avail = _LINE_WIDTH - len(name_part) - len(desc_part)
        _flush(f"{name_part}{' ' * max(avail, 2)}{desc_part}")
    else:
        _flush(f"   {test.name}")

    try:
        try:
            mod = import_test_module(test)
            declared_profile = getattr(mod, "vm_profile", None)
            if callable(declared_profile):
                declared_profile = declared_profile()
        except Exception as exc:
            _flush(f"   [ERR!] — failed to load module: {exc}")
            return TestResult(
                test=test, result="error", step_results=[],
                started_at=started_at, completed_at=datetime.now(timezone.utc).isoformat(),
            )

        artifact_dir = test_artifact_dir(artifacts_root, certification_version, test)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        _flush(f"   Artifacts: {artifact_dir}")

        step_logger = StepLogger(artifact_dir) if debug else None

        profile = None
        if test.requires_vm:
            profile = effective_vm_profile(
                declared_profile,
                guest_path,
                qemu_binary=qemu_binary,
                ovmf_path=ovmf_path,
                debug=debug,
            )

        ctx = StepContext(
            test=test,
            guest_path=guest_path,
            step_results=step_results,
            module=mod,
            artifact_dir=artifact_dir,
            profile=profile,
            launch=None,
            cli_qemu_binary=qemu_binary,
            cli_ovmf_path=ovmf_path,
            allow_host_changes=allow_host_changes,
        )
        try:
            steps = invoke_steps(mod, ctx)
        except Exception as exc:
            _flush(f"   [ERR!] — failed to build steps: {exc}")
            return TestResult(
                test=test, result="error", step_results=[],
                started_at=started_at, completed_at=datetime.now(timezone.utc).isoformat(),
            )

        overall = "pass"
        total_steps = len(steps)

        for i, step in enumerate(steps):
            is_last = i == total_steps - 1

            # Re-read the profile from the context rather than overwriting it.
            # A callable step may replace ctx.profile (dataclasses.replace on a
            # frozen VMProfile yields a new object); assigning the stale local
            # back over it silently discarded that change for every later step.
            # e.g. generate_id_block setting id_block/id_auth/policy.
            profile = ctx.profile
            ctx.launch = launch

            if _IS_TTY:
                connector = "└─" if is_last else "├─"
                _flush(f"   {connector} {step.name} ...", end="\r")

            if step.kind == "vm_launch":
                if profile is None:
                    sr = StepResult(
                        step=step,
                        result="error",
                        stderr="vm_launch step requires guest image / VM profile context",
                    )
                elif launch is not None:
                    sr = StepResult(
                        step=step,
                        result="error",
                        stderr="Duplicate vm_launch step (guest is already running)",
                        duration_ms=0,
                    )
                else:
                    # Determine guest_id early so we can set up log paths before launch.
                    # Priority: step.guest_id > profile.guest_id > generated UUID
                    effective_guest_id = step.guest_id or profile.guest_id or str(uuid.uuid4())
                    # Update profile with correct log paths for this guest (writes directly
                    # to per-guest subdirectory when debug is enabled, avoiding copies)
                    if debug:
                        from dataclasses import replace as dc_replace
                        guest_log_dir = artifact_dir / effective_guest_id
                        guest_log_dir.mkdir(parents=True, exist_ok=True)
                        profile = dc_replace(
                            profile,
                            guest_id=effective_guest_id,
                            guest_error_log=str(guest_log_dir / "qemu-error.log"),
                            guest_boot_log=str(guest_log_dir / "qemu-boot.log"),
                        )
                        ctx.profile = profile
                    sr, new_launch = run_vm_launch_step(step, profile)
                    launch = new_launch
                    if launch is not None and launch.ok and environment is not None:
                        update_environment_with_guest_os(environment, launch.profile)
            elif step.kind == "vm_stop":
                stopped_launch: VMLaunchResult | None = None
                guest_journal_output: str | None = None
                if launch is None:
                    sr = run_vm_stop_step(step, None)
                else:
                    # Fetch guest journald logs before stopping the VM (only in debug mode)
                    if debug:
                        try:
                            journal_result = fetch_guest_journal(launch.profile)
                            guest_journal_output = journal_result.stdout
                        except GuestVsockError:
                            # Guest may have already halted or vsock unavailable
                            guest_journal_output = None
                    sr = run_vm_stop_step(step, launch)
                    if sr.result != "error":
                        stopped_launch = launch
                        launch = None
            elif step.kind == "host":
                sr = run_step(step, guest_path, artifact_dir)
            elif step.kind in ("guest", "guest_pull"):
                if profile is None:
                    sr = StepResult(
                        step=step,
                        result="error",
                        stderr="Guest steps require a guest image path and VM profile",
                    )
                else:
                    if launch is None:
                        try:
                            launch = profile.vm_launch()
                            if launch.ok and environment is not None:
                                update_environment_with_guest_os(environment, launch.profile)
                        except VMProfileError as exc:
                            sr = StepResult(
                                step=step,
                                result="error",
                                stderr=str(exc),
                                duration_ms=0,
                            )
                    if launch is not None and not launch.ok:
                        sr = StepResult(
                            step=step,
                            result="error",
                            stderr=launch.message,
                            duration_ms=0,
                        )
                    elif launch is not None and step.kind == "guest":
                        sr = run_guest_step(step, launch.profile)
                    elif launch is not None:
                        sr = run_guest_pull_step(step, launch.profile, artifact_dir)
            elif step.kind == "callable":
                sr = run_callable_step(step, ctx)
            else:
                sr = StepResult(
                    step=step,
                    result="error",
                    stderr=f"Unsupported step kind {step.kind!r}",
                )
            step_results.append(sr)
            # Log step details when debug is enabled
            if step_logger is not None:
                # For vm_stop, use the stopped_launch to get log paths and journal
                active_launch = stopped_launch if step.kind == "vm_stop" and stopped_launch else launch
                qemu_cmd = active_launch.command_line if active_launch is not None else None
                # For vm_launch steps, use the command from StepResult if launch failed
                if step.kind == "vm_launch" and qemu_cmd is None and sr.command:
                    qemu_cmd = sr.command
                guest_id = active_launch.guest_id if active_launch is not None else None
                # For vm_launch steps with no active_launch, use the step's guest_id
                if step.kind == "vm_launch" and guest_id is None and step.guest_id:
                    guest_id = step.guest_id
                journal_for_log = guest_journal_output if step.kind == "vm_stop" else None
                pid_for_log = active_launch.pid if step.kind == "vm_stop" and active_launch is not None else None
                step_logger.log_step(
                    step,
                    sr,
                    command=qemu_cmd,
                    guest_id=guest_id,
                    guest_journal=journal_for_log,
                    process_id=pid_for_log,
                )

            _flush(_step_result_line(sr, is_last))

            if sr.result in ("fail", "error"):
                if sr.stderr:
                    gutter = "   " if is_last else "│  "
                    for line in sr.stderr.strip().splitlines()[:5]:
                        _flush(f"   {gutter}   {line}")
                combined = (sr.stderr or "") + (sr.stdout or "")
                for pattern, hint_msg in step.hints:
                    if pattern in combined:
                        gutter = "   " if is_last else "│  "
                        _flush(f"   {gutter}   [Hint] {hint_msg}")
                        break
                if step.type == "setup":
                    overall = "fail"
                    for j, remaining in enumerate(steps[i + 1:], i + 1):
                        skip = StepResult(step=remaining, result="skip")
                        step_results.append(skip)
                        _flush(_step_result_line(skip, j == total_steps - 1))
                    break
                elif step.type == "required":
                    overall = "fail"

        passed = sum(1 for s in step_results if s.result == "pass")
        failed = sum(1 for s in step_results if s.result in ("fail", "error"))
        icon = _RESULT_LABEL.get(overall, "????")
        counts = f"{passed}/{total_steps} passed" if not failed else f"{failed}/{total_steps} failed"
        suffix = f" {counts} [{icon}]"
        name_part = f"   result:"
        avail = _LINE_WIDTH - len(name_part) - len(suffix)
        _flush(f"{name_part}{' ' * max(avail, 2)}{suffix}")

        return TestResult(
            test=test, result=overall, step_results=step_results,
            started_at=started_at, completed_at=datetime.now(timezone.utc).isoformat(),
        )
    finally:
        if launch is not None:
            stop_vm(launch)


#: Ordering used to fold many test results into one certification result.
#: A later test must never mask a worse earlier one. "skip" is included for
#: forward compatibility — StepResult already has that state, and a test-level
#: skip belongs between pass and fail.
_RESULT_SEVERITY = {"pass": 0, "skip": 1, "fail": 2, "error": 3}


def _worse_result(current: str, candidate: str) -> str:
    """Return whichever of the two results is more severe.

    An unrecognised state ranks above every known one, so a typo surfaces
    loudly rather than silently masking a real failure.
    """
    unknown = max(_RESULT_SEVERITY.values()) + 1
    current_severity = _RESULT_SEVERITY.get(current, unknown)
    candidate_severity = _RESULT_SEVERITY.get(candidate, unknown)
    return candidate if candidate_severity > current_severity else current


def execute_certification(
    cert: CertificationDefinition,
    guest_path: Path,
    *,
    artifacts_root: Path,
    qemu_binary: str | None = None,
    ovmf_path: str | None = None,
    environment: dict[str, str | None] | None = None,
    allow_host_changes: bool = False,
    debug: bool = False,
) -> CertificationResult:
    """Run all tests in a certification with live output."""
    started_at = datetime.now(timezone.utc).isoformat()
    test_results: list[TestResult] = []
    overall = "pass"

    _section(f"Certification {cert.version}")
    _flush(f"   {cert.description}")
    if cert.max_certification_level:
        _flush(f"   Max certification level: {cert.max_certification_level}")
    _flush("")

    current_level = None
    for test in cert.tests:
        if test.level != current_level:
            if test.level:
                _flush(f"   ── {test.level} ──")
            current_level = test.level

        tr = execute_test(
            test,
            guest_path,
            artifacts_root=artifacts_root,
            certification_version=cert.version,
            qemu_binary=qemu_binary,
            ovmf_path=ovmf_path,
            environment=environment,
            allow_host_changes=allow_host_changes,
            debug=debug,
        )
        test_results.append(tr)
        overall = _worse_result(overall, tr.result)
        _flush("")

    icon = _RESULT_LABEL.get(overall, "????")
    passed = sum(1 for t in test_results if t.result == "pass")
    label = f"   Certification {cert.version}:"
    suffix = f" {passed}/{len(test_results)} passed [{icon}]"
    _flush(f"{label}{' ' * max(_LINE_WIDTH - len(label) - len(suffix), 2)}{suffix}")
    _flush("")

    return CertificationResult(
        certification=cert, result=overall, test_results=test_results,
        started_at=started_at, completed_at=datetime.now(timezone.utc).isoformat(),
    )


def _highest_certified_level(cr: CertificationResult) -> str | None:
    """Determine the highest certification level achieved.

    Walks the manifest's full ordered level list. A level counts as
    achieved only if every prior level was also run and passed.
    Returns None if no contiguous chain of passing levels exists
    (e.g. level 0 was skipped or failed).

    When ``max_certification_level`` is set on the certification, the
    result is clamped so it never exceeds that cap — even if higher
    levels ran and passed.
    """
    # Build a map: level -> list of results for tests at that level
    results_by_level: dict[str, list[str]] = {}
    for tr in cr.test_results:
        if tr.test.level:
            results_by_level.setdefault(tr.test.level, []).append(tr.result)

    highest = None
    for level in cr.certification.all_levels:
        level_results = results_by_level.get(level)
        if not level_results:
            # Level was not run (filtered out) — chain broken
            break
        if any(r != "pass" for r in level_results):
            # Level had a failure — chain broken
            break
        highest = level

    # Clamp to max_certification_level if set.
    cap = cr.certification.max_certification_level
    if highest is not None and cap is not None:
        all_levels = cr.certification.all_levels
        if all_levels.index(cap) < all_levels.index(highest):
            highest = cap

    return highest


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    guest_path = Path(args.path_to_guest)

    if not guest_path.exists():
        print(f"Error: guest path does not exist: {guest_path}", file=sys.stderr)
        return 1

    qemu_override: str | None = None
    if args.qemu_binary is not None:
        if not args.qemu_binary.is_file():
            print(f"Error: QEMU binary not found: {args.qemu_binary}", file=sys.stderr)
            return 1
        qemu_override = str(args.qemu_binary.resolve())

    ovmf_override: str | None = None
    if args.ovmf is not None:
        if not args.ovmf.is_file():
            print(f"Error: OVMF image not found: {args.ovmf}", file=sys.stderr)
            return 1
        ovmf_override = str(args.ovmf.resolve())

    try:
        configure_tools(snphost=args.snphost_path, snpguest=args.snpguest_path)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    # Resolve effective binaries for environment detection
    effective_qemu = qemu_override or DEFAULT_QEMU_BINARY
    effective_ovmf = ovmf_override or find_ovmf_path()

    environment = detect_environment(
        qemu_binary=effective_qemu,
        ovmf_path=effective_ovmf,
    )

    cert_dir = Path(__file__).resolve().parent / "cert_tests"

    version_filters = _parse_version_filters(args.versions)
    processor_line = None
    if version_filters:
        manifest_entries = discover_manifests(cert_dir, version_filters)
    else:
        try:
            manifest_entries, processor_line = manifests_for_processor(cert_dir)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if not manifest_entries:
        print(
            "Error: no manifest.toml found in cert_tests/*/",
            file=sys.stderr,
        )
        return 1

    _flush(f"   Guest:  {guest_path}")
    if processor_line:
        _flush(f"   Processor: {processor_line}")
    if environment.get("project_version"):
        _flush(f"   Project version: {environment['project_version']}")
    if environment.get("host_os_pretty_name"):
        _flush(f"   Host:   {environment['host_os_pretty_name']}")
    if environment.get("kernel_version"):
        _flush(f"   Kernel: {environment['kernel_version']}")
    if environment.get("qemu_version"):
        _flush(f"   QEMU:   {environment['qemu_version']}")
    elif effective_qemu:
        _flush(f"   QEMU:   {effective_qemu}")
    if environment.get("ovmf_version"):
        _flush(f"   OVMF:   {environment['ovmf_version']}")
    elif effective_ovmf:
        _flush(f"   OVMF:   {effective_ovmf}")
    for tool in (SNPHOST, SNPGUEST):
        _flush(_format_tool_line(tool, environment))
    if is_overridden(SNPGUEST):
        _flush("   Note:   --snpguest-path applies to host-side steps only; "
               "guest steps use the snpguest in the guest image")
    _flush("")

    _print_host_changes_notice(manifest_entries, args.allow_host_changes)

    total_tests = 0
    total_passed = 0

    # ── Run prerequisites (once, gates all certifications) ───────
    prereqs = load_prereqs(cert_dir)
    if prereqs:
        _section("Prerequisites")
        _flush("")
        prereq_results = []
        for test in prereqs:
            tr = execute_test(
                test,
                guest_path,
                artifacts_root=args.artifacts_dir,
                certification_version=None,
                qemu_binary=qemu_override,
                ovmf_path=ovmf_override,
                environment=environment,
                allow_host_changes=args.allow_host_changes,
                debug=args.debug,
            )
            prereq_results.append(tr)
            _flush("")

        total_tests += len(prereq_results)
        total_passed += sum(1 for r in prereq_results if r.result == "pass")

        if any(r.result != "pass" for r in prereq_results):
            label = "   Prerequisites:"
            suffix = f" {total_passed}/{total_tests} passed [FAIL]"
            _flush(f"{label}{' ' * max(_LINE_WIDTH - len(label) - len(suffix), 2)}{suffix}")
            _flush("   Skipping all certifications.")
            return 1
        label = "   Prerequisites:"
        suffix = f" {total_passed}/{total_tests} passed [PASS]"
        _flush(f"{label}{' ' * max(_LINE_WIDTH - len(label) - len(suffix), 2)}{suffix}")
        _flush("")

    # ── Run certifications ───────────────────────────────────────
    cert_results: list[CertificationResult] = []
    for manifest_path, level_filters in manifest_entries:
        cert = load_manifest(manifest_path)
        cert = _filter_tests(cert, level_filters)
        if not cert.tests:
            levels = ", ".join(level_filters)
            print(f"Warning: no tests match level filter(s) {levels!r} "
                  f"in certification {cert.version}", file=sys.stderr)
            continue
        cr = execute_certification(
            cert,
            guest_path,
            artifacts_root=args.artifacts_dir,
            qemu_binary=qemu_override,
            ovmf_path=ovmf_override,
            environment=environment,
            allow_host_changes=args.allow_host_changes,
            debug=args.debug,
        )
        cert_results.append(cr)
        total_tests += len(cr.test_results)
        total_passed += sum(1 for tr in cr.test_results if tr.result == "pass")

        certified_level = _highest_certified_level(cr)
        json_path = write_json(cr, certified_level, args.output_dir, environment=environment)
        md_path = write_markdown(cr, certified_level, args.output_dir, environment=environment)
        _flush(f"   Wrote {json_path}")
        _flush(f"   Wrote {md_path}")
        _flush("")

    # ── Summary ──────────────────────────────────────────────────
    _section("Summary")
    for cr in cert_results:
        highest_passing = _highest_certified_level(cr)
        badge = highest_passing or "---"
        label = f"   Certification {cr.certification.version}:"
        suffix = f" [{badge}]"
        _flush(f"{label}{' ' * max(_LINE_WIDTH - len(label) - len(suffix), 2)}{suffix}")
    _flush("")

    return 1 if any(cr.result != "pass" for cr in cert_results) else 0
