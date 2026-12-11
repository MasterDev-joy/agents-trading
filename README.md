# agent-trading

Système de trading algorithmique **semi-autonome** (Binance, spot, long uniquement).
Phase actuelle : **J0 — cadre technique** (spécification, section 20). Aucun ordre n'est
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
