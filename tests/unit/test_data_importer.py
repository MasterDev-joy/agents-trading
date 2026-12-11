"""Import bout en bout avec faux téléchargeur : rejets, trous, conflits, reproductibilité."""

from datetime import UTC, date, datetime
from pathlib import Path

from agent_trading.common.clock import ManualClock, to_epoch_ms
from agent_trading.data.dataset import validate_dataset
from agent_trading.data.importer import STATUS_CONFLICT, STATUS_REJECTED, Importer
from agent_trading.data.sources import ApiClient, archive_url, checksum_url
from agent_trading.data.store import MarketStore
from data_helpers import (
    FIRST_DAY,
    FakeBinance,
    Scenario,
    build_scenario,
    make_rows,
    make_zip,
    rows_to_csv,
)

SINCE = (FIRST_DAY.year, FIRST_DAY.month)


def _validate(scenario: Scenario):  # noqa: ANN202
    return validate_dataset(scenario.store, scenario.params, scenario.clock)


def test_full_import_is_complete_and_valid(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path)
    report = _validate(scenario)
    assert report.validated is True
    by_symbol = {q.symbol: q for q in report.symbols}
    for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        quality = by_symbol[symbol]
        assert quality.status == "ok"
        assert quality.received_days == quality.expected_days
        assert quality.last_date == date(2026, 12, 11)  # le 12 est non finalisé
        assert quality.gap_runs == ()
    assert scenario.results["BTCUSDT"].files_imported == 36  # 35 archives + 1 réponse API
    assert scenario.results["BTCUSDT"].months_missing == []


def test_the_current_day_is_stored_but_never_served(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path)
    all_rows = scenario.store.candles("BTCUSDT", final_only=False)
    final_rows = scenario.store.candles("BTCUSDT")
    assert len(all_rows) == len(final_rows) + 1
    assert not all_rows[-1].is_final
    assert all_rows[-1].open_time.date() == date(2026, 12, 12)


def test_raw_files_are_kept_byte_identical(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path)
    url = archive_url("BTCUSDT", 2024, 3)
    stored = (scenario.raw_dir / "BTCUSDT" / "BTCUSDT-1d-2024-03.zip").read_bytes()
    assert stored == scenario.fake.files[url]
    assert (scenario.raw_dir / "BTCUSDT" / "BTCUSDT-1d-2024-03.zip.CHECKSUM").is_file()
    assert list((scenario.raw_dir / "BTCUSDT").glob("api-1d-*.json"))


def test_second_online_run_is_idempotent_and_uses_the_local_copies(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path)
    first = _validate(scenario).version
    scenario.fake.requested.clear()
    scenario.import_all()
    assert _validate(scenario).version == first
    assert not [u for u in scenario.fake.requested if u.endswith(".zip")]  # aucun re-téléchargement


def test_offline_rebuild_reproduces_the_same_fingerprint(tmp_path: Path) -> None:
    """Critère de fin 16.9 : une nouvelle importation complète donne la même empreinte."""
    scenario = build_scenario(tmp_path)
    original = _validate(scenario)

    rebuilt_store = MarketStore(tmp_path / "rebuilt.sqlite")
    offline = Importer(rebuilt_store, scenario.raw_dir, scenario.clock, scenario.params)
    for symbol in scenario.rows:
        offline.import_symbol(symbol, since=SINCE)
    rebuilt = validate_dataset(rebuilt_store, scenario.params, scenario.clock)
    assert rebuilt.validated
    assert rebuilt.version == original.version


def test_microsecond_archives_give_the_same_fingerprint(tmp_path: Path) -> None:
    ms, us = build_scenario(tmp_path / "ms", ("BTCUSDT",), run=False), None
    rows_us = make_rows(FIRST_DAY, (date(2026, 12, 12) - FIRST_DAY).days + 1, seed=1, base=100)
    rows_us = [[str(int(r[0]) * 1000), *r[1:6], str(int(r[6]) * 1000), *r[7:]] for r in rows_us]
    us = build_scenario(tmp_path / "us", ("BTCUSDT",), run=False)
    us.fake.add_archives("BTCUSDT", rows_us, until_month=(2026, 11))
    ms.import_all()
    us.import_all()
    assert ms.store.fingerprint(ms.store.coverage(["BTCUSDT"])) == us.store.fingerprint(
        us.store.coverage(["BTCUSDT"])
    )


def test_checksum_mismatch_rejects_the_file_and_blocks_the_dataset(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    scenario.fake.files[checksum_url("BTCUSDT", 2024, 5)] = (
        b"0" * 64 + b"  BTCUSDT-1d-2024-05.zip\n"
    )
    scenario.import_all()
    assert scenario.results["BTCUSDT"].files_rejected == 1
    statuses = [b["status"] for b in scenario.store.batches("BTCUSDT")]
    assert statuses.count(STATUS_REJECTED) == 1
    report = _validate(scenario)
    btc = next(q for q in report.symbols if q.symbol == "BTCUSDT")
    assert not report.validated
    assert btc.file_rejections == 1
    assert btc.gap_runs  # le mois rejeté laisse un trou : double garde


def test_unreadable_checksum_file_rejects_the_file(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    scenario.fake.files[checksum_url("BTCUSDT", 2024, 5)] = b"illisible"
    scenario.import_all()
    assert scenario.results["BTCUSDT"].files_rejected == 1


def test_corrupted_zip_is_rejected(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    scenario.fake.files[archive_url("BTCUSDT", 2024, 5)] = b"corrompu"
    scenario.fake.files.pop(checksum_url("BTCUSDT", 2024, 5))
    scenario.import_all()
    assert scenario.results["BTCUSDT"].files_rejected == 1
    messages = [f["message"] for f in scenario.store.findings("BTCUSDT")]
    assert any("archive corrompue" in m for m in messages)


def test_file_with_wrong_structure_is_rejected(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    rows = [row[:11] for row in make_rows(date(2024, 5, 1), 31)]
    scenario.fake.files[archive_url("BTCUSDT", 2024, 5)] = make_zip(
        "BTCUSDT-1d-2024-05.csv", rows_to_csv(rows)
    )
    scenario.fake.files.pop(checksum_url("BTCUSDT", 2024, 5))
    scenario.import_all()
    assert scenario.results["BTCUSDT"].files_rejected == 1


def test_missing_checksum_is_informational_not_blocking(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    scenario.fake.files.pop(checksum_url("BTCUSDT", 2024, 5))
    scenario.import_all()
    assert scenario.results["BTCUSDT"].files_rejected == 0
    codes = [f["code"] for f in scenario.store.findings("BTCUSDT")]
    assert "checksum_absent" in codes
    assert _validate(scenario).validated


def test_missing_month_is_reported_and_leaves_a_blocking_gap(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    scenario.fake.files.pop(archive_url("BTCUSDT", 2025, 2))
    scenario.fake.files.pop(checksum_url("BTCUSDT", 2025, 2))
    scenario.import_all()
    assert scenario.results["BTCUSDT"].months_missing == ["2025-02"]
    report = _validate(scenario)
    btc = next(q for q in report.symbols if q.symbol == "BTCUSDT")
    assert btc.status == "invalide"
    assert not report.validated


def test_row_level_rejections_leave_a_gap_never_a_correction(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    rows = make_rows(date(2024, 5, 1), 31, seed=1, base=100)
    rows[10][4] = "abc"  # clôture illisible
    scenario.fake.files[archive_url("BTCUSDT", 2024, 5)] = make_zip(
        "BTCUSDT-1d-2024-05.csv", rows_to_csv(rows)
    )
    scenario.fake.files.pop(checksum_url("BTCUSDT", 2024, 5))
    scenario.import_all()
    assert scenario.results["BTCUSDT"].rows_rejected == 1
    assert scenario.store.rejected_row_count("BTCUSDT") == 1
    report = _validate(scenario)
    btc = next(q for q in report.symbols if q.symbol == "BTCUSDT")
    assert btc.gap_runs[0].start == date(2024, 5, 11)
    assert not report.validated


def test_divergent_duplicate_suspends_the_symbol(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    jan = make_rows(date(2024, 1, 1), 31, seed=1, base=100)
    twin = list(jan[-1])
    twin[4] = "999.00000000"
    twin[2] = "999.00000000"  # haut cohérent avec la clôture modifiée
    feb = [twin, *make_rows(date(2024, 2, 1), 29, seed=1, base=100)]
    scenario.fake.files[archive_url("BTCUSDT", 2024, 2)] = make_zip(
        "BTCUSDT-1d-2024-02.csv", rows_to_csv(feb)
    )
    scenario.fake.files.pop(checksum_url("BTCUSDT", 2024, 2))
    scenario.import_all()
    result = scenario.results["BTCUSDT"]
    assert result.suspended
    assert STATUS_CONFLICT in [b["status"] for b in scenario.store.batches("BTCUSDT")]
    critical = [f for f in scenario.store.findings("BTCUSDT") if f["severity"] == "alerte_critique"]
    assert critical and critical[0]["code"] == "doublon_divergent"
    assert not _validate(scenario).validated
    assert max(c.open_time for c in scenario.store.candles("BTCUSDT")).month == 1  # rien après


def test_api_and_archive_divergence_is_an_alert_and_the_archive_wins(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    changed = list(scenario.fake.api_rows["BTCUSDT"][5])  # un jour recoupé avec l'archive
    changed[4] = str(float(changed[4]) + 1)
    changed[2] = str(float(changed[2]) + 1)
    scenario.fake.api_rows["BTCUSDT"][5] = changed
    scenario.import_all()
    assert scenario.results["BTCUSDT"].divergences == 1
    codes = [f["code"] for f in scenario.store.findings("BTCUSDT")]
    assert "recoupement_divergent" in codes
    day = datetime.fromtimestamp(int(changed[0]) / 1000, UTC)
    stored = scenario.store.candles("BTCUSDT", start=day, end=day.replace(hour=23))[0]
    assert stored.source == "archive"
    assert _validate(scenario).validated  # une alerte ne bloque pas


def test_a_non_final_day_becomes_final_later(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path)
    before = _validate(scenario)
    assert before.symbols[0].last_date == date(2026, 12, 11)
    scenario.fake.server_time_ms = to_epoch_ms(datetime(2026, 12, 13, 0, 10, tzinfo=UTC))
    scenario.clock.set(datetime(2026, 12, 13, 0, 10, tzinfo=UTC))
    scenario.import_all()
    after = _validate(scenario)
    assert after.symbols[0].last_date == date(2026, 12, 12)
    assert after.version != before.version


def test_finalization_waits_for_the_safety_margin(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    scenario.fake.server_time_ms = to_epoch_ms(datetime(2026, 12, 13, 0, 1, tzinfo=UTC))  # < 2 min
    scenario.clock.set(datetime(2026, 12, 13, 0, 1, tzinfo=UTC))
    scenario.import_all()
    last = scenario.store.last_final_open("BTCUSDT")
    assert last is not None and last.date() == date(2026, 12, 11)  # le 12 attend sa marge


def test_missing_trading_symbol_blocks_the_dataset(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, ("BTCUSDT", "SOLUSDT"))
    report = _validate(scenario)
    eth = next(q for q in report.symbols if q.symbol == "ETHUSDT")
    assert eth.status == "invalide"
    assert not report.validated


def test_failing_generalization_symbol_does_not_invalidate_the_dataset(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, run=False)
    for month in (3, 5, 7):  # trois mois absents : au-delà de la tolérance
        scenario.fake.files.pop(archive_url("SOLUSDT", 2024, month))
        scenario.fake.files.pop(checksum_url("SOLUSDT", 2024, month))
    scenario.import_all()
    report = _validate(scenario)
    sol = next(q for q in report.symbols if q.symbol == "SOLUSDT")
    assert sol.status == "inutilisable"
    assert report.validated


def test_api_pagination_over_one_thousand_rows(tmp_path: Path) -> None:
    clock = ManualClock(datetime(2026, 12, 12, 10, tzinfo=UTC))
    fake = FakeBinance(to_epoch_ms(clock.now()))
    rows = make_rows(date(2023, 1, 1), 1200, seed=3)
    fake.api_rows["BTCUSDT"] = rows
    store = MarketStore(tmp_path / "m.sqlite")
    importer = Importer(
        store,
        tmp_path / "raw",
        clock,
        build_scenario(tmp_path / "x", run=False).params,
        downloader=fake,
    )
    result = importer.import_symbol("BTCUSDT", since=(2023, 1), api=ApiClient(fake))
    assert result.api_rows == 1200
    assert len(store.candles("BTCUSDT")) == 1200
    assert len([u for u in fake.requested if "api/v3/klines" in u]) == 2


def test_offline_import_without_raw_files_does_nothing(tmp_path: Path) -> None:
    clock = ManualClock(datetime(2026, 12, 12, 10, tzinfo=UTC))
    store = MarketStore(":memory:")
    params = build_scenario(tmp_path, run=False).params
    result = Importer(store, tmp_path / "vide", clock, params).import_symbol("BTCUSDT", since=SINCE)
    assert (result.files_imported, result.api_rows) == (0, 0)
    assert store.symbols() == []


def test_unreadable_raw_api_file_is_rejected_on_rebuild(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path)
    bad = scenario.raw_dir / "BTCUSDT" / "api-1d-1-2.json"
    bad.write_text("pas du json", encoding="utf-8")
    fresh = MarketStore(":memory:")
    result = Importer(fresh, scenario.raw_dir, scenario.clock, scenario.params).import_symbol(
        "BTCUSDT", since=SINCE
    )
    assert result.files_rejected == 1
    assert result.files_imported > 0  # le reste des fichiers est importé normalement


def test_api_batches_are_distinct_per_symbol(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path)
    ids = {b["batch_id"] for b in scenario.store.batches() if b["source"] == "api"}
    assert len(ids) == 3  # un lot API par symbole, jamais écrasé par un autre symbole
    assert all(any(s in batch_id for s in scenario.rows) for batch_id in ids)


def _bad_row_scenario(tmp_path: Path) -> Scenario:
    scenario = build_scenario(tmp_path, ("BTCUSDT",), run=False)
    rows = make_rows(date(2024, 5, 1), 31, seed=1, base=100)
    rows[10][4] = "abc"
    scenario.fake.files[archive_url("BTCUSDT", 2024, 5)] = make_zip(
        "BTCUSDT-1d-2024-05.csv", rows_to_csv(rows)
    )
    scenario.fake.files.pop(checksum_url("BTCUSDT", 2024, 5))
    return scenario


def _archive_findings(scenario: Scenario) -> int:
    rows = scenario.store.findings("BTCUSDT")
    return len([f for f in rows if f["batch_id"] is None or f["batch_id"].startswith("archive:")])


def test_reimporting_does_not_duplicate_rejected_rows_or_findings(tmp_path: Path) -> None:
    scenario = _bad_row_scenario(tmp_path)
    scenario.import_all()
    first = (scenario.store.rejected_row_count("BTCUSDT"), _archive_findings(scenario))
    scenario.import_all()
    scenario.import_all()
    assert (scenario.store.rejected_row_count("BTCUSDT"), _archive_findings(scenario)) == first
    assert first[0] == 1


def test_a_fixed_file_clears_its_old_rejection(tmp_path: Path) -> None:
    scenario = build_scenario(tmp_path, ("BTCUSDT",), run=False)
    good = scenario.fake.files[archive_url("BTCUSDT", 2024, 5)]
    scenario.fake.files[archive_url("BTCUSDT", 2024, 5)] = b"corrompu"
    scenario.fake.files.pop(checksum_url("BTCUSDT", 2024, 5))
    scenario.import_all()
    assert scenario.results["BTCUSDT"].files_rejected == 1
    # l'utilisateur supprime le fichier fautif de data/raw : il est retéléchargé, valide cette fois
    (scenario.raw_dir / "BTCUSDT" / "BTCUSDT-1d-2024-05.zip").unlink()
    scenario.fake.files[archive_url("BTCUSDT", 2024, 5)] = good
    scenario.import_all()
    assert [b["status"] for b in scenario.store.batches("BTCUSDT")].count(STATUS_REJECTED) == 0
    assert not [f for f in scenario.store.findings("BTCUSDT") if f["severity"] == "fichier_rejete"]
    btc = next(q for q in _validate(scenario).symbols if q.symbol == "BTCUSDT")
    assert btc.file_rejections == 0 and btc.status == "ok"
