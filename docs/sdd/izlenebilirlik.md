# Gereksinim – doğrulama izlenebilirliği

Üretildi: 2026-12-06T23:02:09+03:00 · komut: `python scripts/trace.py` · kaynak: `docs/sdd/gereksinimler.csv`. Test sonucu bu komutun çalıştırdığı pytest koşusundan alınır.

| Kimlik | Kaynak | Gereksinim | Doğrulama | Sonuç |
|---|---|---|---|---|
| G-01 | R 6.4 k2, S 27 | Araç yükü ≤ ⌊0,90 × koltuk⌋ (27→24, 45→40); tam kapasite geçer, +1 reddedilir | `test_contract_toy.py::test_effective_capacity_rule`<br>`test_validator_cases.py::test_capacity_24_passes`<br>`test_validator_cases.py::test_capacity_25_fails`<br>`test_routing_toy.py::test_full_capacity_one_vehicle`<br>`test_routing_toy.py::test_capacity_plus_one_splits` | GEÇTİ |
| G-02 | R 6.4 k1 | Kapasiteyi aşan durak talebi bölünür, hiçbir koltuk sessizce düşmez | `test_routing_toy.py::test_single_stop_over_capacity_is_split`<br>`test_validator_cases.py::test_same_stop_split_visit`<br>`test_status_honesty.py::test_unserved_is_listed_not_dropped` | GEÇTİ |
| G-03 | R 6.4, KE1 H1 | Her grubun ilk alışı ≥ T − 90 dk | `test_validator_cases.py::test_early_pickup`<br>`test_routing_toy.py::test_sequence_rules` | GEÇTİ |
| G-04 | R 6.4 k5, K-02 | Her grubun araç içi süresi ≤ 1,5 × doğrudan süre (durak→Maslak) | `test_validator_cases.py::test_n2_ride_time`<br>`test_routing_toy.py::test_sequence_rules` | GEÇTİ |
| G-05 | R 6.4 k4 | Varış penceresi araçtaki her grup için ayrı denetlenir (sabit / ±30 / ±60) | `test_validator_cases.py::test_n4_window_per_group`<br>`test_contract_toy.py::test_toy_groups` | GEÇTİ |
| G-06 | R 6.4 k7 | Yürüme ≤ 10 dk | `test_validator_cases.py::test_walk_reserved`<br>`test_validator_cases.py::test_walk_no_response`<br>`test_generate.py::test_origins_walk_and_default` | GEÇTİ |
| G-07 | R 6.4, kullanıcı şartı | Açık rota: ilk alıştan başlar, Maslak'ta biter; depoya dönüş yok | `test_contract_toy.py::test_expected_plan_hand_values`<br>`test_validator_cases.py::test_unknown_ref` | GEÇTİ |
| G-08 | R 2, R 5 tablo, K-09 | Ş1 ve Ş2 varsayılan olarak aynı araçta olamaz; havuz yalnız karşılıklı izinle ve ayrı etiketli senaryoda | `test_validator_cases.py::test_n1_only_company_violations`<br>`test_validator_cases.py::test_one_sided_partner_not_enough`<br>`test_routing_toy.py::test_mutual_pool_merges_vehicles`<br>`test_routing_toy.py::test_one_sided_permission_is_not_pooling`<br>`results/scenarios.md` | GEÇTİ |
| G-09 | R 6.4 amaç, K-04, K-05 | Amaç tutarlı günlük birimlerle: sabit + km + λ·CO₂; aylık filo ayrı raporlanır | `test_contract_toy.py::test_expected_plan_hand_values`<br>`test_validator_cases.py::test_cost_mismatch_objective_and_tolerance`<br>`test_validator_cases.py::test_totals_mismatch`<br>`results/scenarios.md` | GEÇTİ |
| G-10 | R 6.4 | λ duyarlılığı maliyet ve CO₂ ayrı sütunlarda raporlanır | `results/lambda_sensitivity.md` | GEÇTİ |
| G-11 | R 6.5, 5.d, S 28 | MILP 15–25 durakta; durum, alt sınır ve gap raporlanır; süre sınırındaki çözüm OPTIMAL denmez | `test_routing_milp.py::test_toy3_optimal`<br>`test_routing_milp.py::test_milp_equals_exact`<br>`test_routing_milp.py::test_scale`<br>`test_status_honesty.py::test_time_limited_milp_reports_bound_and_gap`<br>`test_routing_setpart.py::test_toy3_equals_exact`<br>`test_routing_setpart.py::test_enumeration_limit_is_honest`<br>`results/milp_vs_heuristic.md`<br>`results/milp_long.md`<br>`results/milp_exact.md` | GEÇTİ |
| G-12 | R 6.5, K-12 | Tam ölçek için sezgisel (CW + yerel arama; seçenek olarak tabu arama); sezgisel sonuç FEASIBLE etiketlidir | `test_routing_cw.py::test_random_vs_exact_small`<br>`test_routing_tabu.py::test_tabu_vs_exact_and_cw`<br>`test_routing_cw.py::test_scale`<br>`test_status_honesty.py::test_heuristic_is_never_optimal` | GEÇTİ |
| G-13 | Kullanıcı şartı, K-11 | Doğrulayıcı çözücüden bağımsızdır (routing import etmez) | `test_independence.py::test_no_routing_import_in_sources_ast`<br>`test_independence.py::test_checker_does_not_load_routing_module` | GEÇTİ |
| G-14 | Kullanıcı şartı | Uygunsuz örnek: tek başına uygun rotası olmayan talep plandan düşmez, gerekçesiyle görünür | `test_routing_toy.py::test_infeasible_stop_reported_not_dropped`<br>`test_routing_cw.py::test_direct_95_min_stop_unserved`<br>`test_routing_milp.py::test_toy3_stop_C_alone_infeasible`<br>`test_validator_cases.py::test_n3_missing_demand_and_flag` | GEÇTİ |
| G-15 | Kullanıcı şartı | Yolcu düşürerek elde edilen maliyet azalması tasarruf sayılmaz | `test_validator_cases.py::test_n3_missing_demand_and_flag`<br>`test_status_honesty.py::test_unserved_is_listed_not_dropped`<br>`results/scenarios.md` | GEÇTİ |
| G-16 | R 6.6, K-07 | Bineceğim / binmeyeceğim / cevap vermedi: son durum tek kovada, kesimden sonrası yok sayılır, çift sayım yok | `test_demand_toy.py::test_cutoff_and_latest_status`<br>`test_contract_toy.py::test_duplicate_bucket_rejected`<br>`test_forecast.py::test_reserved_employees_get_no_forecast`<br>`test_demand_toy.py::test_no_response_only_gets_forecast` | GEÇTİ |
| G-17 | R 6.6, K-08 | Basit geçmiş ortalaması (M0); ileri tarihli, aynı gün sızıntısı olmadan, şirket ve durak düzeyinde değerlendirme | `test_forecast.py::test_no_leakage_from_day_d_and_later`<br>`test_forecast.py::test_m0_shrinkage_formula`<br>`test_forecast.py::test_evaluate_small`<br>`results/forecast_eval.md` | GEÇTİ |
| G-18 | R 7.1–7.4, R 5 tablo | Sentetik veri: sabit tohum, 66 iş günü, Ş1 350 / Ş2 520, ≈184 / 260 binen, günlük değişkenlik; ofise gelme, binme, ön bildirim ayrı olaylar | `test_generate.py::test_same_seed_same_bytes`<br>`test_generate.py::test_employee_counts`<br>`test_generate.py::test_history_shape_and_calendar`<br>`test_generate.py::test_calibration_targets`<br>`test_generate.py::test_events_are_consistent`<br>`results/calibration.md` | GEÇTİ |
| G-19 | R 7.4, kullanıcı şartı | Veri sözlüğü her alanı GÖZLEM / SENTETİK / VARSAYIM etiketler; dış veri yoksa etiketli yerel örnek | `docs/VERI_SOZLUGU.md`<br>`test_generate.py::test_dataset_matrix_bosphorus` | GEÇTİ |
| G-20 | Kullanıcı şartı, R 7.4 | Kişi adı ve gerçek ev adresi yok; manifestte çalışan kimliği yok | `test_generate.py::test_no_name_or_address_columns`<br>`test_pipeline.py::test_manifest_matches_plan_and_has_no_employee_ids` | GEÇTİ |
| G-21 | R 1.3, 6.7 | Çalışan rezervasyonunu değiştirir → durak talebi güncellenir → planlayıcı çalışır → çalışan durak, kalkış ve ETA'yı görür | `test_demand_toy.py::test_preference_change_updates_stop_demand`<br>`test_pipeline.py::test_reservation_change_updates_plan`<br>`test_pipeline.py::test_employee_view_shows_stop_departure_eta`<br>`test_app.py::test_employee_page_and_change`<br>`test_mobile.py::test_late_existing_record_does_not_hide_demo_change` | GEÇTİ |
| G-22 | R 5.h–i KE2, 6.7 | Şirket paneli doluluk, araç, maliyet, CO₂'yi aynı plandan gösterir | `test_pipeline.py::test_panel_numbers_come_from_same_plan`<br>`test_app.py::test_company_panel_same_numbers`<br>`test_pipeline.py::test_run_dir_has_single_plan_read_by_all` | GEÇTİ |
| G-23 | R 6.7 adım 4 | Servis firmasına manifest (araç, durak sırası, alış, kişi sayısı) | `test_pipeline.py::test_manifest_matches_plan_and_has_no_employee_ids` | GEÇTİ |
| G-24 | R 6.7 adım 6 | Gerçekleşen biniş geri beslemesi ertesi günün tahminine girer | `test_pipeline.py::test_simulated_day_boards_reserved_and_counts_unserved`<br>`test_forecast.py::test_append_realized_feeds_next_day` | GEÇTİ |
| G-25 | R 5.c, KE1 | Toplu taşıma süre karşılaştırması (TAHMİN etiketli) ve simüle araç konumu (SİMÜLASYON etiketli) | `test_generate.py::test_transit_estimate`<br>`test_pipeline.py::test_simulated_position_states` | GEÇTİ |
| G-26 | Kullanıcı şartı, K-16 | Demo internet ve API anahtarı olmadan açılır; uçtan uca toy akışı doğrulayıcıdan geçer | `test_integration_toy.py::test_toy_end_to_end`<br>`test_app.py::test_home_shows_plan` | GEÇTİ |
| G-27 | R 2, 5.f, S 20–21 | Sabit sistem / şirket içi dinamik / izinli havuz aynı talep üzerinde; referans Ş1 12→10, Ş2 20→14; yalnız sabah sınırı yazılı | `results/scenarios.md` | GEÇTİ |
| G-28 | Kullanıcı şartı | Her sonuç tablosu tek komutla yeniden üretilir (komut, tohum, kod sürümü başlıkta) | `results/scenarios.md`<br>`results/lambda_sensitivity.md`<br>`results/milp_vs_heuristic.md`<br>`results/plan_stability.md`<br>`results/forecast_eval.md`<br>`results/rounding_compare.md`<br>`test_generate.py::test_same_seed_same_bytes` | GEÇTİ |
| G-29 | R 1.3, R 3, S 30, K-25 | Çalışan mobil uygulaması (telefon görünümü, internetsiz): numarayla giriş, yarın bineceğim/binmeyeceğim ve durak, alış/ETA/araç, toplu taşıma karşılaştırması, simüle araç konumu; sayılar şirket paneliyle aynı plan dosyasından | `test_mobile.py::test_me_matches_plan_file`<br>`test_mobile.py::test_static_and_security_headers`<br>`test_mobile.py::test_client_loads_nothing_from_internet`<br>`test_mobile.py::test_input_validation` | GEÇTİ |
| G-30 | R 5.c, K-24 | Günlük bildirim yerine yalnız plan değişince bildirim: planı değişen kesin yolcuya ve değişikliği yapana; yanıt vermeyene tahmini koltuk için bildirim yok | `test_mobile.py::test_reservation_repairs_plan_and_notifies_only_affected`<br>`test_repair.py::test_no_change_keeps_plan` | GEÇTİ |
| G-31 | R 6.7, K-24 | Kesim öncesi tek değişiklik yalnız ilgili aracı değiştirir; onarılan plan doğrulayıcıdan geçer; tam çözüm kesimde | `test_repair.py::test_cancel_removes_stop_only_on_that_vehicle`<br>`test_repair.py::test_new_rider_is_inserted_feasibly`<br>`test_repair.py::test_synthetic_single_cancel_touches_one_vehicle`<br>`results/plan_stability.md` | GEÇTİ |

pytest: 138 test fonksiyonu (parametreli testin örnekleri tek sayılır, en kötü sonucu alınır), 138 geçti, 0 atlandı, 0 kaldı.

Bir gereksinime bağlanmamış testler (yardımcı/ayrıntı testleri):

- `tests/test_contract_toy.py::test_expected_assignments`
- `tests/test_contract_toy.py::test_forecast_rounding_rule`
- `tests/test_demand_toy.py::test_builder_reproduces_committed_input`
- `tests/test_forecast.py::test_day_before_can_change_forecast`
- `tests/test_forecast.py::test_p_hat_range_and_keys`
- `tests/test_forecast.py::test_weekday_falls_back_to_m0`
- `tests/test_generate.py::test_build_matrix_rules`
- `tests/test_generate.py::test_load_dataset_and_planning_input`
- `tests/test_generate.py::test_reservations_and_day_truth`
- `tests/test_generate.py::test_stops`
- `tests/test_independence.py::test_no_routing_import_in_sources_regex`
- `tests/test_independence.py::test_regex_catches_known_forms`
- `tests/test_mobile.py::test_demo_pair`
- `tests/test_mobile.py::test_display_label_hides_data_tag_in_stop_names`
- `tests/test_routing_cw.py::test_deterministic_for_seed`
- `tests/test_routing_cw.py::test_direct_95_min_stop_unserved_random`
- `tests/test_routing_cw.py::test_fleet_insufficient`
- `tests/test_routing_cw.py::test_independent_validator`
- `tests/test_routing_cw.py::test_toy3_matches_expected`
- `tests/test_routing_cw.py::test_toy3_without_local_search_and_via_solve`
- `tests/test_routing_milp.py::test_independent_validator_zero_violations`
- `tests/test_routing_milp.py::test_max_vehicles_lossless_proof`
- `tests/test_routing_milp.py::test_other_backend_cbc`
- `tests/test_routing_milp.py::test_toy3_mutual_pool_one_vehicle`
- `tests/test_routing_milp.py::test_warm_start_hint_accepted`
- `tests/test_routing_milp.py::test_warm_start_same_stop_either_order`
- `tests/test_routing_setpart.py::test_enumeration_matches_brute_force`
- `tests/test_routing_setpart.py::test_matches_milp_optimum_on_synthetic_subinstances`
- `tests/test_routing_setpart.py::test_random_equals_exact_and_validates`
- `tests/test_routing_setpart.py::test_warm_start_is_upper_bound_and_never_beaten_upward`
- `tests/test_routing_tabu.py::test_tabu_deterministic_without_time_pressure`
- `tests/test_routing_tabu.py::test_tabu_escapes_cw_local_optimum_on_synthetic_subinstance`
- `tests/test_routing_tabu.py::test_tabu_requires_local_search`
- `tests/test_routing_tabu.py::test_tabu_search_keeps_every_chunk_and_never_raises_fleet_excess`
- `tests/test_routing_toy.py::test_demo_change_drops_stop_B`
- `tests/test_routing_toy.py::test_exact_matches_expected`
- `tests/test_trace.py::test_every_trace_item_points_to_something_real`
- `tests/test_trace.py::test_requirements_parse_with_semicolons_in_text`
- `tests/test_validator_cases.py::test_assignment_missing_reserved`
- `tests/test_validator_cases.py::test_assignment_seats_of_vehicle`
- `tests/test_validator_cases.py::test_assignment_to_declined`
- `tests/test_validator_cases.py::test_assignment_wrong`
- `tests/test_validator_cases.py::test_cli_exit_codes`
- `tests/test_validator_cases.py::test_codes_helper_and_catalogue`
- `tests/test_validator_cases.py::test_cost_mismatch_distance`
- `tests/test_validator_cases.py::test_dwell_per_stop`
- `tests/test_validator_cases.py::test_expected_plan_ok`
- `tests/test_validator_cases.py::test_n3_declared_unserved_ok`
- `tests/test_validator_cases.py::test_n3_flag_false_but_unserved_empty`
- `tests/test_validator_cases.py::test_over_served`
- `tests/test_validator_cases.py::test_partially_served_group`
- `tests/test_validator_cases.py::test_pooled_partners_allow_n1`
- `tests/test_validator_cases.py::test_random_plan_mutation_detected`
- `tests/test_validator_cases.py::test_random_simple_plans_ok`
- `tests/test_validator_cases.py::test_time_inconsistent_arrival`
- `tests/test_validator_cases.py::test_time_inconsistent_between_stops`
- `tests/test_validator_cases.py::test_vehicle_reused`
- `tests/test_validator_cases.py::test_vehicle_split_ok`
- `tests/test_validator_cases.py::test_waiting_allowed`
- `tests/test_validator_cases.py::test_walk_unserved_group_ignored`
