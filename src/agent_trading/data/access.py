"""Accès aux bougies : anti-regard-vers-l'avenir et jeu final scellé (spécification 16.1 et 16.6).

Le lecteur refuse toute bougie dont la clôture n'est pas antérieure au moment de décision
(as_of), ne sert que des bougies finalisées d'une version VALIDÉE, et interdit toute lecture
qui touche le jeu final sans un accès explicite, journalisé et compté.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from agent_trading.common.clock import Clock, ensure_utc, from_epoch_ms
from agent_trading.common.errors import DatasetNotValidatedError, SealedDataError
from agent_trading.common.types import Candle
from agent_trading.data.store import DatasetVersion, MarketStore


@dataclass(frozen=True, slots=True)
class HoldoutAccess:
    """Preuve d'un accès explicite et journalisé au jeu final."""

    access_number: int
    reason: str
    dataset_version: str
    accessed_at: datetime


class CandleReader:
    """Lecteur de bougies pour les consommateurs (backtest, stratégie, rapports)."""

    def __init__(self, store: MarketStore, dataset_version: str) -> None:
        version = store.get_dataset_version(dataset_version)
        if version is None:
            raise DatasetNotValidatedError(
                f"version de jeu de données inconnue : {dataset_version}"
            )
        if not version.validated:
            raise DatasetNotValidatedError("version non validée : aucun backtest possible")
        if store.fingerprint(version.coverage) != version.version:
            raise DatasetNotValidatedError(
                "jeu de données modifié depuis sa validation : nouvelle version requise"
            )
        self._store = store
        self._version: DatasetVersion = version

    @property
    def dataset_version(self) -> str:
        return self._version.version

    def _read(self, symbol: str, start: datetime, end: datetime, as_of: datetime) -> list[Candle]:
        start, end, as_of = ensure_utc(start), ensure_utc(end), ensure_utc(as_of)
        if symbol not in self._version.coverage:
            raise DatasetNotValidatedError(f"symbole absent de la version : {symbol}")
        covered_end = from_epoch_ms(self._version.coverage[symbol] + 1)
        candles = self._store.candles(symbol, start=start, end=min(end, covered_end))
        return [candle for candle in candles if candle.close_time < as_of]

    def candles(
        self, symbol: str, *, start: datetime, end: datetime, as_of: datetime
    ) -> list[Candle]:
        """Bougies finalisées dont l'ouverture est dans [start, end) et la clôture < as_of.

        Refuse toute plage qui touche le jeu final scellé.
        """
        seal = self._store.get_seal()
        if seal is not None and ensure_utc(end) > seal.holdout_start:
            raise SealedDataError(
                f"la plage dépasse le début du jeu final scellé ({seal.holdout_start.date()}) : "
                "accès explicite requis (open_holdout)"
            )
        return self._read(symbol, start, end, as_of)

    def holdout_candles(
        self, access: HoldoutAccess, symbol: str, *, start: datetime, end: datetime, as_of: datetime
    ) -> list[Candle]:
        """Lecture du jeu final : exige la preuve d'un accès journalisé sur la même version."""
        if access.dataset_version != self._version.version:
            raise SealedDataError("l'accès au jeu final ne correspond pas à cette version")
        return self._read(symbol, start, end, as_of)

    def last_final_candle(self, symbol: str, *, as_of: datetime) -> Candle | None:
        """Dernière bougie finalisée connue à as_of (zone de développement uniquement)."""
        seal = self._store.get_seal()
        floor = from_epoch_ms(0)
        end = ensure_utc(as_of) if seal is None else min(ensure_utc(as_of), seal.holdout_start)
        found = self._read(symbol, floor, end, as_of)
        return found[-1] if found else None


def open_holdout(
    store: MarketStore, clock: Clock, *, dataset_version: str, reason: str
) -> HoldoutAccess:
    """Ouvre un accès explicite au jeu final : journalisé, compté, avec un motif écrit."""
    if not reason.strip():
        raise SealedDataError("un motif écrit est obligatoire pour accéder au jeu final")
    if store.get_seal() is None:
        raise SealedDataError("aucun scellement n'existe : rien à ouvrir")
    moment = clock.now()
    number = store.log_holdout_access(reason.strip(), dataset_version, moment)
    return HoldoutAccess(number, reason.strip(), dataset_version, moment)
