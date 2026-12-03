"""What the Codex runtime needs on Windows: its environment, sandbox mode and state folder."""

import os
import shutil
from pathlib import Path

# Windows programs fail in confusing ways without these. None of them carries a credential.
HOST_VARIABLES = frozenset(
    {
        "ALLUSERSPROFILE",
        "APPDATA",
        "COMSPEC",
        "HOMEDRIVE",
        "HOMEPATH",
        "LOCALAPPDATA",
        "NUMBER_OF_PROCESSORS",
        "PATHEXT",
        "PROCESSOR_ARCHITECTURE",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "SYSTEMDRIVE",
        "TEMP",
        "TMP",
        "USERNAME",
        "USERPROFILE",
        "WINDIR",
    }
)
# The subset passed on to the commands the agent runs. Profile folders stay out.
SHELL_VARIABLES = (
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "PROGRAMDATA",
    "PROGRAMFILES",
)
# Only the elevated sandbox can restrict what is read. The other Windows mode refuses to run
# Aedrova's permission profile, and running without a sandbox is not an option.
SANDBOX_ARGUMENTS = ["-c", 'windows.sandbox="elevated"']

SETUP_FAILED = (
    "Windows could not start the build sandbox. The first build asks for administrator "
    "approval to set it up. Send the request again and choose Yes when Windows asks. If you "
    "cannot approve it, ask whoever manages this computer. Nothing was applied or published."
)


def shell_environment(project, run_dir=None):
    """Variables for the agent's commands, with a scratch folder beside the project copy."""
    host = {key.upper(): value for key, value in os.environ.items()}
    result = {key: host[key] for key in SHELL_VARIABLES if key in host}
    scratch = scratch_folder(project, run_dir)
    scratch.mkdir(parents=True, exist_ok=True)
    result["TEMP"] = result["TMP"] = str(scratch)
    return result


def scratch_folder(project, run_dir=None):
    """Beside an isolated copy, or inside the run folder when the real project is edited."""
    if run_dir is not None:
        return Path(run_dir).resolve() / "scratch"
    root = Path(project).resolve()
    return root.parent / (root.name + "-tmp")


def app_scratch_folder(project):
    """Temporary files for the person's app while the agent runs it, kept in Aedrova's own
    folder so nothing appears beside their real project."""
    import hashlib

    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    key = hashlib.sha256(str(Path(project).resolve()).encode("utf-8")).hexdigest()[:16]
    return Path(base) / "Aedrova" / "app-runs" / key


def state_folder():
    """A lasting Codex home. The sandbox setup is recorded there, so a temporary one would
    ask for administrator approval on every build."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    folder = Path(base) / "Aedrova" / "codex-runtime"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def discard_run_state(folder):
    """Keep only the sandbox setup. Sign-in copies, logs and settings go after each run."""
    for entry in Path(folder).iterdir():
        if entry.name.startswith(".sandbox") or entry.name == "cap_sid":
            continue
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink()
        except OSError:
            pass  # another run still has it open; the next one removes it
