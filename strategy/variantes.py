"""
Variantes de la stratégie, déclarées AVANT d'en regarder les résultats.

Principe : chaque variante ne change qu'UNE chose par rapport à BASE
(l'entrée, la sortie ou le timeframe). Le moteur strategy/simulation.py n'est pas
modifié : une variante ne fait que produire une autre liste de signaux, au même
format que analysis.technical.generer_signaux.

Précédence quand une même bougie porte une entrée ET une sortie : la SORTIE gagne
(on n'entre jamais sur une bougie où la règle de sortie dit de sortir).
"""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Variante:
    nom: str
    timeframe: str
    entree: str        # 'complete' (score RSI/MACD/Bollinger + filtre) | 'macd_sma50'
    sortie: str        # 'signal' (score de VENTE actuel) | 'sma50' (clôture sous la SMA50)
    description: str


VARIANTES = (
    Variante('BASE', '1h', 'complete', 'signal',
             "Stratégie actuelle (référence)"),
    Variante('V1_SORTIE_SMA50', '1h', 'complete', 'sma50',
             "Sortie quand la bougie clôture sous la SMA50, à la place des signaux de VENTE"),
    Variante('V2_ENTREE_MACD', '1h', 'macd_sma50', 'signal',
             "Entrée = croisement MACD haussier au-dessus de la SMA50 (sans RSI ni Bollinger)"),
    Variante('V3_4H', '4h', 'complete', 'signal',
             "Mêmes règles et mêmes paramètres, bougies de 4 heures"),
)

ENTREES = ('complete', 'macd_sma50')
SORTIES = ('signal', 'sma50')


def premier_index_valide(base: list) -> int:
    """Première bougie dont la SMA_200 existe (fin de l'échauffement)."""
    return next(i for i, s in enumerate(base) if s and s['tendance'] != 'INCONNUE')


def appliquer(df_ind, base: list, v: Variante) -> list:
    """
    df_ind : DataFrame avec indicateurs (calculer_indicateurs).
    base   : signaux de la stratégie actuelle (generer_signaux), calculés UNE fois.
    Retourne une liste de même longueur ; l'élément 0 vaut None, comme dans `base`.
    """
    if v.entree not in ENTREES or v.sortie not in SORTIES:
        raise ValueError(f"Variante invalide : {v}")

    n = len(df_ind)
    close = df_ind['close'].to_numpy(dtype=float)
    sma50 = df_ind['SMA_50'].to_numpy(dtype=float)
    sma200 = df_ind['SMA_200'].to_numpy(dtype=float)
    hist = df_ind['MACD_Hist'].to_numpy(dtype=float)

    signaux = [None] * n
    for i in range(1, n):
        b = base[i]

        if v.sortie == 'signal':
            sortie = b['signal'] == 'VENTE'
        else:  # 'sma50' ; NaN -> False pendant l'échauffement
            sortie = bool(close[i] < sma50[i])

        if v.entree == 'complete':
            entree = b['signal'] == 'ACHAT'
        else:  # 'macd_sma50' ; mêmes conditions d'échauffement que BASE (SMA_200 présente)
            entree = bool(close[i] > sma50[i]
                          and not math.isnan(sma200[i])
                          and hist[i] > 0 and hist[i - 1] <= 0)

        signal = 'VENTE' if sortie else ('ACHAT' if entree else 'NEUTRE')
        signaux[i] = {'signal': signal, 'tendance': b['tendance']}
    return signaux