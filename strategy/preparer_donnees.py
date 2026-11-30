"""
Télécharge dans le cache toutes les données du protocole (développement ET validation),
SANS calculer le moindre signal ni résultat : la période de validation reste inexplorée.

On charge la fenêtre la plus ancienne en premier : elle remplit le cache pour les deux.
Si la connexion coupe, relancer la même commande : le téléchargement reprend.
"""
from config.settings import SYMBOL, DEV_FIN, DEV_MOIS, VALID_FIN, VALID_MOIS
from data.loader import charger_bougies
from strategy.variantes import VARIANTES


def main():
    for tf in sorted({v.timeframe for v in VARIANTES}):
        print(f"\n===== {tf} =====")
        charger_bougies(SYMBOL, tf, VALID_MOIS, fin=VALID_FIN)
        charger_bougies(SYMBOL, tf, DEV_MOIS, fin=DEV_FIN)
    print("\n✅ Données prêtes. Aucun résultat de stratégie n'a été calculé sur la période de validation.")


if __name__ == "__main__":
    main()