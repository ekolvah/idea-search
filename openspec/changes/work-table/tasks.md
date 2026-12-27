## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change work-table --planner Claude --implementer Claude` (tracking issue 15), войти в созданную рабочую
  копию; проверка: команда завершилась с кодом 0

## 1. RED

- [x] 1.1 Перенос без изменения поведения, до RED (§I, исключение для перемещения): `pages.py`, `run.PROGRAM` (решение 1). Отдельный коммит.
  Проверка: прежние тесты зелёные, `METHOD_SOURCE` прежний
- [x] 1.2 `rules/questions.yaml`: секция `works`; `rules/countries/us.yaml`: `chosen` (прежний код их не замечает); фикстура `project` убирает
  `chosen` из копии правил. `works.py` — заглушки с
  `NotImplementedError`, он записан в `run.PROGRAM`. Тесты из карты в `tests/test_works.py`. Проверка: `agent-process check_red` на новые случаи
  завершился с кодом 0; охранные, зелёные с начала, в него не идут
- [x] 1.3 Закоммитить RED с отметками группы

## 2. Этап 4

- [x] 2.1 `works.validated`, `decide.country`, `run.check`: проверка правил и кода выбранной отрасли (решение 2); проверка:
  `test_work_rules_are_validated`, `test_chosen_is_validated`, `test_chosen_code_must_be_listed`
- [x] 2.2 `decide.next_step`, `run.chosen_step`: подсказка о выбранной отрасли (решение 2); проверка: `test_status_names_the_chosen_industry`,
  `test_unusable_choice_is_visible`
- [x] 2.3 `works.py`: задания, форма ответа, вопрос о факте (решения 3, 4); проверка: `test_task_differs_only_by_industry`
- [x] 2.4 `run.works`: команда, сборщик, сопоставитель, доказательства, запись, сбои (решение 3); проверка: `test_one_pass_per_run`,
  `test_collection_needs_a_usable_industry`, `test_failed_pass_is_recorded`, `test_matched_work_is_one_row`, `test_equal_names_need_no_model`,
  `test_proven_fact_is_not_asked_again`, `test_quote_without_a_number_proves_nothing`. Цена прохода — в выводе и в `reasons`; сбой каждого из трёх
  агентов записан с ценой всего прохода
- [x] 2.5 Метка прохода и отпечаток шагов (решение 6); проверка: `test_changed_task_expires_its_pass`, `test_recollected_pass_expires_the_next`,
  `test_industry_answers_stay`, `test_work_method_edit_is_declared`
- [x] 2.6 Полнота и следующий шаг (решение 5); проверка: `test_completeness`, `test_enough_passes_stop`
- [x] 2.7 Таблица, происхождение столбцов, `decide.proofs`, сверка (решение 7); проверка: `test_every_named_work_is_in_the_table`,
  `test_empty_work_table_has_a_header`, `test_edited_work_answer_is_reported`, `test_work_column_needs_an_origin`
- [x] 2.8 `README.md` (таблица этапов, что в таблице работ, порядок, чего мера полноты не доказывает, файлы программы, подсказка `status`),
  `docs/28-agent-architecture.md` (этап 4 построен, раздел решения, строка о подсказке), `docs/README.md`, `CLAUDE.md`; проверка:
  `git grep -n "хотя .status. это\|пока предлагает открыть" -- README.md docs CLAUDE.md` ничего не находит
- [x] 2.9 Закоммитить группу с отметками

## 3. Verify

- [ ] 3.1 `/simplify` без аргумента, закоммитить правки
- [ ] 3.2 `openspec validate --strict --all`; проверка: код 0
- [ ] 3.3 `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`; проверка: код 0
- [ ] 3.4 `python run.py check`; проверка: код 0
- [ ] 3.5 На настоящих ответах, только чтение, без агентов: метки семи собранных отраслей прежние, `next_steps` с правилами ветки
  во временной копии называет 48411 и `python run.py works`

## 4. Deliver

- [ ] 4.1 `agent-process archive_change work-table`
- [ ] 4.2 `gh pr create --title "feat: work-table" --body-file <отчёт>`: ссылка на issue 15 без `Closes`, карта сценариев, что изменится в отборе,
  цена сбора, чего мера полноты не доказывает
- [ ] 4.3 `agent-process wait_for_pr <PR>`; замечания — не больше трёх кругов. Слияние включает `auto-merge.yml` после Approve

## Scenario → test map

| Сценарий | Тест |
| --- | --- |
| Country counts are shown | `test_status_counts_by_country` |
| Control industries fail | `test_bad_probe_stops_the_collection[control]` |
| Too many misses | `test_bad_probe_stops_the_collection[stop]` |
| Traps come first | `test_status_asks_for_traps` |
| Open industries are collected | `test_collected_open_industries_ask_to_open_more` |
| Table is complete | `test_complete_table_leaves_choice_to_human` |
| Chosen industry leads the status | `test_status_names_the_chosen_industry` |
| Chosen industry is not usable | `test_unusable_choice_is_visible` |
| Chosen industry is incomplete | `test_chosen_is_validated` |
| Chosen code is not in the list | `test_chosen_code_must_be_listed` |
| One pass per run | `test_one_pass_per_run` |
| Another country has no choice | `test_country_without_a_choice_is_skipped` |
| Industry cannot be worked on | `test_collection_needs_a_usable_industry` |
| Enough passes are made | `test_enough_passes_stop` |
| Pass fails | `test_failed_pass_is_recorded` |
| Two industries get the same task | `test_task_differs_only_by_industry` |
| Collector does not see known works, Work is named differently | `test_matched_work_is_one_row` |
| Names are equal | `test_equal_names_need_no_model` |
| One fact confirms the work, Nothing is proven, Table lists every named work | `test_every_named_work_is_in_the_table` |
| Quote has no number | `test_quote_without_a_number_proves_nothing` |
| Proven fact is not paid for twice | `test_proven_fact_is_not_asked_again` |
| Last pass brings little new, Last pass brings much new, Too few works to judge, Passes are over | `test_completeness` |
| Changed task expires its pass | `test_changed_task_expires_its_pass` |
| Changed first pass expires the next | `test_recollected_pass_expires_the_next` |
| Industry answers stay | `test_industry_answers_stay` |
| Undeclared edit of the work method | `test_work_method_edit_is_declared` |
| Nothing is collected yet | `test_empty_work_table_has_a_header` |
| Edited work answer | `test_edited_work_answer_is_reported` |
| Column without an origin | `test_work_column_needs_an_origin` |
| Work rules make no sense | `test_work_rules_are_validated` |
