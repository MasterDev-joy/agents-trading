"""Version, rapport, scellement du jeu final et anti-regard-vers-l'avenir (16.1, 16.6, 16.9)."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from agent_trading.common.clock import to_epoch_ms
from agent_trading.common.errors import DatasetNotValidatedError, SealedDataError
from agent_trading.data.access import CandleReader, open_holdout
from agent_trading.data.dataset import (
    render_report,
    report_to_dict,
    subtract_months,
    validate_dataset,
)
from data_helpers import Scenario, build_scenario

HOLDOUT_START = datetime(2024, 12, 12, tzinfo=UTC)  # 2026-12-11 + 1 jour - 24 mois


def _validated(tmp_path: Path) -> tuple[Scenario, str]:
    scenario = build_scenario(tmp_path)
    report = validate_dataset(scenario.store, scenario.params, scenario.clock)
    assert report.validated
    return scenario, report.version


# --- version, rapport, scellement -------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2026, 12, 12), 24, date(2024, 12, 12)),
        (date(2026, 3, 31), 1, date(2026, 2, 28)),
        (date(2024, 3, 31), 1, date(2024, 2, 29)),  # année bissextile
        (date(2026, 1, 15), 2, date(2025, 11, 15)),
        (date(2026, 2, 28), 12, date(2025, 2, 28)),
    ],
)
def test_subtract_months(day: date, months: int, expected: date) -> None:
    assert subtract_months(day, months) == expected


def test_validation_records_a_version_and_freezes_the_seal(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    stored = scenario.store.get_dataset_version(version)
    assert stored is not None and stored.validated
    assert scenario.store.fingerprint(stored.coverage) == version
    seal = scenario.store.get_seal()
    assert seal is not None
    assert seal.holdout_start == HOLDOUT_START
    assert seal.dataset_version == version


def test_seal_boundary_does_not_move_when_new_days_arrive(tmp_path: Path) -> None:
    scenario, first = _validated(tmp_path)
    scenario.fake.server_time_ms = to_epoch_ms(datetime(2026, 12, 13, 0, 10, tzinfo=UTC))
    scenario.clock.set(datetime(2026, 12, 13, 0, 10, tzinfo=UTC))
    scenario.import_all()
    report = validate_dataset(scenario.store, scenario.params, scenario.clock)
    assert report.version != first
    assert report.holdout_start == date(2024, 12, 12)  # frontière figée à la date du scellement


def test_invalid_dataset_has_no_seal_and_is_marked_not_validated(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, ("BTCUSDT", "SOLUSDT"))
    report = validate_dataset(scenario.store, scenario.params, scenario.clock)
    assert not report.validated
    assert scenario.store.get_seal() is None
    stored = scenario.store.get_dataset_version(report.version)
    assert stored is not None and not stored.validated


def test_report_is_serializable_and_readable(tmp_path: Path) -> None:
    scenario, _ = _validated(tmp_path)
    report = validate_dataset(scenario.store, scenario.params, scenario.clock)
    data = report_to_dict(report)
    assert json.loads(json.dumps(data)) == data
    text = render_report(data)
    assert "Validée             : oui" in text
    assert "Jeu final scellé dès : 2024-12-12" in text
    for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        assert symbol in text
    assert "jours attendus / reçus" in text
    assert "première décision possible : 2024-07-18" in text  # 2024-01-01 + 199 jours


# --- lecteur protégé --------------------------------------------------------------------------


def test_reader_needs_a_known_validated_untouched_version(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    with pytest.raises(DatasetNotValidatedError, match="inconnue"):
        CandleReader(scenario.store, "0" * 64)
    scenario.store._conn.execute(  # noqa: SLF001
        "UPDATE candles SET close = '123.45000000' WHERE symbol = 'BTCUSDT' AND open_time_ms = ?",
        (to_epoch_ms(datetime(2024, 6, 1, tzinfo=UTC)),),
    )
    with pytest.raises(DatasetNotValidatedError, match="modifié"):
        CandleReader(scenario.store, version)


def test_reader_refuses_a_version_that_is_not_validated(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, ("BTCUSDT", "SOLUSDT"))
    report = validate_dataset(scenario.store, scenario.params, scenario.clock)
    with pytest.raises(DatasetNotValidatedError, match="non validée"):
        CandleReader(scenario.store, report.version)


def test_reader_serves_only_candles_closed_before_the_decision_time(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    reader = CandleReader(scenario.store, version)
    start = datetime(2024, 3, 1, tzinfo=UTC)
    end = datetime(2024, 3, 20, tzinfo=UTC)
    decision = datetime(2024, 3, 10, tzinfo=UTC)  # 00:00 : la bougie du 9 vient de se clore
    days = [
        c.open_time.day for c in reader.candles("BTCUSDT", start=start, end=end, as_of=decision)
    ]
    assert days == list(range(1, 10))  # jamais le 10, même si la plage le contient


def test_a_candle_is_not_visible_the_millisecond_before_it_closes(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    reader = CandleReader(scenario.store, version)
    start = datetime(2024, 3, 9, tzinfo=UTC)
    end = datetime(2024, 3, 10, tzinfo=UTC)
    just_before = datetime(2024, 3, 9, 23, 59, 59, 999000, tzinfo=UTC)  # = close_time exactement
    assert reader.candles("BTCUSDT", start=start, end=end, as_of=just_before) == []
    after = just_before + timedelta(milliseconds=1)
    assert len(reader.candles("BTCUSDT", start=start, end=end, as_of=after)) == 1


def test_naive_datetimes_are_refused_by_the_reader(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    reader = CandleReader(scenario.store, version)
    naive = datetime(2024, 3, 1)  # noqa: DTZ001
    with pytest.raises(ValueError, match="fuseau"):
        reader.candles("BTCUSDT", start=naive, end=naive, as_of=naive)


def test_unknown_symbol_is_refused(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    reader = CandleReader(scenario.store, version)
    start = datetime(2024, 3, 1, tzinfo=UTC)
    with pytest.raises(DatasetNotValidatedError, match="absent de la version"):
        reader.candles("DOGEUSDT", start=start, end=start, as_of=start)


# --- scellement --------------------------------------------------------------------------------


def test_default_reads_cannot_touch_the_sealed_final_set(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    reader = CandleReader(scenario.store, version)
    far = datetime(2026, 12, 12, tzinfo=UTC)
    with pytest.raises(SealedDataError, match="jeu final scellé"):
        reader.candles("BTCUSDT", start=datetime(2025, 6, 1, tzinfo=UTC), end=far, as_of=far)
    with pytest.raises(SealedDataError):  # plage à cheval sur la frontière
        reader.candles(
            "BTCUSDT",
            start=datetime(2024, 12, 1, tzinfo=UTC),
            end=HOLDOUT_START + timedelta(days=1),
            as_of=far,
        )
    assert scenario.store.holdout_access_count() == 0


def test_a_range_ending_exactly_at_the_boundary_is_allowed(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    reader = CandleReader(scenario.store, version)
    far = datetime(2026, 12, 12, tzinfo=UTC)
    candles = reader.candles(
        "BTCUSDT", start=datetime(2024, 12, 1, tzinfo=UTC), end=HOLDOUT_START, as_of=far
    )
    assert candles[-1].open_time.date() == date(2024, 12, 11)


def test_last_final_candle_never_leaks_the_holdout(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    reader = CandleReader(scenario.store, version)
    last = reader.last_final_candle("BTCUSDT", as_of=datetime(2026, 12, 12, tzinfo=UTC))
    assert last is not None and last.open_time.date() == date(2024, 12, 11)


def test_explicit_logged_counted_access_opens_the_final_set(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    reader = CandleReader(scenario.store, version)
    access = open_holdout(
        scenario.store, scenario.clock, dataset_version=version, reason="évaluation finale P2"
    )
    assert access.access_number == 1
    far = datetime(2026, 12, 12, tzinfo=UTC)
    candles = reader.holdout_candles(access, "BTCUSDT", start=HOLDOUT_START, end=far, as_of=far)
    assert candles[0].open_time == HOLDOUT_START
    assert candles[-1].open_time.date() == date(2026, 12, 11)
    second = open_holdout(
        scenario.store, scenario.clock, dataset_version=version, reason="relecture"
    )
    assert second.access_number == 2
    log = scenario.store.holdout_access_log()
    assert [row["access_number"] for row in log] == [1, 2]
    assert log[0]["reason"] == "évaluation finale P2"
    assert log[0]["accessed_at"].startswith("2026-12-12T10:00:00")
    report = validate_dataset(scenario.store, scenario.params, scenario.clock)
    assert report.holdout_access_count == 2  # visible dans le rapport


def test_holdout_access_needs_a_written_reason_and_a_seal(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    with pytest.raises(SealedDataError, match="motif"):
        open_holdout(scenario.store, scenario.clock, dataset_version=version, reason="   ")
    unsealed = build_scenario(tmp_path / "autre", ("BTCUSDT",))
    with pytest.raises(SealedDataError, match="aucun scellement"):
        open_holdout(unsealed.store, unsealed.clock, dataset_version="x", reason="essai")


def test_access_proof_is_bound_to_its_dataset_version(tmp_path: Path) -> None:
    scenario, version = _validated(tmp_path)
    reader = CandleReader(scenario.store, version)
    foreign = open_holdout(scenario.store, scenario.clock, dataset_version="autre", reason="x")
    far = datetime(2026, 12, 12, tzinfo=UTC)
    with pytest.raises(SealedDataError, match="ne correspond pas"):
        reader.holdout_candles(foreign, "BTCUSDT", start=HOLDOUT_START, end=far, as_of=far)
