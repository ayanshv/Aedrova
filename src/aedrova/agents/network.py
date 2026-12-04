"""What the build agent's shell may reach on the network.

Codex's own domain proxy enforces this: the sandbox blocks direct sockets, and every request
goes through a local proxy that only lets these hosts through. Installing dependencies and
reading documentation work; sending project code to an arbitrary server does not.
Loopback stays open so the agent can start and test a local dev server.
"""

import json

ALLOWED_DOMAINS = (
    # JavaScript
    "registry.npmjs.org",
    "registry.yarnpkg.com",
    "repo.yarnpkg.com",
    "registry.npmmirror.com",
    "nodejs.org",
    "deno.land",
    "jsr.io",
    "bun.sh",
    # Python
    "pypi.org",
    "*.pythonhosted.org",
    "astral.sh",
    "docs.python.org",
    # Rust, Go, Ruby, PHP, Java, .NET, Dart
    "crates.io",
    "static.crates.io",
    "index.crates.io",
    "static.rust-lang.org",
    "doc.rust-lang.org",
    "docs.rs",
    "proxy.golang.org",
    "sum.golang.org",
    "go.dev",
    "pkg.go.dev",
    "rubygems.org",
    "index.rubygems.org",
    "repo.packagist.org",
    "packagist.org",
    "repo.maven.apache.org",
    "repo1.maven.org",
    "services.gradle.org",
    "plugins.gradle.org",
    "api.nuget.org",
    "pub.dev",
    # Source hosts and release downloads
    "github.com",
    "codeload.github.com",
    "objects.githubusercontent.com",
    "raw.githubusercontent.com",
    "gitlab.com",
    # Documentation people build with
    "developer.mozilla.org",
    "react.dev",
    "nextjs.org",
    "vuejs.org",
    "svelte.dev",
    "tailwindcss.com",
    "vitejs.dev",
    "vite.dev",
    "typescriptlang.org",
    "www.typescriptlang.org",
    "supabase.com",
    "fastapi.tiangolo.com",
    "docs.djangoproject.com",
    "flask.palletsprojects.com",
    "doc.qt.io",
    "developer.apple.com",
    "learn.microsoft.com",
    "docs.github.com",
    "stackoverflow.com",
)


def codex_network(windows):
    """Codex `-c` arguments for the agent's network. The same allowlist on every platform.

    `windows` is kept so callers can say which platform they build for; Codex's proxy enforces
    the list inside its elevated Windows sandbox too (tests/test_windows_agent_network.py).
    """
    del windows
    domains = ",".join(json.dumps(domain) + '="allow"' for domain in ALLOWED_DOMAINS)
    return [
        "-c",
        "features.network_proxy=true",
        "-c",
        "permissions.aedrova.network={enabled=true,allow_local_binding=true,domains={"
        + domains
        + "}}",
    ]
