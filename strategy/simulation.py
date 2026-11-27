import numpy as np


def simulate(df, signaux, sl_pct, tp_pct, frais=0.001, capital_initial=10000.0,
            allow_short=False, part=0.95):
    """
    Simulation alignée sur le live :
      - entrée à la clôture de la bougie qui porte le signal
      - SL/TP testés sur les mèches (high/low) des bougies suivantes
        (si SL et TP sont touchés dans la même bougie, on suppose le SL : prudent)
      - gap : sortie au prix d'ouverture si pire que le SL
      - frais à l'entrée ET à la sortie
      - pas de ré-entrée sur la bougie de sortie
    `signaux` vient de analysis.technical.generer_signaux (même longueur que df).
    """
    opens = df['open'].to_numpy(dtype=float)
    highs = df['high'].to_numpy(dtype=float)
    lows = df['low'].to_numpy(dtype=float)
    closes = df['close'].to_numpy(dtype=float)

    capital = capital_initial
    pos = None
    trades = []
    equity = np.empty(len(closes))

    def fermer(prix_sortie, raison):
        nonlocal capital, pos
        qte, cout = pos['qte'], pos['qte'] * pos['entree']
        brut = ((prix_sortie - pos['entree']) if pos['side'] == 'LONG'
                else (pos['entree'] - prix_sortie)) * qte
        frais_sortie = qte * prix_sortie * frais
        profit = brut - pos['frais_entree'] - frais_sortie
        capital += cout + brut - frais_sortie
        trades.append({'side': pos['side'], 'profit': profit,
                       'rendement_pct': profit / cout * 100, 'raison': raison})
        pos = None

    for i in range(len(closes)):
        sig = signaux[i]['signal'] if signaux[i] else 'NEUTRE'
        ferme_ici = False

        if pos is not None:
            if pos['side'] == 'LONG':
                if lows[i] <= pos['sl']:
                    fermer(min(opens[i], pos['sl']), 'SL'); ferme_ici = True
                elif highs[i] >= pos['tp']:
                    fermer(pos['tp'], 'TP'); ferme_ici = True
                elif sig == 'VENTE':
                    fermer(closes[i], 'SIGNAL'); ferme_ici = True
            else:
                if highs[i] >= pos['sl']:
                    fermer(max(opens[i], pos['sl']), 'SL'); ferme_ici = True
                elif lows[i] <= pos['tp']:
                    fermer(pos['tp'], 'TP'); ferme_ici = True
                elif sig == 'ACHAT':
                    fermer(closes[i], 'SIGNAL'); ferme_ici = True

        if pos is None and not ferme_ici:
            side = 'LONG' if sig == 'ACHAT' else ('SHORT' if sig == 'VENTE' and allow_short else None)
            if side:
                prix = closes[i]
                cout = capital * part
                frais_entree = cout * frais
                capital -= cout + frais_entree
                if side == 'LONG':
                    sl, tp = prix * (1 - sl_pct), prix * (1 + tp_pct)
                else:
                    sl, tp = prix * (1 + sl_pct), prix * (1 - tp_pct)
                pos = {'side': side, 'entree': prix, 'qte': cout / prix,
                       'sl': sl, 'tp': tp, 'frais_entree': frais_entree}

        if pos is None:
            equity[i] = capital
        else:
            cout = pos['qte'] * pos['entree']
            brut = ((closes[i] - pos['entree']) if pos['side'] == 'LONG'
                    else (pos['entree'] - closes[i])) * pos['qte']
            equity[i] = capital + cout + brut

    if pos is not None:
        fermer(closes[-1], 'FIN')
        equity[-1] = capital

    profits = np.array([t['profit'] for t in trades]) if trades else np.array([])
    gains, pertes = profits[profits > 0].sum(), -profits[profits < 0].sum()
    pic = np.maximum.accumulate(equity)
    dd = ((equity - pic) / pic).min() * 100 if len(equity) else 0.0

    return {
        'capital_final': capital,
        'rendement_pct': (capital - capital_initial) / capital_initial * 100,
        'nb_trades': len(trades),
        'win_rate': (profits > 0).mean() * 100 if len(profits) else 0.0,
        'profit_factor': (gains / pertes) if pertes > 0 else (float('inf') if gains > 0 else 0.0),
        'drawdown_max': dd,
        'trades': trades,
        'equity': equity,
    }