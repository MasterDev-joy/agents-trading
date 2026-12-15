# agent-trading

Système de trading algorithmique **semi-autonome** (Binance, spot, long uniquement).
Phase actuelle : **J3 — simulateur d'exchange, portefeuille et risk engine** (spécification, sections 16 à 18 et 20). Aucun ordre n'est
envoyé par ce dépôt à ce stade.

> Le document de référence est « agent-trading — Spécifications consolidées ». En cas de
> divergence entre ce dépôt et le document, le document prévaut ; signalez l'écart.

## Prérequis (Windows)

- Python **3.12** (le lanceur `py -3.12` doit fonctionner)
- Git, VS Code, PowerShell (ou Git Bash)

## Installation depuis zéro (PowerShell)

```powershell
cd C:\chemin\vers\agent-trading
# Si l'exécution des scripts est bloquée : Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
.\scripts\check.ps1
```

`setup.ps1` crée l'environnement virtuel `.venv`, installe les dépendances épinglées
(`requirements-dev.txt`) puis le projet en mode éditable. `check.ps1` est la **commande
unique « tout tester »** : analyse (ruff), format, tests rapides.

### Variante Git Bash

```bash
py -3.12 -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements-dev.txt
python -m pip install -e . --no-deps
./scripts/check.sh
```

## Commandes utiles

```powershell
.\.venv\Scripts\python.exe -m agent_trading version
.\.venv\Scripts\python.exe -m agent_trading config-fingerprint
$env:AGENT_TRADING_ENV = "BACKTEST"; .\.venv\Scripts\python.exe -m agent_trading show-env
.\.venv\Scripts\python.exe -m pytest -m network    # test réseau, à la main
```

## Données de marché (J1)

Commandes (à lancer sur votre PC, avec accès Internet pour l'import) :

```powershell
$py = ".\.venv\Scripts\python.exe"
# 1. Import : archives mensuelles Binance puis API publique (plusieurs minutes la première fois)
& $py -m agent_trading data import --since 2024-01        # ou sans --since pour tout l'historique
# 2. Validation : rapport qualité, version (empreinte) et scellement du jeu final
& $py -m agent_trading data validate
# 3. Relire le dernier rapport
& $py -m agent_trading data report
# 4. Vérification manuelle : comparer la bougie affichée avec le graphique Binance
& $py -m agent_trading data show BTCUSDT 2024-06-15
# Reconstruction hors ligne depuis les archives brutes (même empreinte attendue)
& $py -m agent_trading data import --offline --since 2024-01
```

- Les archives originales sont conservées telles quelles dans `data/raw/<SYMBOLE>/`
  (fichier `.zip`, sa somme de contrôle, et les réponses API en `.json`).
- La base nettoyée est `data/market.sqlite`. Ne jamais la modifier à la main.
- Un fichier rejeté reste dans `data/raw/` : supprimez-le pour qu'il soit retéléchargé.
- La **première validation réussie fige la frontière du jeu final** (24 derniers mois).
  `data show` refuse tout jour situé après cette frontière.
- Code de retour de `data validate` : 0 si le jeu est validé, 1 sinon.

## Indicateurs et signaux (J2)

```powershell
# Indicateurs et décision d'un jour (jeu de développement uniquement, jeu final refusé)
& $py -m agent_trading signals --day 2024-10-01
# Alertes et constats enregistrés à l'import (ajouter --all pour les informations)
& $py -m agent_trading data findings --symbol ADAUSDT
```

Pour vérifier à la main : sur un graphique journalier, la **moyenne simple 200 j** doit
correspondre à la ligne « moyenne 200 j », le **niveau d'entrée** au plus haut des 20 bougies
PRÉCÉDENT le jour D (D exclue), le **niveau de sortie** au plus bas des 10 dernières bougies
(D incluse). L'ATR est une moyenne simple des 14 dernières vraies amplitudes (pas de lissage).

## Filtres réels des paires (vérification P0)

```powershell
& $py -m agent_trading exchange-info --symbols BTCUSDT ETHUSDT
```

Affiche pas de prix, quantité minimale et pas, valeur minimale d'ordre, et surtout si l'ordre
**STOP_LOSS** est autorisé sur la paire. Les réponses originales sont enregistrées dans
`data/exchange_info/`. Le simulateur d'exchange (`exchange/sim.py`) lit ce même format.

## Environnement et garde du réel

La variable `AGENT_TRADING_ENV` est **obligatoire** (`BACKTEST`, `TESTNET`, `PAPER`, `LIVE`),
sans valeur par défaut. `LIVE` exige en plus
`AGENT_TRADING_CONFIRM_LIVE=I-CONFIRM-LIVE-TRADING`. Sans cela, le programme refuse de
démarrer.

## Secrets

- **Jamais dans le dépôt.** Le fichier de secrets se place hors du dépôt, par exemple
  `%USERPROFILE%\.agent-trading\secrets.env`, désigné par `AGENT_TRADING_SECRETS_FILE`.
  Format : une ligne `NOM=valeur` (noms attendus listés dans `.env.example`).
- Sous Windows, restreignez l'accès à votre compte (à vérifier chez vous) :

```powershell
icacls "$env:USERPROFILE\.agent-trading\secrets.env" /inheritance:r /grant:r "${env:USERNAME}:(R,W)"
```

- Clés Binance : droit de **trading spot uniquement, jamais de retrait**. Procédure de
  révocation : `runbooks/revoquer-cle-api.md`.

## Premier commit et étiquette

```bash
git init
git add .
git status          # vérifier qu'aucun secret, aucune donnée ni aucun rapport n'apparaît
git commit -m "J0 : cadre technique"
git tag cadre-ok
```

Dépôt **privé** uniquement. `data/` et `reports/` ne sont jamais versionnés.

## Arborescence

```
config/        configuration figée (strategy.toml) — jamais de secrets
docs/          journal des décisions, matrice de traçabilité spécification -> tests
runbooks/      procédures d'exploitation
scripts/       setup et check (PowerShell et Git Bash)
src/agent_trading/
  common/      erreurs, horloge, argent, environnement, secrets, logs, configuration
  data/ indicators/ strategy/ risk/ exchange/ portfolio/ execution/ journal/
  backtest/ notify/ scheduler/        (remplis aux jalons suivants)
tests/         unit/ golden/ scenarios/ contract/ architecture/
```

## Règles de travail

- Un jalon n'est clos que lorsque ses tests d'acceptation passent et que la
  `docs/matrice-tracabilite.md` est à jour.
- Prix et quantités en `Decimal` ; temps en UTC avec fuseau ; horloge injectée.
- Le noyau (indicateurs, stratégie, risk engine) n'utilise ni réseau ni pandas.
- Le jeu final (24 derniers mois) reste scellé jusqu'à la porte P2.
