## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change work-stops --planner Claude --implementer Claude` (tracking issue 40), войти в созданную рабочую
  копию; проверка: команда завершилась с кодом 0

## 1. RED

- [ ] 1.1 Перенос без изменения поведения, до RED (§I, исключение для перемещения): `agents.py`, `run.PROGRAM`, `run.check`, подмены запуска в
  `tests/test_process.py` (решение 7). `test_changed_step_changes_method` меняет строку `structured_output`, она переезжает: случай оставить и
  направить на `agents.py`. Отдельный коммит. Проверка: прежние тесты зелёные, `METHOD_SOURCE` прежний
- [ ] 1.2 `rules/questions.yaml`: секции `stops` и `against`, текст из решения 2, номера критериев из
  комментариев — в поля `criteria` и `meaning`; `rules/countries/us.yaml`: `chosen.new_allowed`; `stops.py` — заглушки с
  `NotImplementedError`, он записан в `run.PROGRAM`. Помощники `Crew`, `hire`, `chosen`, `collected`, `edit` переезжают из `tests/test_works.py` в
  `tests/conftest.py`, ответы на стопы дают прежние `answering` и `fake_agent`. Тесты из карты в `tests/test_stops.py` и `tests/test_works.py`. Проверка:
  `agent-process check_red` на новые случаи завершился с кодом 0; охранные, зелёные с начала, в него не идут
- [ ] 1.3 Закоммитить RED с отметками группы

## 2. Этап 5

- [ ] 2.1 `works.progress`, `works.next_pass`, `works.next_step`, `works.validated`: свой предел отрасли (решение 6); проверка: `test_accepted_list`,
  `test_accepted_limit_is_validated`, `test_completeness`
- [ ] 2.2 Общая проверка вопросов о работе из `works.validated`, `stops.validated` и `run.rules` (решение 2); проверка:
  `test_stop_rules_are_validated`, прежние проверки правил этапа 4
- [ ] 2.3 `stops.outcome`, `stops.queue` (решения 4, 5); проверка: `test_outcome`, `test_queue_order`
- [ ] 2.4 Общие проверки страны из `collect_works`, `stops.left`, `run.fill` общий для двух этапов, `run.collect_stops`, `run.current_stops`, команда в `main` и в справке: сбор, запись, сбои, цена (решения 1, 3, 4); проверка:
  `test_question_differs_only_by_work`, `test_requested_number_is_collected`, `test_unconfirmed_work_is_not_asked`,
  `test_stops_need_enough_works`, `test_stops_need_a_usable_industry`, `test_stops_skip_a_country_without_choice`, `test_failed_stop_is_recorded`, `test_stopped_work_is_not_asked_again`,
  `test_changed_stop_expires_only_its_answers`, прежние тесты сбора
- [ ] 2.5 Общие функции столбцов ответа в `works.py`, столбцы, происхождение, `next_steps`, `reasons`, `check_evidence` (решения 3, 5); проверка: `test_every_confirmed_work_has_an_outcome`,
  `test_argument_does_not_change_the_outcome`, `test_status_leads_through_the_stops`, `test_edited_stop_answer_is_reported`,
  `test_stop_answers_are_in_the_bill`
- [ ] 2.6 Документы: `README.md` (этап 5, команда, файлы, столбцы), `CLAUDE.md` (стопы 9, 22, 30, 45; список принят; «сам приводит клиентов»
  проверяем на этапе 5), `docs/README.md`, `docs/13-selection-criteria.md` (какие стопы спрашивает программа), `docs/28-agent-architecture.md`
  (статус, раздел решения); проверка: `git grep -n "проверяем на этапе 4\|стоп на этапе 4\|5–6 — нет" -- README.md docs CLAUDE.md` ничего не находит
- [ ] 2.7 Закоммитить группу с отметками

## 3. Verify

- [ ] 3.1 `/simplify` без аргумента, закоммитить правки
- [ ] 3.2 `openspec validate --strict --all`; проверка: код 0
- [ ] 3.3 `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`; проверка: код 0
- [ ] 3.4 `python run.py check`; проверка: код 0
- [ ] 3.5 На настоящих ответах, только чтение, без агентов: метки отраслей и трёх проходов прежние, `next_steps` с правилами ветки во временной
  копии говорит, что список принял человек, и называет `python run.py stops` 80 стопов и до 60 доводов

## 4. Deliver

- [ ] 4.1 `agent-process archive_change work-stops`
- [ ] 4.2 `gh pr create --title "feat: work-stops" --body-file <отчёт>`: ссылка на issue 40 без `Closes`, карта сценариев, что изменится в отборе,
  цена сбора
- [ ] 4.3 `agent-process wait_for_pr <PR>`; замечания — не больше трёх кругов. Слияние включает `auto-merge.yml` после Approve

## Scenario → test map

| Сценарий | Тест |
| --- | --- |
| Works get the same question | `test_question_differs_only_by_work` |
| Unconfirmed work is not asked | `test_unconfirmed_work_is_not_asked` |
| Work list is not enough yet | `test_stops_need_enough_works` |
| Industry cannot be worked on | `test_stops_need_a_usable_industry` |
| Another country has no choice | `test_stops_skip_a_country_without_choice` |
| Requested number is collected | `test_requested_number_is_collected` |
| Stop answer fails | `test_failed_stop_is_recorded` |
| Proven no stops the work | `test_outcome`, `test_stopped_work_is_not_asked_again` |
| Unknown does not stop the work | `test_outcome`, `test_queue_order` |
| Arguments come after the stops | `test_queue_order` |
| Argument does not change the outcome | `test_argument_does_not_change_the_outcome` |
| Every confirmed work has an outcome | `test_every_confirmed_work_has_an_outcome` |
| Status leads through the stops, All answers are collected | `test_status_leads_through_the_stops` |
| Stop answers are in the bill | `test_stop_answers_are_in_the_bill` |
| Changed stop expires only its answers | `test_changed_stop_expires_only_its_answers` |
| Edited stop answer | `test_edited_stop_answer_is_reported` |
| Stop rules make no sense | `test_stop_rules_are_validated` |
| Last pass brings little new, Last pass brings much new, Too few works to judge, Passes are over | `test_completeness`, `test_status_leads_through_the_stops` |
| Human accepts the list, Share is above the accepted limit | `test_accepted_list`, `test_status_leads_through_the_stops` |
| Accepted limit is invalid | `test_accepted_limit_is_validated` |
