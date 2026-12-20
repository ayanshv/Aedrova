"""Run the four native checks on an interactive Windows desktop. Reject skips."""

import os
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
CHECKS = (
    "tests/test_windows_agent_network.py::test_the_agents_shell_reaches_registries_and_nothing_else",
    "tests/test_run_windows.py::test_a_real_app_runs_in_the_windows_sandbox_and_cannot_leave_it",
    "tests/test_run_windows.py::test_a_real_sandboxed_app_is_found_among_aedrovas_processes",
    "tests/test_run_windows.py::test_a_real_sandboxed_window_is_found_and_captured",
)


def main():
    if sys.platform != "win32":
        raise SystemExit("Run on an interactive Windows desktop with the Codex runtime installed.")
    from aedrova.runner.policy import available

    if not available():
        raise SystemExit("The Windows coding runtime is unavailable.")
    report = ROOT / "outputs" / "agent-validation" / "windows.xml"
    report.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "pytest", "--runxfail", "-v", f"--junitxml={report}", *CHECKS],
        cwd=ROOT,
        env={**os.environ, "AEDROVA_REAL_WINDOWS_SANDBOX": "1"},
        check=True,
    )
    cases = ElementTree.parse(report).findall(".//testcase")
    if len(cases) != len(CHECKS) or any(case.find("skipped") is not None for case in cases):
        raise SystemExit("Native verification incomplete. Inspect the Windows test report.")


if __name__ == "__main__":
    main()
