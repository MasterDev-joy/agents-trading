from collections import Counter

from strategy.optimizer import recuperer_donnees
from analysis.technical import calculer_indicateurs, generer_signaux


def regles(s: dict) -> str:
    """Quelles règles ont contribué à ce signal."""
    tags = []
    for r in s['raisons']:
        if r.startswith('RSI'):
            tags.append('RSI')
        elif 'MACD croisement haussier' in r:
            tags.append('MACD')
        elif 'Bollinger inférieure' in r:
            tags.append('BOLL')
    return '+'.join(sorted(set(tags))) or 'aucune'


def main():
    df = recuperer_donnees()
    signaux = generer_signaux(calculer_indicateurs(df))
    valides = [s for s in signaux if s and s['tendance'] != 'INCONNUE']

    candidats = [s for s in valides if s['force_brute'] > 0]
    bloques = [s for s in candidats if any('ACHAT bloqué' in r for r in s['raisons'])]
    achats = [s for s in valides if s['signal'] == 'ACHAT']
    ventes = [s for s in valides if s['signal'] == 'VENTE']

    print(f"\nBougies analysées (hors échauffement) : {len(valides)}")
    print(f"Candidats d'achat avant filtre        : {len(candidats)}")
    print(f"  bloqués par le filtre de tendance   : {len(bloques)}")
    print(f"ACHATS finaux                         : {len(achats)}")
    print(f"VENTES finales                        : {len(ventes)}")

    print("\nTendances à l'achat :", dict(Counter(s['tendance'] for s in achats)))
    print("Règles à l'origine des ACHATS :")
    for combo, n in Counter(regles(s) for s in achats).most_common():
        print(f"   {combo:<15} {n}")
    print("Règles à l'origine des candidats BLOQUÉS :")
    for combo, n in Counter(regles(s) for s in bloques).most_common():
        print(f"   {combo:<15} {n}")


if __name__ == "__main__":
    main()