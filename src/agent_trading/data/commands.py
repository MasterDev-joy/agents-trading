"""Commandes du module de données, appelées par la ligne de commande (fines et testables)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TextIO

from agent_trading.common.clock import Clock
from agent_trading.common.config import ConfigSnapshot
from agent_trading.common.errors import DatasetNotValidatedError
from agent_trading.common.types import ONE_DAY
from agent_trading.data.access import CandleReader
from agent_trading.data.dataset import render_report, report_to_dict, validate_dataset
from agent_trading.data.importer import FIRST_ARCHIVE_MONTH, Importer
from agent_trading.data.sources import ApiClient, Downloader
from agent_trading.data.store import MarketStore

DEFAULT_DB = Path("data") / "market.sqlite"
DEFAULT_RAW = Path("data") / "raw"


def parse_since(text: str | None) -> tuple[int, int]:
    """Lit « AAAA-MM » ; sans valeur : premier mois des archives."""
    if text is None:
        return FIRST_ARCHIVE_MONTH
    year, _, month = text.partition("-")
    if not (year.isdigit() and month.isdigit() and 1 <= int(month) <= 12):
        raise ValueError(f"format attendu AAAA-MM : {text!r}")
    return int(year), int(month)


def run_import(  # noqa: PLR0913
    config: ConfigSnapshot,
    store: MarketStore,
    raw_dir: Path,
    clock: Clock,
    out: TextIO,
    *,
    downloader: Downloader | None,
    symbols: Sequence[str] | None = None,
    since: tuple[int, int] = FIRST_ARCHIVE_MONTH,
) -> None:
    """Importe les symboles (en ligne si un téléchargeur est fourni, sinon hors ligne)."""
    params = config.settings.data
    chosen = list(symbols) if symbols else [*params.trading_symbols, *params.generalization_symbols]
    importer = Importer(store, raw_dir, clock, params, downloader=downloader)
    api = None if downloader is None else ApiClient(downloader)
    mode = "en ligne" if downloader else "hors ligne (archives brutes uniquement)"
    print(f"Import {mode} : {', '.join(chosen)}", file=out)
    for symbol in chosen:
        result = importer.import_symbol(symbol, since=since, api=api)
        print(
            f"{symbol} : {result.files_imported} fichier(s), {result.rows_ok} lignes, "
            f"{result.rows_rejected} rejetée(s), {result.files_rejected} fichier(s) rejeté(s), "
            f"{len(result.months_missing)} mois absent(s), {result.api_rows} ligne(s) API"
            + (" — IMPORT SUSPENDU (doublon divergent)" if result.suspended else ""),
            file=out,
        )
        if downloader is not None and result.files_imported == 0:
            print(
                f"  ATTENTION : aucun fichier importé pour {symbol} — vérifier l'accès réseau, "
                "le nom du symbole et l'option --since",
                file=out,
            )


def run_validate(config: ConfigSnapshot, store: MarketStore, clock: Clock, out: TextIO) -> bool:
    """Valide le jeu de données, enregistre la version et affiche le rapport."""
    report = validate_dataset(store, config.settings.data, clock)
    print(render_report(report_to_dict(report)), file=out)
    return report.validated


def latest_version_report(store: MarketStore) -> dict | None:
    versions = store.dataset_versions()
    return versions[-1].report if versions else None


def run_report(store: MarketStore, out: TextIO) -> bool:
    report = latest_version_report(store)
    if report is None:
        print("Aucune version de jeu de données : lancer d'abord « data validate ».", file=out)
        return False
    print(render_report(report), file=out)
    return True


def run_show(store: MarketStore, symbol: str, day: date, clock: Clock, out: TextIO) -> None:
    """Affiche la bougie d'un jour, pour la comparer à la main avec le graphique Binance.

    Passe par le lecteur protégé : un jour du jeu final scellé est refusé.
    """
    versions = [v for v in store.dataset_versions() if v.validated]
    if not versions:
        raise DatasetNotValidatedError("aucune version validée : lancer « data validate »")
    reader = CandleReader(store, versions[-1].version)
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    candles = reader.candles(symbol, start=start, end=start + ONE_DAY, as_of=clock.now())
    if not candles:
        print(f"Aucune bougie finalisée pour {symbol} le {day}.", file=out)
        return
    for candle in candles:
        print(
            f"{candle.symbol} {candle.open_time.date()}  O={candle.open} H={candle.high} "
            f"L={candle.low} C={candle.close}  V={candle.volume}  trades={candle.trade_count}  "
            f"source={candle.source}",
            file=out,
        )


def run_findings(store: MarketStore, symbol: str | None, include_info: bool, out: TextIO) -> None:
    """Liste les constats enregistrés à l'import (les alertes de validation : voir le rapport)."""
    rows = store.findings(symbol)
    shown = [row for row in rows if include_info or row["severity"] != "info"]
    for row in shown:
        print(
            f"{row['symbol']:<9} {row['severity']:<16} {row['code']:<24} {row['message']}", file=out
        )
    hidden = len(rows) - len(shown)
    print(
        f"{len(shown)} constat(s) affiché(s)"
        + (f", {hidden} information(s) masquée(s) (option --all)" if hidden else ""),
        file=out,
    )
