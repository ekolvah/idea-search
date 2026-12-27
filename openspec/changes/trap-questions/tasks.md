## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change trap-questions --planner Claude --implementer Claude` (tracking issue 31), войти в
  созданную рабочую копию и, если PR 30 ещё не слит, влить `origin/count-quote-misses-apart`; проверка: обе команды завершились с кодом 0

## 1. RED

- [x] 1.1 Перенос без изменения поведения, до RED (§I, исключение для перемещения): `loaders.py` — `Stop`, `official_codes` … `not_covered`,
  `Loader`, `US_FILES`, `LOADERS`; `run.PROGRAM` — единственный список файлов программы для `proposed` и `check`; `tests/conftest.py` копирует и
  сливает файлы по нему (решение 6). Отдельный коммит. Проверка: прежние тесты зелёные
- [x] 1.2 `rules/questions.yaml`: поля `traps` и `traps_allowed` (лишнее поле прежний код не замечает); в тестовых правилах `traps` 0.
  `tests/test_traps.py`: тесты из карты сценариев. В `tests/test_table.py` тесты приёмки ждут предупреждения вместо остановки. Проверка:
  `agent-process check_red` на новые и изменённые случаи завершился с кодом 0; охранные, зелёные с начала
  (`test_answer_version_is_unchanged`, `test_every_program_file_is_listed`, прежние случаи параметров), в него не идут
- [x] 1.3 Закоммитить RED с отметками группы

## 2. Ловушки

- [x] 2.1 `rules/questions.yaml` и `decide.py`: `traps` 60, `traps_allowed` 1 с «почему», проверка при чтении; «почему» у
  `misses_allowed` и `facts_per_miss` говорит о предупреждении (решение 3); проверка: `test_trap_settings_are_validated`
- [x] 2.2 `decide.trap_pairs`: отбор и порядок пар; карточки отраслей вне списка не берутся (решение 1); проверка: `test_trap_pairs`,
  `test_industry_outside_the_list_is_skipped`
- [x] 2.3 `run.judging`, `run.trap_version`, `TRAPS_VERSION`; заданная ловушка об отрасли вне списка не считается (решение 4); проверка:
  `test_answer_version_is_unchanged`, `test_changed_judge_expires_traps`, `test_industry_outside_the_list_is_skipped`
- [x] 2.4 `run.traps`: вопросы обоим судьям, запись после каждой ловушки, сбои, продолжение; цена в `reasons` (решения 2, 4); проверка: `tests/test_traps.py`
- [x] 2.5 `run.check`: отпечаток `traps.json` (решение 4); проверка: `test_edited_trap_record_is_reported`
- [x] 2.6 `decide.trial`, `broken`, `measured`, `next_step`: приёмка и порядок шагов (решение 5); проверка: `tests/test_table.py`,
  `test_status_asks_for_traps`
- [x] 2.7 `README.md`: команда в таблице этапов, порядок сбора, что записано; `docs/28-agent-architecture.md`: раздел «Решение 2026-12-27:
  ловушки» — зачем, чего не доказывают; проверка: `git grep -n "run.py traps" -- README.md docs run.py` находит все три места
- [x] 2.8 Закоммитить группу с отметками

## 3. Verify

- [ ] 3.1 `/simplify` без аргумента, закоммитить правки
- [ ] 3.2 `openspec validate --strict --all`; проверка: код 0
- [ ] 3.3 `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`; проверка: код 0
- [ ] 3.4 `python run.py check`; проверка: код 0
- [ ] 3.5 На ответах пробы (`evidence/` из PR 27, только чтение, агентов не запускать): 86 сервисов, первые 60 пар — разные сервисы, метки
  собранных ответов прежние, `run.next_steps` с правилами ветки во временной копии предлагает `python run.py traps`

## 4. Deliver

- [ ] 4.1 `agent-process archive_change trap-questions`
- [ ] 4.2 `gh pr create --title "feat: trap-questions" --body-file <отчёт>`: ссылка на issue без `Closes`, карта сценариев, что изменится в
  отборе, что перестаёт доказываться, порядок слияния 27 → 30 → этот, кто и когда запускает ловушки
- [ ] 4.3 `agent-process wait_for_pr <PR>`; замечания — не больше трёх кругов. Слияние включает `auto-merge.yml` после Approve

## Scenario → test map

| Сценарий | Тест |
| --- | --- |
| Trap settings make no sense, Traps are switched off | `test_trap_settings_are_validated`; выключенные — ещё все тесты с `traps` 0 |
| Trap asks about a distant industry | `test_trap_pairs`, `test_traps_ask_both_judges_blind` |
| Each service is asked once first | `test_trap_pairs` |
| Traps are passed | `test_passed_traps_open_the_rest` |
| Traps are failed | `test_failed_traps_stop_the_collection` |
| One judge believes | `test_one_believing_judge_is_only_counted` |
| Interrupted run continues | `test_interrupted_traps_continue` |
| Unreadable page or failed judge | `test_unreadable_page_takes_the_next_trap`, `test_failed_judge_is_recorded`, `test_lost_network_stops_traps` |
| Not enough traps | `test_not_enough_traps`: оба совета, и PR по совету правда открывает новые отрасли |
| Changed judge expires the traps, Changed pair selection expires only the traps | `test_changed_judge_expires_traps` |
| Industry left the list | `test_industry_outside_the_list_is_skipped` |
| Recollected cards keep the traps | `test_recollected_cards_keep_traps` |
| Edited trap record | `test_edited_trap_record_is_reported` |
| Large open number waits for the probe | `test_probe_opens_the_rest`, `test_passed_traps_open_the_rest` |
| Changed method returns to the probe | `test_probe_opens_the_rest` |
| Misses above the limit warn, Single miss does not stop, Agreement without a valid quote does not stop | `test_probe_is_accepted_by_misses` |
| Miss in a proven stop, Control industries stop the collection | `test_bad_probe_stops_the_collection` |
| Limit is crossed after the probe | `test_limit_crossed_after_the_probe` |
| One country does not stop another | `test_bad_country_does_not_stop_another` |
| Traps come first | `test_status_asks_for_traps` |
| Too many misses | `test_bad_probe_stops_the_collection[stop]` |
| Country counts are shown | `test_status_counts_by_country` |
| Control industries fail | `test_bad_probe_stops_the_collection[control]` |
| Open industries are collected | `test_collected_open_industries_ask_to_open_more` |
| Table is complete | `test_complete_table_leaves_choice_to_human`, `test_status_asks_for_traps` (ловушки не пройдены) |
