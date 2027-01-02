## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change added-industry --planner Claude --implementer Claude` (tracking issue 42), войти в созданную
  рабочую копию; проверка: команда завершилась с кодом 0

## 1. RED

- [x] 1.1 `tests/conftest.py`: фикстура `project` убирает `added` из копии правил, помощник `add` вписывает отрасль. Тесты из карты в
  `tests/test_added.py`; поддельный агент в `tests/test_traps.py` узнаёт код из букв. Проверка: `agent-process check_red` на новые случаи завершился с кодом 0; охранные, зелёные с начала, в него не идут
- [x] 1.2 Закоммитить RED с отметками группы

## 2. Вписанная отрасль

- [x] 2.1 `decide.country`, `run.check_chosen`: проверка раздела и кода выбранной (решение 1); проверка: `test_added_is_validated`,
  `test_chosen_code_may_be_added`
- [x] 2.2 `decide.placed`, `decide.added`, `run.universe`, `decide.table`, `decide.columns`, `decide.OWN_COLUMNS`: строка, пометка, происхождение (решения 1, 2, 5);
  проверка: `test_added_industry_is_marked`, `test_origin_names_the_added`, `test_mark_column_is_taken`, `test_agent_sees_there_is_no_code`, `test_collected_answers_stay`
- [x] 2.3 `decide.trial`, `decide.opened`, `decide.next_step`: открытие после приёмки, число в состоянии (решение 3); проверка:
  `test_added_industry_waits_for_the_method`
- [x] 2.4 `run.new_traps`: вписанная не участвует в ловушках (решение 3); проверка: `test_added_industry_makes_no_traps`
- [x] 2.5 `decide.unusable`: какие фильтры нужны (решение 4); проверка: `test_added_choice_leads_to_works`, `test_added_choice_needs_page_filters`
- [x] 2.6 `rules/countries/us.yaml`: `added` и `chosen`; `rules/filters.yaml`: комментарий об исключении; проверка: `python run.py check`, код 0
- [x] 2.7 `README.md`, `CLAUDE.md`, `docs/10-business-principles.md` (раздел 8), `docs/28-agent-architecture.md`; проверка:
  `git grep -n "48411" -- README.md CLAUDE.md docs` не называет её отраслью, которую доводят сейчас
- [x] 2.8 Закоммитить группу с отметками

## 3. Verify

- [x] 3.1 Пропущено: `/simplify` с четырьмя субагентами не запускался, правка мала. Diff просмотрел сам исполнитель, правок после просмотра нет
- [x] 3.2 `openspec validate --strict --all`; проверка: код 0
- [x] 3.3 `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`; проверка: код 0
- [x] 3.4 На настоящих ответах, только чтение, без агентов: метки собранных ответов прежние, состояние с правилами ветки во временной копии
  называет `python run.py collect`, открыты прежние отрасли и `AGENTS`

## 4. Deliver

- [x] 4.1 `agent-process archive_change added-industry`
- [ ] 4.2 `gh pr create --title "feat: added-industry" --body-file <отчёт>`: ссылка на issue без `Closes`, карта сценариев, что изменится в
  отборе, конфликты с PR 41 и то, что его `new_allowed: 34` к `AGENTS` не переходит
- [ ] 4.3 `agent-process wait_for_pr <PR>`; замечания — не больше трёх кругов. Слияние включает `auto-merge.yml` после Approve

## Scenario → test map

| Сценарий | Тест |
| --- | --- |
| Added industry is incomplete | `test_added_is_validated` |
| Added code is wrong | `test_added_is_validated` |
| Added industry keeps the collected answers | `test_collected_answers_stay`, `test_agent_sees_there_is_no_code` |
| Mark column is taken | `test_mark_column_is_taken` |
| Added industry makes no traps | `test_added_industry_makes_no_traps` |
| Added industry waits for the method | `test_added_industry_waits_for_the_method` |
| Added industry leads the status | `test_added_choice_leads_to_works` |
| Added industry is marked | `test_added_industry_is_marked` |
| Origin names the added industries | `test_origin_names_the_added` |
| Added industry fails a page filter | `test_added_choice_needs_page_filters` |
| Chosen code is not in the list | `test_chosen_code_must_be_listed`, `test_chosen_code_may_be_added` |
| Closed industries are not collected | `test_closed_industries_are_not_collected` |
| Industry failing a statistic filter can be opened | `test_failing_industry_opens_last` |
| Collected industry outlives a new order | `test_collected_industry_outlives_new_order` |
| Country counts are shown | `test_status_counts_by_country` |
| Control industries fail | `test_bad_probe_stops_the_collection[control]` |
| Too many misses | `test_bad_probe_stops_the_collection[stop]` |
| Traps come first | `test_status_asks_for_traps` |
| Open industries are collected | `test_collected_open_industries_ask_to_open_more` |
| Chosen industry leads the status | `test_status_names_the_chosen_industry` |
| Chosen industry is not usable | `test_unusable_choice_is_visible` |
| Table is complete | `test_complete_table_leaves_choice_to_human` |
| Chosen industry is incomplete | `test_chosen_is_validated` |
| Industry that fails a filter stays | `test_failing_industry_stays_in_table` |
| Control industry is marked | `test_control_industry_is_marked` |
| Same code in two countries | `test_same_code_in_two_countries` |
| Column without an origin | `test_column_without_origin_stops` |
| Answer carries its proof and date | `test_answer_carries_proof_and_date` |
| Origin leads to the country's sources | `test_origin_leads_to_the_country_sources` |
| One pass per run | `test_one_pass_per_run` |
| Industry cannot be worked on | `test_collection_needs_a_usable_industry` |
| Another country has no choice | `test_country_without_a_choice_is_skipped` |
| Enough passes are made | `test_enough_passes_stop` |
| Pass fails | `test_failed_pass_is_recorded` |
| Trap asks about a distant industry | `test_trap_pairs`, `test_traps_ask_both_judges_blind` |
| Each service is asked once first | `test_trap_pairs` |
| Traps are passed | `test_passed_traps_open_the_rest` |
| Traps are failed | `test_failed_traps_stop_the_collection` |
| One judge believes | `test_one_believing_judge_is_only_counted` |
| Interrupted run continues | `test_interrupted_traps_continue` |
| Unreadable page or failed judge | `test_unreadable_page_takes_the_next_trap`, `test_failed_judge_is_recorded`, `test_lost_network_stops_traps` |
| Not enough traps | `test_not_enough_traps`: оба совета, и PR по совету правда открывает новые отрасли |
| Industry left the list | `test_industry_outside_the_list_is_skipped` |
| Recollected cards keep the traps | `test_recollected_cards_keep_traps` |
| Edited trap record | `test_edited_trap_record_is_reported` |
| Changed judge expires the traps | `test_changed_judge_expires_traps` |
| Changed pair selection expires only the traps | `test_changed_judge_expires_traps[pairs]` |
