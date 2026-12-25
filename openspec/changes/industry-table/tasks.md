## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change industry-table --planner Claude --implementer Claude` (tracking issue 6) и войти в созданную рабочую копию; проверка: команда завершилась с кодом 0

## 1. RED

- [x] 1.1 Перенести общие фикстуры и помощников из `tests/test_process.py` в `tests/conftest.py` без правки поведения; проверка: `python -m pytest -q` проходит
- [x] 1.2 Написать в `tests/test_table.py` тесты из карты в конце файла; команду `table` вызывать через `run.main(["table"])`; проверка: `agent-process check_red` со всеми их именами завершается с кодом 0
- [x] 1.3 Коммит RED с отметками группы 1

## 2. Правила и страна

- [x] 2.1 Разложить `rules/stage2.yaml` и `rules/stage3.yaml` по `rules/questions.yaml`, `rules/filters.yaml`, `rules/countries/us.yaml` (решения 2–4), числа и пояснения дословно, без `stop_after`, `too_many`, `max_unclear`; проверка: разбор новых файлов и `git show origin/main:rules/stage{2,3}.yaml` через `yaml.safe_load` даёт равные числа и равные тексты вопросов, указаний и форм ответа
- [x] 2.2 Читать и проверять правила при загрузке, список файлов брать из main и папки (решение 8); проверка: `test_filter_on_unknown_column_stops`, `test_country_without_loader_stops`, `test_proposed_country_file_stops_work`, `test_first_rules_in_a_pr_are_validated`, `test_broken_edit_of_existing_rules`, `test_incomplete_or_repeated_rule_stops`
- [x] 2.3 Ввести страну в ключ, пути, журнал и слова для агента, `data/*` перенести через `git mv` в `data/us/`, исходные файлы читать из `data/raw/us/`; проверка: `test_same_code_in_two_countries`, `test_new_country_keeps_old_answers`
- [x] 2.4 Коммит с отметками группы 2

## 3. Метка ответа и способ

- [x] 3.1 Собрать метку из перечисленных причин (решение 6); проверка: `test_changed_wording_expires_only_its_question`, `test_changed_explanation_keeps_answers`, `test_new_question_adds_only_its_cells`
- [x] 3.2 Ввести `METHOD_VERSION` и `METHOD_SOURCE`; хеш похож на ключ, поэтому строка несёт `# pragma: allowlist secret`; проверка: `pre-commit run detect-secrets --hook-stage manual --files run.py`, `test_method_source_is_declared`, `test_undeclared_method_edit_is_named`, `test_new_method_version_expires_answers`
- [x] 3.3 Коммит с отметками группы 3

## 4. Таблица и очередь

- [x] 4.1 Заменить `decide.stage2` и `decide.stage3` таблицей с фильтрами (решения 4, 5); проверка: тесты карты для `Every industry has a row`, `Missing answer is visible`, `Thresholds are filters`
- [x] 4.2 Писать `industries.csv`, `answers.csv`, `columns.csv` командой `table` и при любом выходе из `collect` (решение 5), функцию записи CSV переименовать; проверка: `test_interrupted_collection_updates_table`, `test_column_without_origin_stops`, `test_answer_carries_proof_and_date`, `test_table_edited_by_hand`
- [x] 4.3 Очередь по `open` вместо `shortlist` и точек остановки (решение 7); проверка: `test_closed_industries_are_not_collected`, `test_failing_industry_opens_last`, `test_first_open_industries_match_the_probe`, `test_collected_industry_outlives_new_order`
- [x] 4.4 `status` и `control` по странам; проверка: `test_status_counts_by_country`, `test_failed_control_asks_to_fix_method`, `test_collected_open_industries_ask_for_human_check`, `test_complete_table_leaves_choice_to_human`
- [x] 4.5 Удалить три файла `results/`, `evidence/ledger.txt` и 21 старый ответ (решение 9); проверка: `git ls-files results evidence` пуст, `python run.py check` завершается с кодом 0 и печатает «ещё не действует»
- [x] 4.6 Поправить в `tests/test_process.py` тесты под новые имена, убрать тесты точек остановки и порога в карточке, но проверку числа `unclear` из `test_unreadable_sites_are_not_an_empty_market` оставить; проверка: `python -m pytest -q` проходит, каждый удалённый тест назван в описании PR с причиной
- [x] 4.7 Коммит с отметками группы 4

## 5. Документы

- [ ] 5.1 Записать новую концепцию и команды в `README.md`, `CLAUDE.md`, `docs/README.md`, `docs/28-agent-architecture.md`, а в `docs/26-idea-search-process.md` дописать только датированное «Обновление» (таблица там — исходный замысел); проверка: `git grep -nE "stage[23]|точк[аи] остановки" -- README.md CLAUDE.md` пуст, в `docs/` — только в записях о прошлых решениях
- [ ] 5.2 Коммит с отметками группы 5

## 6. Verify

- [ ] 6.1 Запустить `/simplify` и закоммитить правки
- [ ] 6.2 Запустить `openspec validate --strict --all` и `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`; проверка: оба завершились с кодом 0

## 7. Deliver

- [ ] 7.1 `agent-process archive_change industry-table`, затем `gh pr create --title "feat: industry-table" --body-file <report>`: что изменится в отборе, что удаляется, карта тестов; проверка: PR открыт
- [ ] 7.2 `gh pr merge <PR> --auto --squash`, затем `agent-process wait_for_pr <PR>`; проверка: проверки завершились, открытых P0/P1 нет, PR ждёт Approve человека

## Scenario → test map

Все тесты — в `tests/test_table.py`.

| Сценарий | Тест |
| --- | --- |
| Industry that fails a filter stays | `test_failing_industry_stays_in_table` |
| Control industry is marked | `test_control_industry_is_marked` |
| Same code in two countries | `test_same_code_in_two_countries` |
| Partly collected table | `test_partly_collected_table` |
| Product list hit the limit | `test_product_list_at_limit_is_marked` |
| Changed filter needs no collection | `test_changed_filter_needs_no_collection` |
| Unproven shortage is not a no | `test_unproven_shortage_is_unknown` |
| Only proven answer drops | `test_only_proven_answer_drops` |
| Uncollected answer leaves the filter open | `test_uncollected_answer_leaves_filter_unknown` |
| Column without an origin | `test_column_without_origin_stops` |
| Answer carries its proof and date | `test_answer_carries_proof_and_date` |
| Table edited by hand | `test_table_edited_by_hand` |
| Interrupted collection | `test_interrupted_collection_updates_table` |
| Closed industries are not collected | `test_closed_industries_are_not_collected` |
| Industry failing a statistic filter can be opened | `test_failing_industry_opens_last`, `test_first_open_industries_match_the_probe` |
| Collected industry outlives a new order | `test_collected_industry_outlives_new_order` |
| Changed wording expires the answer | `test_changed_wording_expires_only_its_question` |
| Changed explanation keeps the answer | `test_changed_explanation_keeps_answers` |
| New question adds only its own cells | `test_new_question_adds_only_its_cells` |
| New country keeps the old one | `test_new_country_keeps_old_answers` |
| Undeclared method edit | `test_method_source_is_declared`, `test_undeclared_method_edit_is_named` |
| New method version expires answers | `test_new_method_version_expires_answers` |
| Filter on an unknown column | `test_filter_on_unknown_column_stops` |
| Country without a loader | `test_country_without_loader_stops` |
| Incomplete or repeated rule | `test_incomplete_or_repeated_rule_stops` |
| Proposed country file stops work | `test_proposed_country_file_stops_work` |
| First rules in a PR | `test_first_rules_in_a_pr_are_validated` |
| Broken edit of an existing rules file | `test_broken_edit_of_existing_rules` |
| Country counts are shown | `test_status_counts_by_country` |
| Control industries fail | `test_failed_control_asks_to_fix_method` |
| Open industries are collected | `test_collected_open_industries_ask_for_human_check` |
| Table is complete | `test_complete_table_leaves_choice_to_human` |
