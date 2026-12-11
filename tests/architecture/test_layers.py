"""Test d'architecture : couches, pureté du noyau, horloge injectée (spécification 20.3 et 20.7).

Règles vérifiées sur le code source, sans l'exécuter :
1. Dépendances à sens unique entre paquets (common <- data, indicators <- strategy <- risk ...).
2. Noyau pur (common, indicators, strategy, risk, portfolio) : ni réseau, ni pandas, ni numpy.
3. Imports absolus uniquement.
4. Seul common/clock.py lit l'heure du système : la logique reçoit une horloge.
5. Tout paquet est déclaré dans la table des dépendances.

Note : le type Candle sera placé dans common (jalon J1) pour que la stratégie n'ait pas
besoin d'importer le paquet data, qui utilise le réseau.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "agent_trading"
ROOT_PACKAGE = "agent_trading"

ALLOWED_DEPENDENCIES: dict[str, set[str]] = {
    "common": set(),
    "data": {"common"},
    "indicators": {"common"},
    "strategy": {"common", "indicators"},
    "risk": {"common", "indicators", "strategy", "portfolio"},
    "portfolio": {"common"},
    "exchange": {"common"},
    "journal": {"common"},
    "backtest": {
        "common", "data", "indicators", "strategy", "risk", "exchange", "portfolio", "journal",
    },
    "execution": {"common", "exchange", "portfolio", "journal", "risk", "strategy"},
    "notify": {"common"},
    "scheduler": {
        "common", "data", "indicators", "strategy", "risk", "exchange", "portfolio", "journal",
        "execution", "notify",
    },
}  # fmt: skip

PURE_CORE = {"common", "indicators", "strategy", "risk", "portfolio"}
FORBIDDEN_IN_CORE = {"requests", "httpx", "socket", "urllib", "http", "pandas", "numpy"}
CLOCK_MODULE = SRC / "common" / "clock.py"
CLOCK_ROOTS = {"datetime", "date", "time"}
CLOCK_CALLS = {"now", "utcnow", "today", "time", "monotonic", "perf_counter"}


def _python_files() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def _package_of(path: Path) -> str | None:
    parts = path.relative_to(SRC).parts
    return parts[0] if len(parts) > 1 else None  # None = module de premier niveau (cli, ...)


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _imported_modules(tree: ast.Module) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
    return names


def test_every_package_is_declared_and_has_an_init() -> None:
    packages = {path.name for path in SRC.iterdir() if path.is_dir() and path.name != "__pycache__"}
    assert packages == set(ALLOWED_DEPENDENCIES), "paquet non déclaré dans la table des dépendances"
    for package in packages:
        assert (SRC / package / "__init__.py").is_file(), f"__init__.py manquant dans {package}"


def test_imports_are_absolute() -> None:
    offenders = [
        str(path.relative_to(SRC))
        for path in _python_files()
        for node in ast.walk(_parse(path))
        if isinstance(node, ast.ImportFrom) and node.level > 0
    ]
    assert not offenders, f"imports relatifs interdits : {offenders}"


@pytest.mark.parametrize("path", _python_files(), ids=lambda p: str(p.relative_to(SRC)))
def test_layer_dependencies(path: Path) -> None:
    package = _package_of(path)
    if package is None:
        return  # points d'entrée de premier niveau : libres d'assembler les couches
    allowed = ALLOWED_DEPENDENCIES[package] | {package}
    for module in _imported_modules(_parse(path)):
        parts = module.split(".")
        if parts[0] == ROOT_PACKAGE and len(parts) > 1:
            assert parts[1] in allowed, f"{package} ne peut pas importer {parts[1]} ({module})"


@pytest.mark.parametrize("path", _python_files(), ids=lambda p: str(p.relative_to(SRC)))
def test_pure_core_has_no_network_or_dataframes(path: Path) -> None:
    if _package_of(path) not in PURE_CORE:
        return
    for module in _imported_modules(_parse(path)):
        assert module.split(".")[0] not in FORBIDDEN_IN_CORE, (
            f"import interdit dans le noyau : {module}"
        )


def _call_chain_roots(node: ast.expr) -> set[str]:
    roots: set[str] = set()
    while isinstance(node, ast.Attribute):
        roots.add(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        roots.add(node.id)
    return roots


@pytest.mark.parametrize("path", _python_files(), ids=lambda p: str(p.relative_to(SRC)))
def test_only_the_clock_module_reads_system_time(path: Path) -> None:
    if path == CLOCK_MODULE:
        return
    for node in ast.walk(_parse(path)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            chain = _call_chain_roots(node.func)
            if node.func.attr in CLOCK_CALLS and chain & CLOCK_ROOTS:
                pytest.fail(f"lecture directe de l'heure système dans {path.name} : utiliser Clock")


def test_the_checker_detects_violations() -> None:
    """Auto-vérification : le détecteur d'horloge repère bien un appel interdit."""
    tree = ast.parse("import datetime\nx = datetime.datetime.now()\n")
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    (call,) = calls
    assert isinstance(call.func, ast.Attribute)
    assert call.func.attr in CLOCK_CALLS
    assert _call_chain_roots(call.func) & CLOCK_ROOTS
