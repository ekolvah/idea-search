## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change country-sources --planner Claude --implementer Claude` (tracking issue 10) и войти в созданную рабочую копию; проверка: команда завершилась с кодом 0

## 1. RED

- [ ] 1.1 Написать в `tests/test_table.py` тесты, помеченные в карте «новый»; `test_country_sources_are_validated` — отдельный тест со случаями: нет поля у файла списка, повтор имени, неизвестное имя, пропущенный файл, нет `search_sites`; правила в нём менять через yaml и записывать `list_files` целиком, чтобы до кода падала проверка ответа программы, а не замена текста; сеть подменять через `run.urllib.request.urlopen`, как в `tests/test_process.py`; проверка: `agent-process check_red` с именами новых тестов завершается с кодом 0
- [ ] 1.2 Коммит RED с отметками группы 1

## 2. Файлы списка отраслей

- [ ] 2.1 Перенести `next_step` и `enough` в `decide.py` без смены поведения (решение 7); проверка: `python -m pytest -q tests/test_table.py tests/test_process.py`
- [ ] 2.2 Перенести адреса из `run.py` в `list_files` файла `rules/countries/us.yaml`, `Loader.files` сделать перечнем имён, из `origins` убрать наборы и годы (решение 1); проверка: адреса в правилах посимвольно равны адресам в `data/us/sources.json`
- [ ] 2.3 Проверять поля `list_files`, повторы и совпадение имён с загрузчиком (решение 1); проверка: `test_country_sources_are_validated`, `test_incomplete_or_repeated_rule_stops`, `test_country_without_loader_stops`
- [ ] 2.4 Останавливать расчёт при смене адреса и показывать эту остановку в `status` (решение 3); проверка: `test_changed_address_stops_until_load`
- [ ] 2.5 Брать файл с диска только по записи, а в фикстуре `project` и помощнике `second_country` класть `sources.json` (решение 3); проверка: `test_changed_address_is_downloaded_again`, `test_file_without_matching_record_is_downloaded`, затем `python -m pytest -q`: старые тесты не ходят в сеть
- [ ] 2.6 Писать `sources.json` последним, на пустой список отвечать `Stop` (решение 3); проверка: `test_failed_load_keeps_the_calculation_stopped`
- [ ] 2.7 Отвязать `test_first_open_industries_match_the_probe` от сверки адресов и добавить `test_proposed_address_waits_for_main` (решение 3; до кода он зелёный, поэтому в RED не входит); проверка: оба теста проходят, первый — и при временно изменённом `url` в `rules/countries/us.yaml`
- [ ] 2.8 Не считать нарушением правила `main`, которые новый код ещё не читает (решение 6); проверка: `test_new_code_meets_old_rules`, `test_broken_rules_of_main_are_a_problem`, `python run.py check` завершается с кодом 0
- [ ] 2.9 Коммит с отметками группы 2

## 3. Сайты поиска

- [ ] 3.1 Перенести `sources` в `search_sites` страны, читать его по стране строки, обновить `METHOD_SOURCE` без смены `METHOD_VERSION` (решение 2), убрать случай `sourceforge.net/software` из `test_changed_model_or_limit_makes_answers_stale`: его заменяет `test_changed_search_sites_expire_one_country`; проверка: `value` и `why` после `yaml.safe_load` равны прежним из `git show origin/main:rules/questions.yaml`; `test_changed_search_sites_expire_one_country`, `test_agent_gets_the_sites_of_its_country`, `test_method_source_is_declared`
- [ ] 3.2 Назвать разделы страны в `results/columns.csv`, в том числе у `capable_firms`, `complete` и `change` (решение 4); проверка: `test_origin_leads_to_the_country_sources`
- [ ] 3.3 Коммит с отметками группы 3

## 4. Документы

- [ ] 4.1 Поправить `README.md` и `docs/28-agent-architecture.md` (решение 5); проверка: `git grep -n "список источников" -- README.md` пуст, ссылка из раздела «Источники» открывает `rules/countries/us.yaml`
- [ ] 4.2 Коммит с отметками группы 4

## 5. Verify

- [ ] 5.1 Запустить `/simplify` и закоммитить его правки; проверка: `git status --short` пуст
- [ ] 5.2 Запустить `openspec validate --strict --all` и `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`, тесты входят во вторую команду, затем `python run.py check`; проверка: все три завершились с кодом 0

## 6. Deliver

- [ ] 6.1 `agent-process archive_change country-sources`, затем `gh pr create --title "feat: country-sources" --body-file <report>`; в отчёте — issue простой ссылкой, карта сценариев, что изменится в отборе (ничего) и что после слияния нужен PR с пересчитанным `results/columns.csv`; проверка: PR открыт
- [ ] 6.2 `gh pr merge <PR> --auto --squash`, затем `agent-process wait_for_pr <PR>`; проверка: проверки зелёные, открытых P0/P1 нет, PR ждёт Approve человека

## Scenario → test map

| Сценарий | Тест |
| --- | --- |
| Changed address stops the calculation | `test_changed_address_stops_until_load` (новый) |
| Changed address is downloaded again | `test_changed_address_is_downloaded_again` (новый) |
| File without a matching record is downloaded again | `test_file_without_matching_record_is_downloaded` (новый) |
| Failed load keeps the calculation stopped | `test_failed_load_keeps_the_calculation_stopped` (новый) |
| Proposed address waits for main | `test_proposed_address_waits_for_main` (задача 2.7) |
| Changed search sites expire one country | `test_changed_search_sites_expire_one_country` (новый), `test_agent_gets_the_sites_of_its_country` (новый) |
| List files do not match the loader | `test_country_sources_are_validated` (новый) |
| New code meets the old rules | `test_new_code_meets_old_rules` (новый) |
| Broken rules of main | `test_broken_rules_of_main_are_a_problem` (задача 2.8, до кода зелёный) |
| Origin leads to the country's sources | `test_origin_leads_to_the_country_sources` (новый) |
| Changed wording expires the answer | `test_changed_wording_expires_only_its_question` |
| Changed explanation keeps the answer | `test_changed_explanation_keeps_answers` |
| New question adds only its own cells | `test_new_question_adds_only_its_cells` |
| New country keeps the old one | `test_new_country_keeps_old_answers` |
| Filter on an unknown column | `test_filter_on_unknown_column_stops` |
| Country without a loader | `test_country_without_loader_stops` |
| Incomplete or repeated rule | `test_incomplete_or_repeated_rule_stops`, `test_country_sources_are_validated` (новый) |
| Column without an origin | `test_column_without_origin_stops` |
| Answer carries its proof and date | `test_answer_carries_proof_and_date` |
