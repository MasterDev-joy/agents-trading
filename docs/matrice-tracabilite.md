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

## J1 — module de données (section 16)

| Section | Exigence | Test |
|---|---|---|
| 16.4 | Structure : nombre de champs, en-tête, fichier vide ou corrompu -> fichier rejeté | `test_data_parsing.py::test_wrong_field_count_rejects_the_whole_file`, `::test_empty_and_header_only_files_are_rejected`, `test_data_sources.py::test_corrupted_zip_and_bad_encoding_are_rejected`, `test_data_importer.py::test_file_with_wrong_structure_is_rejected` |
| 16.4 | Unité du temps : 13 chiffres = ms, 16 = µs, normalisée et journalisée | `test_data_parsing.py::test_microsecond_timestamps_are_normalized_and_logged`, `test_data_importer.py::test_microsecond_archives_give_the_same_fingerprint` |
| 16.4 | Types : nombres valides, prix > 0, volume >= 0 -> ligne rejetée | `test_data_parsing.py::test_row_level_type_and_time_unit_rules` |
| 16.4 | Cohérence OHLC -> ligne rejetée | `test_data_parsing.py::test_ohlc_coherence_rule`, `::test_low_above_open_is_incoherent` |
| 16.4 | Alignement 00:00 UTC et clôture = ouverture + 1 jour - 1 ms | `test_data_parsing.py::test_open_not_aligned_on_midnight_is_rejected`, `::test_close_time_not_matching_open_plus_one_day_is_rejected` |
| 16.4 | Rien n'est jamais corrigé en silence | `test_data_parsing.py::test_rejected_rows_are_kept_verbatim_never_corrected`, `test_data_importer.py::test_row_level_rejections_leave_a_gap_never_a_correction` |
| 16.4 | Doublons identiques dédoublonnés ; divergents = conflit, import suspendu, lot annulé | `test_data_store.py::test_identical_duplicates_are_ignored`, `::test_divergent_duplicate_from_the_same_source_is_a_conflict`, `::test_conflict_cancels_the_whole_batch`, `test_data_importer.py::test_divergent_duplicate_suspends_the_symbol` |
| 16.4, 16.5 | Continuité : aucun trou pour BTC et ETH, 2 jours isolés pour les autres | `test_data_quality.py` (tolérances, statuts), `test_data_importer.py::test_missing_month_is_reported_and_leaves_a_blocking_gap`, `::test_failing_generalization_symbol_does_not_invalidate_the_dataset` |
| 16.4 | Aberrations : ± 25 % (BTC, ETH) ou ± 40 % (autres), volume nul ; alertes non bloquantes | `test_data_quality.py::test_variation_threshold_is_strict`, `::test_stricter_threshold_for_trading_symbols`, `::test_alerts_do_not_block_and_are_counted` |
| 16.4, 16.7 | Bougie non finalisée : marge, jamais servie, finalisée plus tard | `test_data_store.py::test_non_final_candle_is_hidden_then_replaced_by_the_final_one`, `test_data_importer.py::test_the_current_day_is_stored_but_never_served`, `::test_a_non_final_day_becomes_final_later`, `::test_finalization_waits_for_the_safety_margin` |
| 16.4 | Recoupement archive / API : alerte, l'archive prime | `test_data_store.py::test_archive_prevails_over_api_in_both_orders`, `test_data_importer.py::test_api_and_archive_divergence_is_an_alert_and_the_archive_wins` |
| 16.4 | Chauffe de 200 jours, historique insuffisant | `test_data_quality.py::test_clean_symbol_is_ok_with_first_decision_date`, `::test_insufficient_history_blocks` |
| 16.4 | Somme de contrôle vérifiée ; absente = information | `test_data_importer.py::test_checksum_mismatch_rejects_the_file_and_blocks_the_dataset`, `::test_unreadable_checksum_file_rejects_the_file`, `::test_missing_checksum_is_informational_not_blocking`, `test_data_sources.py::test_parse_checksum` |
| 16.3 | Empreinte de version indépendante de la source et du lot ; sensible à un prix | `test_data_store.py::test_fingerprint_is_stable_and_content_based`, `::test_fingerprint_changes_when_one_price_changes` |
| 16.3, 16.9 | Archives brutes conservées ; reconstruction hors ligne = même empreinte | `test_data_importer.py::test_raw_files_are_kept_byte_identical`, `::test_offline_rebuild_reproduces_the_same_fingerprint`, `test_data_cli.py::test_offline_rebuild_from_raw_files_gives_the_same_version` |
| 16.7 | Import atomique par lot, relance idempotente | `test_data_store.py::test_transaction_rolls_back_on_error`, `test_data_importer.py::test_second_online_run_is_idempotent_and_uses_the_local_copies` |
| 16.7 | Pagination de l'API au-delà de 1000 bougies | `test_data_importer.py::test_api_pagination_over_one_thousand_rows` |
| 16.1 | Anti-regard-vers-l'avenir : clôture strictement antérieure au moment de décision | `test_data_dataset_and_access.py::test_reader_serves_only_candles_closed_before_the_decision_time`, `::test_a_candle_is_not_visible_the_millisecond_before_it_closes` |
| 16.1 | Seule une version validée et intacte est lisible | `test_data_dataset_and_access.py::test_reader_needs_a_known_validated_untouched_version`, `::test_reader_refuses_a_version_that_is_not_validated` |
| 16.6 | Jeu final scellé : frontière figée, lecture refusée, accès explicite journalisé et compté | `test_data_dataset_and_access.py` (section scellement), `test_data_cli.py::test_show_refuses_a_day_in_the_sealed_final_set` |
| 16.9 | Rapport qualité lisible par symbole | `test_data_dataset_and_access.py::test_report_is_serializable_and_readable` |

Reste à faire à la main (critère 16.9) : comparer 5 bougies réelles avec le graphique Binance
(`python -m agent_trading data show BTCUSDT 2024-06-15`), et lancer l'import réel.

## J2 — indicateurs et stratégie (section 17)

| Section | Exigence | Test |
|---|---|---|
| 17.2 | Moyenne simple 200 j, D incluse, arrondie à 8 décimales | `test_indicators.py::test_sma_of_the_arithmetic_series_1_to_200`, `::test_sma_includes_the_decision_day`, `::test_sma_is_rounded_to_eight_places` |
| 17.2 | Niveau d'entrée : plus haut (High) de D-20 à D-1, D exclue | `test_indicators.py::test_entry_level_excludes_the_decision_day`, `::test_entry_level_uses_highs_not_closes` |
| 17.2 | Niveau de sortie : plus bas (Low) de D-9 à D, D incluse | `test_indicators.py::test_exit_level_includes_the_decision_day`, `::test_exit_level_ignores_older_lows` |
| 17.2 | Vraie amplitude et ATR simple (moyenne des 14 TR, 15 bougies), pas de Wilder | `test_indicators.py::test_true_range`, `::test_atr_is_the_simple_mean_of_the_last_14_true_ranges`, `::test_atr_with_an_exceptional_true_range` |
| 17.2 | Performance 90 j : rendement simple, seuls les deux points comptent | `test_indicators.py::test_performance_is_a_simple_return_over_the_lookback`, `::test_performance_needs_the_past_point_but_not_the_days_between` |
| 16.1, 17.1 | Fenêtre incomplète (trou, historique court) = indicateur indisponible = aucune décision | `test_indicators.py::test_tail_window_needs_enough_consecutive_days`, `::test_sma_is_unavailable_when_the_window_is_incomplete`, `test_strategy.py::test_an_incomplete_window_means_no_decision` |
| 17.7 | Résultats identiques d'un calcul à l'autre | `test_indicators.py::test_indicators_are_reproducible` |
| 17.4, 17.9 | Comparaisons strictes : égalité = aucun signal | `test_strategy.py::test_close_equal_to_the_entry_level_gives_no_signal`, `::test_close_equal_to_or_just_below_the_average_disables_the_filter` |
| 17.4 | Choix du symbole : meilleure performance 90 j, indisponible battue, égalité = BTC | `test_strategy.py::test_best_ninety_day_performance_wins`, `::test_exact_tie_goes_to_btc_whatever_the_input_order`, `::test_the_available_performance_beats_the_unavailable_one` |
| 17.4 | Une seule position à la fois | `test_strategy.py::test_no_entry_while_a_position_is_open` |
| 17.4, 17.9 | Anti-poursuite : strictement au-dessus de 1,03 x le niveau d'entrée | `test_strategy.py::test_chase_limit_is_strict_and_based_on_the_breakout_level` |
| 17.3, 17.9 | Stop initial = max(prix - 2 x ATR, niveau de sortie) ; ATR plus grand = stop plus loin | `test_strategy.py::test_initial_stop_uses_the_larger_of_the_atr_stop_and_the_exit_level`, `::test_a_larger_atr_moves_the_stop_further_away` |
| 17.3, 17.9 | Stop non inférieur au prix obtenu : sortie d'urgence | `test_strategy.py::test_stop_not_below_the_fill_price_triggers_an_emergency_exit` |
| 17.3 | Stop suiveur monotone, jamais abaissé ; donnée manquante : stop inchangé | `test_strategy.py::test_stop_is_never_lowered`, `::test_missing_exit_level_keeps_the_previous_stop`, `::test_the_stop_is_monotonic_over_any_sequence_of_exit_levels` |
| 17.3 | Filet d'urgence : clôture sous le stop actif, position encore ouverte | `test_strategy.py::test_emergency_exit_when_the_close_is_below_the_active_stop` |
| 17.8 | Signal journalisable avec toutes les valeurs vues | `test_strategy.py::test_entry_when_filter_is_active_and_breakout_occurs` |
| 16.6 | Lecture des bougies uniquement par le lecteur protégé (jeu final refusé) | `test_signals_cli.py::test_signals_refuse_a_day_in_the_sealed_final_set` |

Cas du tableau 17.9 traités au J3 (risk engine) : quantité arrondie à zéro, pause après trois
pertes consécutives. Vérification manuelle (critère 17.10) : comparer `python -m agent_trading
signals --day AAAA-MM-JJ` avec un graphique (moyenne 200 j, plus haut des 20 jours précédents).

## J3 (livraison 1) — portefeuille et simulateur d'exchange (sections 18.7 à 18.11)

| Section | Exigence | Test |
|---|---|---|
| 18.3, 18.8 | Frais prélevés sur l'actif reçu : quantité nette à l'achat, USDT net à la vente | `test_exchange_sim.py::test_trade_a_buy_fills_with_slippage_and_fee_taken_on_the_received_asset`, `::test_market_sell_credits_usdt_net_of_the_fee` |
| 18.3 | Stop posé sur la quantité nette arrondie vers le bas ; poussière libre | `test_exchange_sim.py::test_trade_a_stop_is_placed_on_the_net_quantity_and_locks_it` |
| 18.8, 18.11 | Trade A (stop touché), trade B (gap sous le stop), trade C (stop refusé) calculés à la main | `test_exchange_sim.py::test_trade_a_stop_touched_during_the_day_fills_at_the_stop_minus_slippage`, `::test_trade_b_a_gap_below_the_stop_exits_at_the_open_minus_slippage`, `::test_trade_c_a_stop_not_below_the_price_is_refused_and_nothing_is_locked` |
| 18.8 | Prix d'exécution sur la grille de prix, dans le sens défavorable | `test_exchange_sim.py` (prix 1847,22 ; 2001,00), `test_exchange_filters.py::test_price_rounding_goes_in_the_requested_direction` |
| 17.3, P0 | Valeur minimale d'un stop calculée au prix du stop | `test_exchange_sim.py::test_stop_minimum_value_is_computed_at_the_stop_price_not_the_market_price` |
| P0 | Filtres lus au format réel de Binance (NOTIONAL / MIN_NOTIONAL, LOT_SIZE, PRICE_FILTER) | `test_exchange_filters.py`, `test_exchange_info_cli.py` |
| 18.7 | Erreurs typées comme sur Binance ; identifiant client unique ; recherche par identifiant | `test_exchange_sim.py::test_a_client_order_id_cannot_be_reused`, `::test_orders_are_found_by_client_id_for_reconciliation`, `::test_insufficient_balances` |
| Section 6 | Annulation et remplacement du stop ; échec partiel = position sans protection | `test_exchange_sim.py::test_cancel_replace_raises_the_stop_without_a_gap`, `::test_cancel_replace_partial_failure_leaves_the_position_unprotected` |
| 18.9 | PnL d'un trade net de frais et de glissement ; poussière suivie à part | `test_portfolio.py::test_trade_a_pnl_is_net_of_all_fees_and_slippage`, `::test_dust_is_tracked_apart_and_valued_in_the_equity` |
| 19.14 | Somme des PnL = variation du capital, à la poussière près | `test_portfolio.py::test_sum_of_trade_pnls_matches_the_equity_change_up_to_the_dust` |
| 18.9 | Registre cohérent avec les soldes de l'exchange ; écart détecté | `test_portfolio.py::test_the_ledger_agrees_with_the_exchange_balances`, `::test_balance_differences_reveal_an_unexplained_gap` |
| 18.9 | Capital, plus haut, drawdown ; nouveau point de référence après disjoncteur | `test_portfolio.py::test_snapshots_track_the_peak_and_the_drawdown`, `::test_the_peak_never_decreases_and_a_reset_sets_a_new_reference` |
| 18.10 | Pannes rejouables : délai avant/après, rejet, limite de débit, maintenance, exécution partielle, liste retardée | `test_exchange_faults.py` |
| 19.8 | Scénario de stress : frais et glissements doublés | `test_exchange_sim.py::test_stress_costs_double_fees_and_slippage` |
| 18.11 | Mêmes entrées, mêmes résultats | `test_exchange_sim.py::test_same_inputs_give_identical_results`, `test_exchange_faults.py::test_faults_are_replayable_and_logged` |

Livraison 2 du J3 (risk engine, règles R1 à R11) : à venir. Vérification manuelle P0 :
`python -m agent_trading exchange-info` (filtres réels, STOP_LOSS autorisé).

## J3 (livraison 2) — risk engine (sections 18.1 à 18.6)

| Section | Exigence | Test |
|---|---|---|
| 18.1 | Verdict = fonction pure et reproductible ; toutes les règles évaluées | `test_risk_engine.py::test_the_decision_is_reproducible`, `::test_all_rules_are_evaluated_even_after_the_first_failure` |
| 18.2 R1 | Seul le mode ACTIF autorise une entrée | `test_risk_engine.py::test_r1_only_the_active_mode_allows_entries` |
| 18.2 R2 | Plafond cumulatif : capital >= 50 % du capital initial (inclusif) | `test_risk_engine.py::test_r2_cumulative_floor_is_inclusive_at_fifty_percent` |
| 18.2 R3 | Disjoncteur : se déclenche exactement à 20 % de drawdown | `test_risk_engine.py::test_r3_the_circuit_breaker_triggers_exactly_at_twenty_percent`, `test_risk_transitions.py::test_circuit_breaker_triggers_exactly_at_twenty_percent` |
| 18.2 R4 | Pause après pertes, fin inclusive | `test_risk_engine.py::test_r4_pause_blocks_until_its_end_inclusive` |
| 18.2 R5 | Position unique, pas d'ordre d'entrée en cours | `test_risk_engine.py::test_r5_single_position_and_no_pending_entry` |
| 18.2 R6 | Jeu validé, bougie finalisée, fenêtres complètes | `test_risk_engine.py::test_r6_data_quality`, `::test_r6_incomplete_window` |
| 18.2 R7, 18.3 | Dimensionnement ; stop pré-validé (quantité nette, valeur au prix du stop) avant l'entrée | `test_risk_sizing.py` (exemple de la spécification, stop non plaçable), `test_risk_engine.py::test_r7_refuses_an_entry_whose_stop_could_not_be_placed` |
| 18.3 | Une taille valide est toujours exécutable (achat et stop acceptés par l'exchange) | `test_risk_sizing.py::test_a_valid_sizing_is_always_executable_on_the_exchange` |
| 18.2 R8 | Anti-poursuite stricte ; dérive de 1,5 % en valeur absolue depuis la demande | `test_risk_engine.py::test_r8_anti_chase_is_strict`, `::test_r8_drift_since_the_request_uses_the_absolute_value` |
| 18.2 R9 | USDT suffisant avec glissement | `test_risk_engine.py::test_r9_enough_usdt_for_the_order_with_slippage` |
| 18.2 R10 | Configuration identique à celle validée | `test_risk_engine.py::test_r10_the_configuration_must_be_the_validated_one` |
| 18.2 R11, 9.6 | Modes d'autonomie : approbation, veto, automatique | `test_risk_engine.py::test_autonomy_mode_decides_how_an_approved_entry_proceeds` |
| 18.6 | Plusieurs règles échouent : toutes consignées, la première donne le motif | `test_risk_engine.py::test_several_failures_are_all_recorded_and_the_first_one_gives_the_reason` |
| 18.1 | Les protections ne sont jamais bloquées | `test_risk_engine.py::test_protective_orders_do_not_depend_on_the_system_mode`, `::test_a_protective_order_cannot_exceed_the_held_quantity` |
| 17.6, 17.9 | Perte = résultat net négatif ; pause seulement après la 3e perte consécutive ; compteur remis à zéro à la fin de la pause | `test_risk_transitions.py::test_pause_only_after_the_third_consecutive_loss`, `::test_the_streak_restarts_at_zero_when_the_pause_ends` |
| 18.4 | Reprise après disjoncteur : nouveau point de référence, compteur remis à zéro, réconciliation propre et confirmation exigées | `test_risk_transitions.py::test_resume_after_the_breaker_sets_a_new_reference_and_clears_the_streak`, `::test_resume_is_refused_without_a_clean_reconciliation_or_confirmation` |
| 18.4 | Verrou du plafond cumulatif : arrêt définitif, levée par motif écrit et délai de 24 h | `test_risk_transitions.py::test_the_cumulative_floor_gives_a_final_halt_with_priority_over_the_breaker`, `::test_lifting_the_cumulative_floor_needs_a_written_reason_and_a_24h_cooldown` |
| 18.5 | Mouvement de capital externe : pause, confirmation, ajustement des références, ou arrêt si non reconnu | `test_risk_transitions.py` (section mouvements) |
| 18.1 | Journée type : signal, risk engine, exécution, stop, portefeuille, risque | `test_risk_integration.py` |

Reste au J4 : moteur de backtest et rapport (section 19).

## J4

À remplir à l'ouverture : moteur de backtest et rapport (section 19).
