"""Lecture des bougies et règles de rejet (spécification 16.4) : un test par règle."""

from datetime import UTC, date, datetime

import pytest

from agent_trading.data.findings import Severity
from agent_trading.data.parsing import FileRejectedError, parse_api_rows, parse_csv
from data_helpers import make_rows, rows_to_csv

START = date(2026, 1, 1)


def _parse(rows: list[list[str]], *, header: bool = False):  # noqa: ANN202
    return parse_csv("BTCUSDT", rows_to_csv(rows, header=header), source="archive", batch_id="b")


def test_valid_file_without_header() -> None:
    parsed = _parse(make_rows(START, 5))
    assert len(parsed.candles) == 5
    assert not parsed.rejected
    assert parsed.header_present is False
    assert parsed.candles[0].open_time == datetime(2026, 1, 1, tzinfo=UTC)


def test_header_is_detected_and_skipped() -> None:
    parsed = _parse(make_rows(START, 5), header=True)
    assert len(parsed.candles) == 5
    assert parsed.header_present is True


def test_microsecond_timestamps_are_normalized_and_logged() -> None:
    parsed = _parse(make_rows(START, 3, microseconds=True))
    assert len(parsed.candles) == 3
    assert parsed.candles[0].open_time == datetime(2026, 1, 1, tzinfo=UTC)
    assert parsed.unit_normalized_rows == 3
    assert any(f.code == "unite_temps_normalisee" for f in parsed.findings)


@pytest.mark.parametrize("fields", [11, 13])
def test_wrong_field_count_rejects_the_whole_file(fields: int) -> None:
    rows = make_rows(START, 3)
    rows[1] = rows[1][:11] if fields == 11 else [*rows[1], "extra"]
    with pytest.raises(FileRejectedError, match="structure invalide"):
        _parse(rows)


def test_empty_and_header_only_files_are_rejected() -> None:
    with pytest.raises(FileRejectedError, match="vide"):
        parse_csv("BTCUSDT", "", source="archive", batch_id="b")
    with pytest.raises(FileRejectedError, match="vide"):
        _parse([], header=True)


def _break(index: int, field: int, value: str) -> list[list[str]]:
    rows = make_rows(START, 4)
    rows[index][field] = value
    return rows


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        (1, "abc", "types"),  # prix non numérique
        (2, "-5.0", "types"),  # prix négatif
        (3, "0", "types"),  # prix nul
        (5, "-1", "types"),  # volume négatif
        (7, "-1", "types"),  # volume en USDT négatif
        (8, "x12", "types"),  # nombre de trades invalide
        (0, "abc", "types"),  # horodatage non numérique
        (0, "12345678901234", "unite_temps"),  # 14 chiffres
    ],
)
def test_row_level_type_and_time_unit_rules(field: int, value: str, code: str) -> None:
    parsed = _parse(_break(1, field, value))
    assert len(parsed.candles) == 3  # la ligne fautive est isolée, les autres sont gardées
    assert len(parsed.rejected) == 1
    assert parsed.rejected[0].reason.startswith(f"{code}:")
    assert any(f.severity is Severity.ROW_REJECTED and f.code == code for f in parsed.findings)


def test_ohlc_coherence_rule() -> None:
    rows = make_rows(START, 4)
    rows[2][2] = "0.50000000"  # haut inférieur à l'ouverture et à la clôture
    parsed = _parse(rows)
    assert len(parsed.rejected) == 1
    assert parsed.rejected[0].reason.startswith("ohlc:")


def test_low_above_open_is_incoherent() -> None:
    rows = make_rows(START, 4)
    rows[0][3] = "1000000.00000000"
    parsed = _parse(rows)
    assert parsed.rejected[0].reason.startswith("ohlc:")


def test_open_not_aligned_on_midnight_is_rejected() -> None:
    rows = make_rows(START, 4)
    shifted = int(rows[1][0]) + 3_600_000  # 01:00 UTC
    rows[1][0] = str(shifted)
    rows[1][6] = str(shifted + 86_400_000 - 1)
    parsed = _parse(rows)
    assert parsed.rejected[0].reason.startswith("alignement:")


def test_close_time_not_matching_open_plus_one_day_is_rejected() -> None:
    parsed = _parse(_break(1, 6, str(int(make_rows(START, 4)[1][6]) + 1)))
    assert parsed.rejected[0].reason.startswith("alignement:")


def test_rejected_rows_are_kept_verbatim_never_corrected() -> None:
    rows = _break(2, 1, "abc")
    parsed = _parse(rows)
    assert parsed.rejected[0].raw == ",".join(rows[2])
    assert parsed.rejected[0].line_number == 3
    assert all(candle.open_time.date() != date(2026, 1, 3) for candle in parsed.candles)


def test_api_rows_use_the_same_rules() -> None:
    raw = make_rows(START, 3)
    api = [[int(r[0]), *r[1:6], int(r[6]), r[7], int(r[8]), r[9], r[10], r[11]] for r in raw]
    parsed = parse_api_rows("BTCUSDT", api, source="api", batch_id="b")
    assert len(parsed.candles) == 3
    assert parsed.candles[0].source == "api"
    api[1][1] = "abc"
    assert len(parse_api_rows("BTCUSDT", api, source="api", batch_id="b").rejected) == 1


def test_api_response_with_wrong_shape_is_rejected() -> None:
    with pytest.raises(FileRejectedError, match="réponse invalide"):
        parse_api_rows("BTCUSDT", [[1, 2, 3]], source="api", batch_id="b")
    with pytest.raises(FileRejectedError, match="vide"):
        parse_api_rows("BTCUSDT", [], source="api", batch_id="b")
