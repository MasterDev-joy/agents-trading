# Révoquer une clé API ou un jeton exposé

Quand : une clé ou un jeton est apparu dans un fichier versionné, un log, une capture
d'écran, un message, ou vous avez un doute.

## Clé Binance

1. **Supprimer la clé tout de suite** depuis la gestion des clés API de votre compte
   Binance. Ne pas attendre de comprendre l'origine de la fuite.
2. Vérifier l'historique des ordres, des transferts et des retraits du compte.
3. Créer une nouvelle clé : **trading spot uniquement, jamais de droit de retrait**.
   Restriction par adresse IP uniquement si votre adresse est fixe.
4. Remplacer la valeur dans le fichier de secrets **hors dépôt**, puis redémarrer.
5. Si la clé a été commitée : la considérer comme compromise même après suppression du
   commit (l'historique git la conserve). Ne pas réutiliser la clé.

## Jeton du bot Discord

1. Régénérer le jeton depuis le portail développeur Discord (l'ancien est invalidé).
2. Mettre à jour le fichier de secrets hors dépôt, puis redémarrer le bot.

## Après l'incident

- Noter la date, la cause et la correction dans `docs/journal-decisions.md`.
- Relancer `.\scripts\check.ps1` : le test d'hygiène détecte les valeurs ressemblant à
  des secrets dans les fichiers du dépôt.
