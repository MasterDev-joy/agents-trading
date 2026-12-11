"""Hygiène du dépôt : aucun secret, données et rapports ignorés (spécification 20.5 et 20.8)."""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SKIPPED_DIRS = {".venv", ".git", ".pytest_cache", ".ruff_cache", "__pycache__", "data", "reports"}
# Les valeurs factices des tests commencent par « fake- » et sont autorisées.
SECRET_ASSIGNMENT = re.compile(
    r"(API_KEY|API_SECRET|BOT_TOKEN|HEARTBEAT_URL)\s*=\s*[\"']?(?!fake-)[A-Za-z0-9_\-./:]{8,}"
)
REQUIRED_IGNORES = [
    ".venv/",
    "/data/*",
    "/reports/*",
    ".env",
    "*.sqlite",
    "*.log",
    "secrets*.env",
]


def _text_files() -> list[Path]:
    files = []
    for path in REPO_ROOT.rglob("*"):
        relative_parts = path.relative_to(REPO_ROOT).parts
        if not path.is_file() or SKIPPED_DIRS & set(relative_parts):
            continue
        if path.suffix in {".py", ".toml", ".md", ".txt", ".ps1", ".sh", ".example", ""}:
            files.append(path)
    return files


def test_gitignore_protects_data_reports_and_secrets() -> None:
    lines = {line.strip() for line in (REPO_ROOT / ".gitignore").read_text("utf-8").splitlines()}
    for required in REQUIRED_IGNORES:
        assert required in lines, f".gitignore doit contenir {required}"


def test_no_secret_assignment_in_tracked_text_files() -> None:
    offenders = []
    for path in _text_files():
        if path.name == "test_repo_hygiene.py":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if SECRET_ASSIGNMENT.search(text):
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert not offenders, f"valeur ressemblant à un secret dans : {offenders}"


def test_env_example_has_no_real_values() -> None:
    for line in (REPO_ROOT / ".env.example").read_text("utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        assert key == "AGENT_TRADING_ENV" and value == "BACKTEST", f"valeur inattendue : {line}"
