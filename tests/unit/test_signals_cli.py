"""Commandes « signals » et « data findings » sur un jeu synthétique validé (J2)."""

import io
from pathlib import Path

from agent_trading.cli import main
from agent_trading.data.dataset import validate_dataset
from data_helpers import SHIPPED_CONFIG, Scenario, build_scenario


def _prepared(tmp_path: Path) -> Scenario:
    scenario = build_scenario(tmp_path, ("BTCUSDT", "ETHUSDT"))
    assert validate_dataset(scenario.store, scenario.params, scenario.clock).validated
    return scenario


def _run(scenario: Scenario, tmp_path: Path, argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(
        [
            argv[0],
            "--config",
            str(SHIPPED_CONFIG),
            "--db",
            str(tmp_path / "market.sqlite"),
            *argv[1:],
        ],
        stdout=out,
        stderr=err,
        clock=scenario.clock,
    )
    return code, out.getvalue(), err.getvalue()


def test_signals_prints_indicators_and_the_decision(tmp_path: Path) -> None:
    scenario = _prepared(tmp_path)
    code, out, _ = _run(scenario, tmp_path, ["signals", "--day", "2024-10-01"])
    assert code == 0
    assert "Décision à la clôture du 2024-10-01" in out
    for expected in (
        "BTCUSDT",
        "ETHUSDT",
        "moyenne 200 j",
        "niveau d'entrée",
        "ATR 14",
        "Entrée retenue",
    ):
        assert expected in out


def test_signals_show_unavailable_indicators_early_in_the_history(tmp_path: Path) -> None:
    scenario = _prepared(tmp_path)
    code, out, _ = _run(
        scenario, tmp_path, ["signals", "--day", "2024-03-01"]
    )  # 60 jours seulement
    assert code == 0
    assert "indisponible" in out
    assert "fenêtre incomplète" in out


def test_signals_without_a_candle_for_that_day(tmp_path: Path) -> None:
    scenario = _prepared(tmp_path)
    code, out, _ = _run(scenario, tmp_path, ["signals", "--day", "2020-01-01"])
    assert code == 0 and "aucune bougie finalisée" in out


def test_signals_refuse_a_day_in_the_sealed_final_set(tmp_path: Path) -> None:
    scenario = _prepared(tmp_path)
    code, _, err = _run(scenario, tmp_path, ["signals", "--day", "2025-06-01"])
    assert code == 2 and "jeu final scellé" in err


def test_signals_need_a_validated_dataset(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, ("BTCUSDT",))
    code, _, err = _run(scenario, tmp_path, ["signals", "--day", "2024-10-01"])
    assert code == 2 and "aucune version validée" in err


def test_findings_command_lists_import_findings(tmp_path: Path) -> None:
    scenario = _prepared(tmp_path)
    code, out, _ = _run(scenario, tmp_path, ["data", "findings"])
    assert code == 0
    assert "constat(s) affiché(s)" in out
    code, out, _ = _run(scenario, tmp_path, ["data", "findings", "--all", "--symbol", "BTCUSDT"])
    assert code == 0 and "non_finalisee" in out
