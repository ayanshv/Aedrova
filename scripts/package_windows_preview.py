"""Build an unsigned Windows preview for internal release acceptance."""

import hashlib
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import windows_runtime  # noqa: E402

from aedrova.agents.managed import application_origin, connector_origin  # noqa: E402
from aedrova.identity.service import Connection  # noqa: E402


def bundled_assets(source, destination):
    """A fresh copy of the app's assets, so the build's own settings can replace the repo's."""
    import shutil

    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)
    return destination


def check_settings(folder, expected):
    """Fail the build unless the packaged app carries exactly the settings it was built with."""
    found = list(Path(folder).rglob("public-config.json"))
    if len(found) != 1:
        raise RuntimeError(f"Expected one packaged public-config.json, found {len(found)}.")
    if json.loads(found[0].read_text(encoding="utf-8")) != expected:
        raise RuntimeError("The packaged public settings are not the ones this build was given.")


def main():
    if sys.platform != "win32":
        raise SystemExit("Build the Windows preview on Windows.")
    source = ROOT / "src" / "aedrova"
    output = ROOT / "dist" / "windows-preview"
    work = ROOT / "build" / "windows-preview"
    work.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_release_secrets.py"), "--tracked"],
        check=True,
        cwd=ROOT,
    )
    runtime = windows_runtime.locate()
    assets = bundled_assets(source / "desktop/assets", work / "assets")
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        "Aedrova",
        "--icon",
        str(source / "desktop/assets/aedrova.ico"),
        "--copy-metadata",
        "aedrova",
        "--paths",
        str(source.parent),
        "--distpath",
        str(output),
        "--workpath",
        str(work),
        "--specpath",
        str(work),
        "--add-data",
        f"{assets}{os.pathsep}aedrova/desktop/assets",
        "--add-data",
        f"{source / 'localization/models.json'}{os.pathsep}aedrova/localization",
        *windows_runtime.data_arguments(runtime),
    ]
    # The beta build talks to the staging service; its public settings come from the environment.
    # They replace the repository's copy inside the one assets folder that is bundled. Adding
    # them as a second file at the same place let PyInstaller keep either copy, and a build
    # shipped pointing at the wrong service.
    connection = Connection.from_environment()
    if connection:
        config_path = assets / "public-config.json"
        config_path.write_text(
            json.dumps(
                {
                    "supabase_url": connection.url,
                    "supabase_publishable_key": connection.public_key,
                    "managed_origin": application_origin(),
                    "connector_origin": connector_origin(),
                    "ai_access_mode": "included",
                    "meeting_context_enabled": False,
                    "hosted_calls_enabled": False,
                }
            ),
            encoding="utf-8",
        )
    for module in (
        "claude_agent_sdk",
        "faster_whisper",
        "av",
        "onnxruntime",
        "ctranslate2",
        "sentencepiece",
        "keyring",
        "livekit.rtc",
        "livekit.protocol",
        "pygments",
        # Native toast notifications.
        "winrt",
    ):
        command.extend(["--collect-all", module])
    for module in ("py3langid", "sacremoses"):
        command.extend(["--collect-data", module])
    subprocess.run([*command, str(ROOT / "scripts" / "app_entry.py")], check=True, cwd=ROOT)
    # Testers get an installer; the folder it is made from stays in the artifact for the zip.
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    compiler = Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe")
    subprocess.run(
        [str(compiler), f"/DAppVersion={version}", str(ROOT / "scripts/windows-preview.iss")],
        check=True,
        cwd=ROOT,
    )
    installer = output / "Aedrova-Windows-Preview.exe"
    installed = work / "installed"
    subprocess.run(
        [str(installer), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={installed}"],
        check=True,
        timeout=120,
    )
    exe = installed / "Aedrova.exe"
    report = work / "smoke.json"
    report.unlink(missing_ok=True)
    subprocess.run(
        [str(exe), "--smoke-report", str(report), "--settings-file", str(work / "smoke.ini")],
        check=True,
        timeout=60,
        cwd=ROOT,
    )
    smoke = json.loads(report.read_text(encoding="utf-8"))
    if not smoke["packaged"] or not smoke["screenshot_saved"]:
        raise RuntimeError("The frozen Windows preview did not pass the startup smoke check.")
    windows_runtime.check_build(installed)
    if connection:
        check_settings(installed, json.loads(config_path.read_text(encoding="utf-8")))
    subprocess.run(
        [str(installed / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
        check=True,
        timeout=60,
    )
    if exe.exists():
        raise RuntimeError("The Windows preview did not uninstall cleanly.")
    with (output / "Aedrova" / "Aedrova.exe").open("rb") as artifact:
        executable_digest = hashlib.file_digest(artifact, "sha256").hexdigest()
    with installer.open("rb") as artifact:
        digest = hashlib.file_digest(artifact, "sha256").hexdigest()
    (output / "manifest.json").write_text(
        json.dumps(
            {
                "installer_sha256": digest,
                "executable_sha256": executable_digest,
                "version": version,
                "architecture": "x86_64",
                "scope": "unsigned internal preview",
                "public_release": False,
                "uninstall_verified": True,
                "codex_version": windows_runtime.CODEX_VERSION,
                "smoke": smoke,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
