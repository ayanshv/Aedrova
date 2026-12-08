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

# Where Windows keeps sign-ins, keys and browser data inside the home folder. AppData as a whole
# stays readable: per-user Python and Node.js installs live there.
APPDATA_PRIVATE_PATHS = (
    "AppData/Roaming/GitHub CLI",
    "AppData/Roaming/gh",
    "AppData/Roaming/Microsoft/Credentials",
    "AppData/Local/Microsoft/Credentials",
    "AppData/Roaming/Microsoft/Protect",
    "AppData/Roaming/Microsoft/Crypto",
    "AppData/Roaming/Microsoft/SystemCertificates",
    "AppData/Local/Google/Chrome",
    "AppData/Local/Microsoft/Edge",
    "AppData/Local/BraveSoftware",
    "AppData/Roaming/Mozilla",
    "AppData/Roaming/Opera Software",
    "AppData/Roaming/Code/User/globalStorage",
    "AppData/Roaming/npm-cache/_cacache",
    "AppData/Roaming/Docker",
    "AppData/Roaming/gcloud",
    "AppData/Roaming/Slack",
    "AppData/Roaming/discord",
    "AppData/Local/1Password",
    "AppData/Roaming/Bitwarden",
)


def private_paths(home_paths):
    """The home-folder paths to deny on Windows: the shared list without macOS folders, and
    the Windows credential stores in place of all of AppData."""
    kept = [p for p in home_paths if p != "AppData" and not p.startswith("Library/")]
    return tuple(dict.fromkeys([*kept, *APPDATA_PRIVATE_PATHS]))


SETUP_FAILED = (
    "Windows could not start the build sandbox. The first build asks for administrator "
    "approval to set it up. Send the request again and choose Yes when Windows asks. If you "
    "cannot approve it, ask whoever manages this computer. Nothing was applied or published."
)


def sandbox_refusal(message):
    """Codex's own words for a sandbox that did not start, or SETUP_FAILED when the one-time
    administrator setup is what failed. A wrong profile is never presented as an approval."""
    lines = [line.strip() for line in str(message or "").splitlines() if line.strip()]
    failure = next((line for line in lines if "sandbox" in line.lower()), "")
    lowered = failure.lower()
    if not failure or "setup" in lowered or "elevation" in lowered or "cancel" in lowered:
        return SETUP_FAILED
    return (
        "Windows could not start the build sandbox. Codex said: "
        + failure[:300].rstrip(".")
        + ". Nothing was applied or published."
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


SESSION_DAYS = 14  # kept build conversations older than this are removed


def discard_run_state(folder, *, keep_sessions=False):
    """Keep only the sandbox setup, and the saved build conversations when asked.

    Sign-in copies, logs and settings go after each run. Kept conversations let a stopped build
    resume; they are pruned after SESSION_DAYS days.
    """
    import time

    for entry in Path(folder).iterdir():
        if entry.name.startswith(".sandbox") or entry.name == "cap_sid":
            continue
        if keep_sessions and entry.name == "sessions" and entry.is_dir():
            cutoff = time.time() - SESSION_DAYS * 86400
            for rollout in entry.rglob("*.jsonl"):
                try:
                    if rollout.stat().st_mtime < cutoff:
                        rollout.unlink()
                except OSError:
                    pass
            continue
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink()
        except OSError:
            pass  # another run still has it open; the next one removes it
