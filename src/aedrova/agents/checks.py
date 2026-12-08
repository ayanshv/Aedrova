"""The project checks Aedrova itself saw the agent run, and what really happened.

The agent's report is its own words. This list comes from the command events Codex sent,
so a claim that tests passed can be compared with what actually ran.
"""

import re

PATTERNS = (
    (
        "typecheck",
        r"\b(tsc\b(?!.*--init)|mypy|pyright|vue-tsc|svelte-check|npm run (typecheck|type-check|check-types)|flow check)",  # noqa: E501
    ),
    (
        "lint",
        r"\b(ruff check|eslint|flake8|pylint|clippy|golangci-lint|go vet|rubocop|stylelint|biome (check|lint)|(npm|pnpm|yarn|bun)( run)? lint)\b",  # noqa: E501
    ),
    (
        "test",
        r"\b(pytest|unittest|vitest|jest|mocha|playwright test|cypress run|cargo test|go test|make (test|tests|check)\b|rspec|phpunit|dotnet test|swift test|xcodebuild test|(npm|pnpm|yarn|bun)( run)? test)\b",  # noqa: E501
    ),
    (
        "build",
        r"\b((npm|pnpm|yarn|bun)( run)? build|next build|vite build|cargo build|go build|dotnet build|swift build|xcodebuild|gradle(w)? (build|assemble)|mvn (package|install)|make\b|python -m build|uv build)",  # noqa: E501
    ),
)
LOOKS = (  # reading, searching and looking up tools, in POSIX shells and PowerShell
    r"(?i)^\s*(\S*[/\\])?(rg|grep|cat|sed|head|tail|less|ls|dir|find|echo|printf|which|"
    r"where(\.exe)?|type|command -v|git (log|show|diff|grep)|get-content|gc|select-string|sls|"
    r"get-childitem|gci|get-command|gcm|get-item|test-path|write-output|write-host)\b"
)
LABELS = {"test": "Tests", "lint": "Lint", "typecheck": "Type check", "build": "Build"}


WRAPPERS = (
    r"^\s*\S*(?:ba|z)?sh\s+-l?c\s+(['\"])(.*)$",  # /bin/zsh -lc '...'
    # "C:\\...\\pwsh.exe" -NoProfile -Command "..." and powershell.exe -Command '...'
    r"(?i)^\s*(?:\"[^\"]*(?:pwsh|powershell)(?:\.exe)?\"|\S*(?:pwsh|powershell)(?:\.exe)?)"
    r"(?:\s+-\w+)*?\s+-c(?:ommand)?\s+(['\"])(.*)$",
    r"(?i)^\s*\S*cmd(?:\.exe)?\s+/[cs]\s+(['\"])(.*)$",  # cmd.exe /c "..."
)


def _inner(command):
    """The command a shell wrapper runs, such as `/bin/zsh -lc 'pytest'` or PowerShell's
    `pwsh -Command "npm test"`."""
    # Long commands are cut when recorded, so the closing quote may be missing.
    match = next(
        (m for m in (re.match(w, command, re.S) for w in WRAPPERS) if m),
        None,
    )
    if not match:
        return command
    inner = match.group(2).rstrip()
    return inner[:-1] if inner.endswith(match.group(1)) else inner


def kind(command):
    text = _inner(str(command or ""))
    if re.match(LOOKS, text):
        return None
    for name, pattern in PATTERNS:
        if re.search(pattern, text):
            return name
    return None


def report(results, *, changed=False):
    latest = {}
    for item in results or []:
        command = str(item.get("command", ""))
        if kind(command):
            latest.pop(command, None)  # the last run of a command is the one that counts
            latest[command] = item.get("exit_code")
    if not latest:
        return "No project checks ran during this build." if changed else ""
    lines = ["Checks Aedrova saw run:"]
    for command, code in latest.items():
        shown = _inner(command).strip()
        if len(shown) > 120:
            shown = shown[:117] + "..."
        if code == 0:
            state = "passed"
        elif code is None:
            state = "did not run to completion"
        else:
            state = f"failed (exit {code})"
        lines.append(f"- {LABELS[kind(command)]}: `{shown}` {state}")
    return "\n".join(lines)
