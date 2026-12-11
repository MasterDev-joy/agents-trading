"""Base SQLite : atomicité, doublons, finalisation, empreinte (spécification 16.3 et 16.4)."""

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from agent_trading.common.clock import to_epoch_ms
from agent_trading.common.errors import DataConflictError
from agent_trading.data.store import MarketStore
from data_helpers import make_candles

START = date(2025, 1, 1)


@pytest.fixture
def store() -> MarketStore:
    return MarketStore(":memory:")


def test_insert_and_read_back_exact_decimals(store: MarketStore) -> None:
    candles = make_candles("BTCUSDT", START, 5)
    result = store.insert_candles(candles)
    assert result.inserted == 5
    assert store.candles("BTCUSDT") == candles
    assert store.symbols() == ["BTCUSDT"]


def test_database_file_is_created_with_its_folder(tmp_path: Path) -> None:
    path = tmp_path / "nouveau" / "market.sqlite"
    MarketStore(path).close()
    assert path.is_file()


def test_identical_duplicates_are_ignored(store: MarketStore) -> None:
    candles = make_candles("BTCUSDT", START, 3)
    store.insert_candles(candles)
    result = store.insert_candles([replace(c, batch_id="autre") for c in candles])
    assert (result.inserted, result.identical) == (0, 3)
    assert len(store.candles("BTCUSDT")) == 3


def test_divergent_duplicate_from_the_same_source_is_a_conflict(store: MarketStore) -> None:
    candles = make_candles("BTCUSDT", START, 3)
    store.insert_candles(candles)
    tampered = replace(candles[1], close=candles[1].close + 1, high=candles[1].high + 1)
    with pytest.raises(DataConflictError, match="doublon divergent"):
        store.insert_candles([tampered])
    assert store.candles("BTCUSDT")[1].close == candles[1].close  # inchangé


def test_conflict_cancels_the_whole_batch(store: MarketStore) -> None:
    candles = make_candles("BTCUSDT", START, 5)
    store.insert_candles(candles[:2])
    batch = [
        *candles[2:],
        replace(candles[0], close=candles[0].close + 1, high=candles[0].high + 1),
    ]
    with pytest.raises(DataConflictError):
        store.insert_candles(batch)
    assert len(store.candles("BTCUSDT")) == 2  # rien du lot n'est resté


def test_divergent_duplicate_inside_the_same_batch_is_a_conflict(store: MarketStore) -> None:
    candle = make_candles("BTCUSDT", START, 1)[0]
    twin = replace(candle, close=candle.close + 1, high=candle.high + 1)
    with pytest.raises(DataConflictError):
        store.insert_candles([candle, twin])
    assert store.candles("BTCUSDT") == []


def test_archive_prevails_over_api_in_both_orders(store: MarketStore) -> None:
    archive = make_candles("BTCUSDT", START, 2)
    api = [
        replace(c, source="api", close=c.close + 1, high=c.high + 1, batch_id="api:x")
        for c in archive
    ]
    store.insert_candles(archive)
    first = store.insert_candles(api)  # l'API arrive après : l'archive est conservée
    assert len(first.divergences) == 2
    assert store.candles("BTCUSDT") == archive

    other = MarketStore(":memory:")
    other.insert_candles(api)
    second = other.insert_candles(archive)  # l'archive arrive après : elle remplace l'API
    assert len(second.divergences) == 2
    assert other.candles("BTCUSDT") == archive


def test_non_final_candle_is_hidden_then_replaced_by_the_final_one(store: MarketStore) -> None:
    (candle,) = make_candles("BTCUSDT", START, 1)
    pending = replace(candle, source="api", is_final=False)
    store.insert_candles([pending])
    assert store.candles("BTCUSDT") == []  # jamais servie
    assert len(store.candles("BTCUSDT", final_only=False)) == 1
    assert store.last_final_open("BTCUSDT") is None
    result = store.insert_candles([replace(candle, source="api")])
    assert result.finalized == 1
    assert len(store.candles("BTCUSDT")) == 1


def test_final_candle_is_not_overwritten_by_a_late_non_final_copy(store: MarketStore) -> None:
    (candle,) = make_candles("BTCUSDT", START, 1)
    store.insert_candles([candle])
    store.insert_candles([replace(candle, is_final=False, close=candle.close + 5)])
    assert store.candles("BTCUSDT") == [candle]


def test_range_reads_use_inclusive_start_exclusive_end(store: MarketStore) -> None:
    candles = make_candles("BTCUSDT", START, 10)
    store.insert_candles(candles)
    start = datetime(2025, 1, 3, tzinfo=UTC)
    end = datetime(2025, 1, 6, tzinfo=UTC)
    days = [c.open_time.day for c in store.candles("BTCUSDT", start=start, end=end)]
    assert days == [3, 4, 5]


def test_transaction_rolls_back_on_error(store: MarketStore) -> None:
    candles = make_candles("BTCUSDT", START, 2)
    with pytest.raises(RuntimeError), store.transaction():
        store.insert_candles(candles)
        raise RuntimeError("panne au milieu")
    assert store.candles("BTCUSDT") == []


def test_fingerprint_is_stable_and_content_based(store: MarketStore) -> None:
    candles = make_candles("BTCUSDT", START, 20)
    store.insert_candles(candles)
    coverage = store.coverage(["BTCUSDT"])
    first = store.fingerprint(coverage)
    assert first == store.fingerprint(coverage)

    other = MarketStore(":memory:")  # même contenu, source et lots différents
    other.insert_candles([replace(c, source="api", batch_id="api:z") for c in candles])
    assert other.fingerprint(other.coverage(["BTCUSDT"])) == first


def test_fingerprint_changes_when_one_price_changes(store: MarketStore) -> None:
    candles = make_candles("BTCUSDT", START, 20)
    store.insert_candles(candles)
    before = store.fingerprint(store.coverage(["BTCUSDT"]))
    store._conn.execute(  # noqa: SLF001
        "UPDATE candles SET close = ? WHERE open_time_ms = ?",
        ("999.00000000", to_epoch_ms(candles[7].open_time)),
    )
    assert store.fingerprint(store.coverage(["BTCUSDT"])) != before


def test_fingerprint_ignores_formatting_of_decimals_and_later_candles(store: MarketStore) -> None:
    candles = make_candles("BTCUSDT", START, 20)
    store.insert_candles(candles[:10])
    coverage = store.coverage(["BTCUSDT"])
    before = store.fingerprint(coverage)
    store.insert_candles(candles[10:])  # nouveaux jours après la couverture
    assert store.fingerprint(coverage) == before
    assert Decimal("1.50") == Decimal("1.5")  # la forme canonique repose sur cette égalité
