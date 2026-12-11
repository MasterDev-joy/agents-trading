# Matrice de traçabilité : spécification -> tests

Chaque exigence de la spécification a au moins un test nommé. Mise à jour à chaque jalon.

## J0 — cadre technique (section 20)

| Section | Exigence | Test |
|---|---|---|
| 20.3 | Dépendances entre couches à sens unique ; paquets déclarés | `tests/architecture/test_layers.py::test_layer_dependencies`, `::test_every_package_is_declared_and_has_an_init` |
| 20.3 | Imports absolus uniquement | `tests/architecture/test_layers.py::test_imports_are_absolute` |
| 20.2 | Noyau pur : ni réseau, ni pandas, ni numpy | `tests/architecture/test_layers.py::test_pure_core_has_no_network_or_dataframes` |
| 20.4 | Horloge injectée ; seul `clock.py` lit l'heure système | `tests/architecture/test_layers.py::test_only_the_clock_module_reads_system_time`, `tests/unit/test_clock.py` |
| 20.4 | Temps UTC avec fuseau explicite | `tests/unit/test_clock.py` |
| 20.4 | Prix et quantités en Decimal ; flottants refusés | `tests/unit/test_money.py` |
| 17.7 | Indicateurs arrondis à 8 décimales | `tests/unit/test_money.py::test_indicator_to_decimal_is_rounded_to_eight_places` |
| 7.4 | Hiérarchie d'erreurs | `tests/unit/test_errors.py` |
| 20.5 | Configuration stricte et empreinte | `tests/unit/test_config.py` |
| 20.5 | Garde d'environnement, confirmation du réel | `tests/unit/test_environment.py`, `tests/unit/test_cli.py` |
| 20.5 | Secrets jamais affichés, hors dépôt, masqués | `tests/unit/test_secrets_and_redaction.py`, `tests/unit/test_repo_hygiene.py` |
| 20.6 | Logs structurés, corrélés, masqués, rotation | `tests/unit/test_logging.py` |
| 20.7 | Aucun accès réseau dans les tests par défaut | `tests/unit/test_network_guard.py` |
| 20.8 | `data/`, `reports/`, secrets ignorés par git | `tests/unit/test_repo_hygiene.py` |

## J1 à J4

À remplir à l'ouverture de chaque jalon : sections 16 (J1), 17 (J2), 18 (J3), 19 (J4).
