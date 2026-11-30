import numpy as np
import pandas as pd
import pytest

from strategy.variantes import VARIANTES, Variante, appliquer, premier_index_valide

BASE = VARIANTES[0]
V1 = next(v for v in VARIANTES if v.nom == 'V1_SORTIE_SMA50')
V2 = next(v for v in VARIANTES if v.nom == 'V2_ENTREE_MACD')

NAN = float('nan')


def faux_df(close, sma50, sma200, hist):
    return pd.DataFrame({'close': close, 'SMA_50': sma50, 'SMA_200': sma200, 'MACD_Hist': hist})


def faux_base(signaux, tendance='HAUSSIERE'):
    """Même format que generer_signaux : élément 0 = None."""
    return [None] + [{'signal': s, 'tendance': tendance} for s in signaux[1:]]


def sigs(liste):
    return [s['signal'] if s else None for s in liste]


# ------------------------------------------------------------
# Règles de conception
# ------------------------------------------------------------
def test_chaque_variante_ne_change_qu_une_chose():
    for v in VARIANTES:
        if v.nom == 'BASE':
            continue
        differences = sum([v.timeframe != BASE.timeframe,
                           v.entree != BASE.entree,
                           v.sortie != BASE.sortie])
        assert differences == 1, f"{v.nom} change {differences} choses"


def test_les_trois_variantes_declarees():
    assert [v.nom for v in VARIANTES] == ['BASE', 'V1_SORTIE_SMA50', 'V2_ENTREE_MACD', 'V3_4H']


def test_variante_invalide_refusee():
    df = faux_df([1, 1], [1, 1], [1, 1], [0, 0])
    with pytest.raises(ValueError):
        appliquer(df, faux_base([None, 'NEUTRE']), Variante('X', '1h', 'inconnue', 'signal', ''))


# ------------------------------------------------------------
# BASE doit reproduire exactement les signaux d'origine
# ------------------------------------------------------------
def test_base_reproduit_les_signaux_d_origine():
    rng = np.random.default_rng(0)
    n = 300
    liste = [None] + list(rng.choice(['ACHAT', 'VENTE', 'NEUTRE'], size=n - 1))
    df = faux_df(rng.uniform(90, 110, n), rng.uniform(90, 110, n),
                 rng.uniform(90, 110, n), rng.normal(size=n))
    base = faux_base(liste)
    assert sigs(appliquer(df, base, BASE)) == sigs(base)


# ------------------------------------------------------------
# V1 : sortie sur clôture sous la SMA50
# ------------------------------------------------------------
def test_v1_sortie_quand_la_cloture_passe_sous_la_sma50():
    close = [100, 100, 100, 94, 100]
    sma50 = [95, 95, 95, 95, 95]
    df = faux_df(close, sma50, [90] * 5, [0] * 5)
    base = faux_base([None, 'NEUTRE', 'NEUTRE', 'NEUTRE', 'NEUTRE'])
    assert sigs(appliquer(df, base, V1)) == [None, 'NEUTRE', 'NEUTRE', 'VENTE', 'NEUTRE']


def test_v1_ignore_les_signaux_de_vente_de_la_base():
    df = faux_df([100] * 3, [95] * 3, [90] * 3, [0] * 3)   # toujours au-dessus de la SMA50
    base = faux_base([None, 'VENTE', 'VENTE'])
    assert sigs(appliquer(df, base, V1)) == [None, 'NEUTRE', 'NEUTRE']


def test_v1_garde_les_entrees_de_la_base():
    df = faux_df([100] * 3, [95] * 3, [90] * 3, [0] * 3)
    base = faux_base([None, 'ACHAT', 'NEUTRE'])
    assert sigs(appliquer(df, base, V1)) == [None, 'ACHAT', 'NEUTRE']


def test_v1_pas_de_sortie_pendant_l_echauffement():
    df = faux_df([100, 100], [NAN, NAN], [NAN, NAN], [NAN, NAN])
    base = faux_base([None, 'NEUTRE'], tendance='INCONNUE')
    assert sigs(appliquer(df, base, V1)) == [None, 'NEUTRE']


# ------------------------------------------------------------
# V2 : entrée = croisement MACD haussier au-dessus de la SMA50
# ------------------------------------------------------------
def test_v2_entre_sur_croisement_macd_au_dessus_de_la_sma50():
    df = faux_df([100] * 3, [95] * 3, [90] * 3, [-1.0, -0.5, 0.5])
    base = faux_base([None, 'NEUTRE', 'NEUTRE'])           # la base ne dit rien
    assert sigs(appliquer(df, base, V2)) == [None, 'NEUTRE', 'ACHAT']


def test_v2_ignore_une_entree_bollinger_sans_croisement_macd():
    df = faux_df([100] * 3, [95] * 3, [90] * 3, [0.5, 0.6, 0.7])   # histogramme déjà positif
    base = faux_base([None, 'ACHAT', 'ACHAT'])                      # la base achète (ex. Bollinger)
    assert sigs(appliquer(df, base, V2)) == [None, 'NEUTRE', 'NEUTRE']


def test_v2_refuse_le_croisement_sous_la_sma50():
    df = faux_df([90] * 3, [95] * 3, [90] * 3, [-1.0, -0.5, 0.5])
    base = faux_base([None, 'NEUTRE', 'NEUTRE'])
    assert sigs(appliquer(df, base, V2))[2] == 'NEUTRE'


def test_v2_refuse_pendant_l_echauffement():
    df = faux_df([100] * 3, [95] * 3, [NAN] * 3, [-1.0, -0.5, 0.5])   # SMA_200 absente
    base = faux_base([None, 'NEUTRE', 'NEUTRE'], tendance='INCONNUE')
    assert sigs(appliquer(df, base, V2))[2] == 'NEUTRE'


def test_v2_la_sortie_gagne_sur_l_entree():
    df = faux_df([100] * 3, [95] * 3, [90] * 3, [-1.0, -0.5, 0.5])
    base = faux_base([None, 'NEUTRE', 'VENTE'])            # la base veut sortir sur la bougie du croisement
    assert sigs(appliquer(df, base, V2))[2] == 'VENTE'


def test_v2_garde_les_sorties_de_la_base():
    df = faux_df([100] * 3, [95] * 3, [90] * 3, [0.5, 0.5, 0.5])
    base = faux_base([None, 'VENTE', 'NEUTRE'])
    assert sigs(appliquer(df, base, V2)) == [None, 'VENTE', 'NEUTRE']


# ------------------------------------------------------------
# Échauffement
# ------------------------------------------------------------
def test_premier_index_valide():
    base = [None] + [{'signal': 'NEUTRE', 'tendance': 'INCONNUE'}] * 4 \
        + [{'signal': 'NEUTRE', 'tendance': 'HAUSSIERE'}] * 3
    assert premier_index_valide(base) == 5