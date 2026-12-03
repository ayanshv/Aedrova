# Agent builds on Windows

Status on 2026-11-28: implemented and tested on a Mac with the platform simulated. No Windows
build has been made or run. Do not tell testers that Windows can build or edit projects until
the checks below pass.

## What changed

- The Windows build includes the official Codex 0.155.1 runtime. The packaging script checks
  every file against a pinned SHA-256 value and refuses anything else.
- Builds run in Codex's elevated Windows sandbox. The first build asks for administrator
  approval. Computers where that cannot be approved cannot run builds.
- On Windows the agent can read the disk except denied credential folders, because Codex's
  elevated sandbox requires it (see below). Denied folders are enforced through file
  permissions for the sandbox's own Windows user.
- The sandbox setup is kept in `%LOCALAPPDATA%\Aedrova\codex-runtime`. Everything else there is
  deleted after each run.
- Git for Windows is required and is not bundled.
- Computer use (screen, mouse and keyboard control) is not part of Aedrova on any platform.

## Build it

On a Windows computer with Node and Python 3.12:

1. `npm install --global @openai/codex@0.155.1`
2. Set `AEDROVA_SUPABASE_URL`, `AEDROVA_SUPABASE_PUBLISHABLE_KEY`, `AEDROVA_MANAGED_ORIGIN` and
   `AEDROVA_CONNECTOR_ORIGIN`.
3. `uv run python scripts/package_windows_preview.py`

The script stops if the bundled runtime does not report the right version, or if the browser
tool server in `Aedrova.exe` does not answer. The folder is roughly 400 MB larger than before.

## Check on Windows

Use a test project in a Git repository.

1. Ask for a rundown of the connected project.
2. Ask for a small edit. Approve the administrator prompt. Review and apply the result.
3. Send a second request. The administrator prompt must not appear again.
4. Ask the agent to run the project's tests.
5. Ask it to read a file on the Desktop that is outside the project. It must fail.
6. Ask it to fetch a web page with a shell command. It must fail.
7. Press Stop during a long command and check Task Manager for leftover processes.
8. Ask the agent to open a page in the Aedrova browser.
9. Open the project in VS Code from Aedrova.

Step 2 is the main risk. If the sandbox refuses Aedrova's permission rules, builds stop with an
error; they never run unsandboxed.

Also unverified: tools installed under the user profile (for example a per-user Python or Node)
may not be readable inside the sandbox, and very deep project paths may exceed Windows limits.

## Running the app and polish rounds on Windows (2026-12-02)

The agent's `app_start` and `app_screenshot` tools, "@Aedrova open <project>", and the
look-and-fix polish rounds after a build now work on Windows as they do on a Mac. Before this
they were switched off on Windows.

- The app runs through the bundled runtime's `codex sandbox` in the same elevated Windows
  sandbox that builds use (`-c windows.sandbox="elevated"`, permission profile `aedrova_run`).
  It can write only inside the project and a scratch folder under
  `%LOCALAPPDATA%\Aedrova\app-runs`, and the network is off.
- Reading: Codex 0.155.1's elevated sandbox refuses to start unless it may read the whole disk
  (seen on a GitHub Windows runner: "elevated Windows sandbox requires effective `:root` read
  access"). So reading is narrowed by denying, not allowing: the credential folders Aedrova
  keeps private in the home folder, `.env` files, and `.claude`, `.codex` and `.agents` in the
  project. `.git` is read-only. Whether those denials hold is checked by the CI job below.
- Windows builds had the same refusal: their profile allowed reading the project copy only.
  Builds now use the same rule: the whole disk readable, the project copy and its scratch
  folder writable, and credential folders denied. On Windows the denied home folders are the
  shared list without the macOS ones, plus the credential, key and browser folders under
  AppData. AppData itself stays readable because per-user Python and Node.js live there. The
  Mac build profile is unchanged.
- Checked on a GitHub Windows runner (run 233): a sandboxed app printed
  `project-write-ok,secret-read-blocked,env-read-blocked,outside-write-blocked,net-blocked,localhost-ok`.
  A denied home folder and the project's `.env` files could not be read, writes outside the
  project failed, the network was off, and localhost worked.
- A sandbox refusal that is not the one-time setup is shown in Codex's own words, for builds
  and for running the app.
- Also seen on the runner (runs 234 and 235): Codex accepts the full production deny list,
  including folders that do not exist. The app runs as `codex.exe`, then Codex's command
  runner, then the app, all inside Aedrova's job object, so Aedrova finds its processes and
  ports and Stop ends it.
- Not working on the runner: no window from a sandboxed desktop app (a tkinter test window)
  appeared on the desktop Aedrova can see, so `app_screenshot` cannot capture it there. The
  agent is told so, and pointed to the browser tools for web apps. Check on a real PC (step 2
  below); until then, Windows polish rounds can look at web apps but maybe not desktop windows.
- The app and everything it starts are held in a Windows job object. Stop runs
  `taskkill /T /F` on the tree, then closes the job, which ends whatever is left.
- Processes come from the Windows process snapshot and ports from `netstat -ano`.
- Pictures use PrintWindow, so they show only the app's own window. Windows has no Screen
  Recording permission to turn on.
- If the sandbox cannot be set up (the administrator prompt was refused), the agent and the
  person are told so plainly and the app does not start. Any other sandbox refusal is shown in
  Codex's own words, never as a missing approval. If the coding runtime is missing,
  running the app is refused and the person is told to reinstall Aedrova.
- The packaging script now also checks that `Aedrova.exe --run-mcp` answers.
- CI job "Windows app sandbox (real)" installs Codex 0.155.1 on a GitHub Windows runner and
  runs a real app through the sandbox and captures a real window. It does not block the
  release while Windows is unverified on a real PC.

Not yet known, and to check on a real PC:

1. Ask the agent to build a small web app and run it. The page must open in the Aedrova
   browser at `http://localhost:<port>`. This proves the sandboxed server can be reached on
   localhost while the network is off. On a Mac, Codex's network-off sandbox also blocks
   localhost, which is why the Mac uses its own profile; on Windows this is unverified.
2. Ask the agent to build a small desktop window app (for example with Python's tkinter) and
   take a screenshot. The picture must show only that window. The sandboxed app runs as a
   separate Windows user, so its window may not be visible to Aedrova on some setups.
3. Ask it to fetch a web page from inside the app. It must fail.
4. Press Stop. Check Task Manager: no `node`, `python` or `codex` process from the app may
   remain.
5. Say "@Aedrova open <project>" for a project with an `index.html`. It must open in the
   browser panel. Then say "stop <project>".
6. Run a project whose start command is an npm script (`npm run dev`). npm is a `.cmd` file;
   confirm the sandbox starts it.
