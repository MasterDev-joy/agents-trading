"""Commande « signals » : indicateurs et décision d'un jour, via le lecteur protégé (J2).

Sert à comparer à la main les valeurs avec un graphique. Passe uniquement par CandleReader :
un jour du jeu final scellé est refusé, et seule une bougie finalisée est utilisée.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TextIO

from agent_trading.common.clock import Clock
from agent_trading.common.config import ConfigSnapshot
from agent_trading.common.errors import DatasetNotValidatedError
from agent_trading.common.types import ONE_DAY
from agent_trading.data.access import CandleReader
from agent_trading.data.store import MarketStore
from agent_trading.indicators.features import compute_features
from agent_trading.strategy.signals import Signal, SignalKind, evaluate_symbol, select_entry

HISTORY_DAYS = 420  # de quoi couvrir la moyenne de 200 jours et la performance de 90 jours


def _fmt(value: Decimal | None) -> str:
    return "indisponible" if value is None else str(value)


def run_signals(
    config: ConfigSnapshot, store: MarketStore, day: date, clock: Clock, out: TextIO
) -> None:
    """Affiche indicateurs et signal de chaque symbole tradé pour la bougie D = day."""
    versions = [v for v in store.dataset_versions() if v.validated]
    if not versions:
        raise DatasetNotValidatedError("aucune version validée : lancer « data validate »")
    reader = CandleReader(store, versions[-1].version)
    params, data = config.settings.strategy, config.settings.data
    start_day = datetime(day.year, day.month, day.day, tzinfo=UTC)
    end = start_day + ONE_DAY  # la bougie D vient de se clore à ce moment
    print(f"Décision à la clôture du {day} (exécution à l'ouverture suivante)", file=out)
    signals: list[Signal] = []
    for symbol in data.trading_symbols:
        candles = reader.candles(
            symbol, start=start_day - ONE_DAY * HISTORY_DAYS, end=end, as_of=end
        )
        if not candles or candles[-1].open_time != start_day:
            print(f"\n{symbol} : aucune bougie finalisée le {day}", file=out)
            continue
        features = compute_features(symbol, candles, params)
        signal = evaluate_symbol(features, params)
        signals.append(signal)
        print(f"\n{symbol}", file=out)
        print(f"  clôture D              : {features.close}", file=out)
        print(f"  moyenne {params.sma_period} j         : {_fmt(features.sma)}", file=out)
        print(f"  niveau d'entrée        : {_fmt(features.entry_level)}", file=out)
        print(f"  niveau de sortie       : {_fmt(features.exit_level)}", file=out)
        print(f"  ATR {params.atr_period} (simple)       : {_fmt(features.atr)}", file=out)
        print(
            f"  performance {params.performance_lookback} j     : {_fmt(features.performance)}",
            file=out,
        )
        print(f"  -> {signal.kind.value.upper()} : {signal.reason}", file=out)
        if signal.kind is SignalKind.ENTRY:
            print(f"     limite anti-poursuite : {signal.chase_limit}", file=out)
            print(f"     distance du stop      : {signal.stop_distance}", file=out)
    chosen = select_entry(signals, data.trading_symbols)
    print(file=out)
    if chosen is None:
        print("Entrée retenue : aucune", file=out)
    else:
        print(f"Entrée retenue : {chosen.symbol} ({chosen.reason})", file=out)
