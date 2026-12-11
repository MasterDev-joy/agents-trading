"""Commandes « data » de la ligne de commande, avec faux téléchargeur (J1)."""

import io
import re
from pathlib import Path

from agent_trading.cli import main
from data_helpers import SHIPPED_CONFIG, FakeBinance, build_scenario


def _run(tmp_path: Path, argv: list[str], fake: FakeBinance | None, scenario):  # noqa: ANN001, ANN202
    out, err = io.StringIO(), io.StringIO()
    args = [
        "data",
        "--config",
        str(SHIPPED_CONFIG),
        "--db",
        str(tmp_path / "cli.sqlite"),
        "--raw",
        str(tmp_path / "cli_raw"),
        *argv,
    ]
    code = main(args, stdout=out, stderr=err, downloader=fake, clock=scenario.clock)
    return code, out.getvalue(), err.getvalue()


def _version(report: str) -> str:
    match = re.search(r"Version \(empreinte\) : ([0-9a-f]{64})", report)
    assert match
    return match.group(1)


def test_full_flow_import_validate_report_show(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path / "s", ("BTCUSDT", "ETHUSDT"), run=False)
    code, out, _ = _run(
        tmp_path,
        ["import", "--symbols", "BTCUSDT", "ETHUSDT", "--since", "2024-01"],
        scenario.fake,
        scenario,
    )
    assert code == 0 and "BTCUSDT : 36 fichier(s)" in out

    code, out, _ = _run(tmp_path, ["validate"], None, scenario)
    assert code == 0 and "Validée             : oui" in out
    version = _version(out)

    code, out, _ = _run(tmp_path, ["report"], None, scenario)
    assert code == 0 and _version(out) == version

    code, out, _ = _run(tmp_path, ["show", "BTCUSDT", "2024-06-15"], None, scenario)
    assert code == 0 and "BTCUSDT 2024-06-15" in out and "source=archive" in out


def test_show_refuses_a_day_in_the_sealed_final_set(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path / "s", ("BTCUSDT", "ETHUSDT"), run=False)
    _run(
        tmp_path,
        ["import", "--symbols", "BTCUSDT", "ETHUSDT", "--since", "2024-01"],
        scenario.fake,
        scenario,
    )
    _run(tmp_path, ["validate"], None, scenario)
    code, _, err = _run(tmp_path, ["show", "BTCUSDT", "2025-06-01"], None, scenario)
    assert code == 2 and "jeu final scellé" in err


def test_offline_rebuild_from_raw_files_gives_the_same_version(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path / "s", ("BTCUSDT", "ETHUSDT"), run=False)
    online = ["import", "--symbols", "BTCUSDT", "ETHUSDT", "--since", "2024-01"]
    _run(tmp_path, online, scenario.fake, scenario)
    _, first, _ = _run(tmp_path, ["validate"], None, scenario)

    (tmp_path / "cli.sqlite").unlink()  # base perdue : on reconstruit depuis data/raw
    code, out, _ = _run(tmp_path, [*online, "--offline"], None, scenario)
    assert code == 0 and "hors ligne" in out
    _, second, _ = _run(tmp_path, ["validate"], None, scenario)
    assert _version(second) == _version(first)


def test_validate_and_report_fail_cleanly_on_an_empty_database(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path / "s", ("BTCUSDT",), run=False)
    code, out, _ = _run(tmp_path, ["validate"], None, scenario)
    assert code == 1 and "Validée             : NON" in out
    code, out, _ = _run(tmp_path / "vide", ["report"], None, scenario)
    assert code == 1 and "Aucune version" in out


def test_invalid_since_format_is_reported(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path / "s", ("BTCUSDT",), run=False)
    code, _, err = _run(tmp_path, ["import", "--since", "2024/01"], scenario.fake, scenario)
    assert code == 2 and "AAAA-MM" in err


def test_import_warns_when_nothing_was_imported(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path / "s", ("BTCUSDT",), run=False)
    code, out, _ = _run(
        tmp_path, ["import", "--symbols", "DOGEUSDT", "--since", "2024-01"], scenario.fake, scenario
    )
    assert code == 0
    assert "ATTENTION : aucun fichier importé pour DOGEUSDT" in out
