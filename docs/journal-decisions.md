# Journal des décisions

Résumé daté des décisions structurantes. Le détail et les justifications sont dans le
document « agent-trading — Spécifications consolidées ».

| Date | Décision |
|---|---|
| 2026-12-01 | Marché crypto sur Binance (spot, long uniquement) ; paires BTC/USDT et ETH/USDT ; swing en bougies journalières |
| 2026-12-01 | IA hybride : moteur déterministe qui décide, IA consultative optionnelle et hors v1 |
| 2026-12-01 | Capital de départ de 20 à 50 $ ; validation humaine au début, puis mode veto, puis automatique |
| 2026-12-04 | Stop déclenchant un ordre au marché ; bot Discord connecté ; SQLite local avec sauvegarde quotidienne |
| 2026-12-05 | Données publiques Binance ; 24 derniers mois scellés pour le jeu final ; verdicts GO / GO PRUDENT / NON CONCLUANT / NO-GO |
| 2026-12-07 | Plafond cumulatif à 50 % du capital initial ; actifs de généralisation : SOL, BNB, ADA, XRP |
| 2026-12-08 | ATR simple ; un seul mécanisme de sortie (stop suiveur sur Binance) ; frais prélevés sur l'actif reçu, stop sur quantité nette |
| 2026-12-09 | Compteur de pertes remis à zéro après la pause ; variante de stress « entrée retardée » ; clés API sans droit de retrait |
| 2026-12-10 | Python 3.12 sous Windows ; identifiants en anglais, documentation en français ; développement dans la conversation ; feu vert J0 |
| 2026-12-12 | J0 validé sous Windows ; J1 : archives mensuelles puis API, SQLite `data/market.sqlite`, archives brutes dans `data/raw/` ; frontière du jeu final figée au premier jeu validé |
| 2026-12-12 | J1 validé sous Windows (six symboles, 1076 jours, jeu final scellé dès 2024-12-12) ; J2 : indicateurs calculés en Decimal exact et arrondis à 8 décimales |
| 2026-12-13 | J2 validé sous Windows ; J3 découpé en deux livraisons (simulateur et portefeuille, puis risk engine) ; calcul des indicateurs en Decimal exact |
| 2026-12-13 | P0 vérifié sur Binance : STOP_LOSS et MARKET autorisés sur BTCUSDT et ETHUSDT, valeur minimale 5 USDT appliquée au marché ; J3 livraison 1 validée |

Toute modification d'un paramètre de `config/strategy.toml` change l'empreinte de la
configuration : l'ajouter ici, avec la date et la raison, et la compter dans le journal
d'essais du rapport de backtest.
