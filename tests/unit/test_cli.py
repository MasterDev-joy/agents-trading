"""Points d'entrée en ligne de commande (spécification 20.4 : minces, sans logique métier)."""

import io
from pathlib import Path

from agent_trading import __version__
from agent_trading.cli import main
from agent_trading.common.environment import CONFIRM_LIVE_VALUE, CONFIRM_LIVE_VAR, ENV_VAR

REPO_ROOT = Path(__file__).resolve().parents[2]
SHIPPED = REPO_ROOT / "config" / "strategy.toml"


def _run(argv: list[str], environ: dict[str, str] | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(argv, environ=environ or {}, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def test_version() -> None:
    code, out, _ = _run(["version"])
    assert code == 0
    assert out.strip() == __version__


def test_config_fingerprint_on_shipped_config() -> None:
    code, out, _ = _run(["config-fingerprint", str(SHIPPED)])
    assert code == 0
    assert "configuration valide" in out
    assert "empreinte : " in out


def test_config_fingerprint_reports_errors_with_code_2(tmp_path: Path) -> None:
    code, _, err = _run(["config-fingerprint", str(tmp_path / "absent.toml")])
    assert code == 2
    assert "erreur" in err


def test_show_env_requires_declaration() -> None:
    code, _, err = _run(["show-env"])
    assert code == 2
    assert "non déclaré" in err


def test_show_env_prints_label() -> None:
    code, out, _ = _run(["show-env"], {ENV_VAR: "BACKTEST"})
    assert code == 0
    assert "[BACKTEST]" in out


def test_show_env_live_needs_confirmation() -> None:
    code, _, err = _run(["show-env"], {ENV_VAR: "LIVE"})
    assert code == 2
    assert "LIVE" in err
    code, out, _ = _run(["show-env"], {ENV_VAR: "LIVE", CONFIRM_LIVE_VAR: CONFIRM_LIVE_VALUE})
    assert code == 0
    assert "[RÉEL]" in out
