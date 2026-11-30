"""Chapter 1 mini-project: `brightdesk doctor` checks that a workbench is set up safely.

Each check returns a CheckResult. The command prints one line per check and exits with
code 1 if any check FAILS (warnings do not fail the run).
"""

from __future__ import annotations

import argparse  # Type of the parsed command-line arguments
import subprocess  # Ask git whether .env is ignored
import sys  # Python version + stderr
from dataclasses import dataclass  # A tiny record type for results
from pathlib import Path  # Paths that work on Windows, macOS and Linux
from typing import Literal  # Restrict status to three values

from brightdesk.config import Settings  # The settings class whose fields we compare against

Status = Literal["ok", "warn", "fail"]  # The three possible outcomes of a check

# Which settings field holds the API key each provider needs (None = no key required).
PROVIDER_KEY_FIELD: dict[str, str | None] = {
    "anthropic": "anthropic_api_key",
    "openai": "openai_api_key",
    "local": None,  # Ollama and friends need no key
    "fake": None,  # The FakeLLM never calls a network
}


@dataclass(frozen=True)  # frozen=True: results cannot be modified after creation
class CheckResult:
    """The outcome of one check."""

    name: str  # Short label, e.g. "python"
    status: Status  # "ok", "warn" or "fail"
    detail: str  # One human-readable sentence


def check_python(version: tuple[int, int] | None = None) -> CheckResult:
    """The book standardizes on Python 3.13 or newer."""
    major, minor = version or sys.version_info[:2]  # e.g. (3, 13)
    if (major, minor) >= (3, 13):  # Tuples compare element by element
        return CheckResult("python", "ok", f"Python {major}.{minor}")
    return CheckResult("python", "fail", f"Python {major}.{minor} found; need 3.13+")


def env_example_keys(path: Path) -> set[str]:
    """Return the variable names declared in a .env-style file (comments ignored)."""
    keys: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():  # One variable per line
        line = line.strip()  # Ignore surrounding whitespace
        if not line or line.startswith("#"):  # Skip blank lines and comments
            continue
        name, sep, _value = line.partition("=")  # "LOG_LEVEL=INFO" -> ("LOG_LEVEL", "=", "INFO")
        if sep:  # Only lines that actually contain "="
            keys.add(name.strip().upper())  # Env var names are case-insensitive for our Settings
    return keys


def check_env_example(root: Path) -> CheckResult:
    """.env.example must exist and document every setting."""
    path = root / ".env.example"
    if not path.exists():  # New teammates copy this file to create their .env
        return CheckResult("env-example", "fail", ".env.example is missing")
    expected = {name.upper() for name in Settings.model_fields}  # Every field = one env var
    missing = sorted(expected - env_example_keys(path))  # Settings nobody documented
    if missing:
        return CheckResult("env-example", "warn", f"undocumented settings: {', '.join(missing)}")
    return CheckResult("env-example", "ok", f"documents all {len(expected)} settings")


def check_env_ignored(root: Path) -> CheckResult:
    """.env must be ignored by git AND must not already be tracked."""
    try:
        tracked = subprocess.run(  # `git ls-files .env` prints ".env" if git tracks it
            ["git", "ls-files", ".env"], cwd=root, capture_output=True, text=True, check=False
        )
        ignored = subprocess.run(  # `git check-ignore` exits 0 if the path is ignored
            ["git", "check-ignore", "-q", ".env"], cwd=root, capture_output=True, check=False
        )
    except FileNotFoundError:  # git is not installed at all
        return CheckResult("gitignore", "warn", "git not found; cannot check .env")
    if tracked.returncode != 0:  # 128 = not inside a git repository
        return CheckResult("gitignore", "warn", "not a git repository")
    if tracked.stdout.strip():  # Tracked files are NOT protected by .gitignore
        return CheckResult(
            "gitignore", "fail", ".env is committed: git rm --cached .env, rotate keys"
        )
    if ignored.returncode != 0:
        return CheckResult("gitignore", "fail", ".env is not in .gitignore")
    return CheckResult("gitignore", "ok", ".env is ignored by git")


def check_provider_key(settings: Settings) -> CheckResult:
    """The configured provider must have its API key (without ever printing the key)."""
    field = PROVIDER_KEY_FIELD[settings.llm_provider]  # Which key this provider needs
    if field is None:  # local/fake providers need no key
        return CheckResult("api-key", "ok", f"provider {settings.llm_provider!r} needs no key")
    secret = getattr(settings, field)  # A SecretStr or None
    if secret is None or not secret.get_secret_value():  # Missing or empty
        return CheckResult("api-key", "warn", f"{field.upper()} not set (live calls will fail)")
    return CheckResult("api-key", "ok", f"{field.upper()} is set")


def run_doctor(root: Path, settings: Settings) -> list[CheckResult]:
    """Run every check against a project directory."""
    return [
        check_python(),
        check_env_example(root),
        check_env_ignored(root),
        check_provider_key(settings),
    ]


def print_report(results: list[CheckResult]) -> int:
    """Print one line per check and return the process exit code."""
    symbols = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"}  # Fixed-width labels
    for result in results:
        print(f"[{symbols[result.status]}] {result.name:<12} {result.detail}")
    return 1 if any(r.status == "fail" for r in results) else 0  # Warnings don't fail the run


def cmd_doctor(args: argparse.Namespace, settings: Settings) -> int:
    """`brightdesk doctor`: the subcommand handler you register in cli.py."""
    return print_report(run_doctor(Path.cwd(), settings))  # Check the current project folder
