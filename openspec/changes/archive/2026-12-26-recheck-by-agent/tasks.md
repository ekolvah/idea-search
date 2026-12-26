## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change recheck-by-agent --planner Claude --implementer Claude` (tracking issue 11) и войти
  в созданную рабочую копию; проверка: команда завершилась с кодом 0
- [x] 0.2 Убедиться, что PR 23 (`results/columns.csv`) слит, иначе остановиться и сказать человеку; проверка:
  `gh pr view 23 --json state` печатает `MERGED`
- [x] 0.3 Убедиться, что в `origin/main` нет папки `evidence/` (иначе остановиться и спросить человека: ответы устареют), и
  посмотреть, слит ли `fix-license-filter`; проверка: `git ls-tree origin/main evidence/` ничего не печатает

## 1. RED

- [x] 1.1 `tests/conftest.py`: `fake_agent` отличает сверяющего по модели и умеет ответить за него отдельно; `control_pass: 0` ставит
  фикстура `project` сразу после копирования `rules/`, `counted` его наследует, `finished(control=…)` меняет 0 на своё число: иначе досрочная остановка по контрольным отраслям сорвёт
  тесты о другом (на копии репозитория упали 11). Ожидания этих тестов не менять:
  `test_instructions_for_questions_do_not_touch_cards`, `test_new_instructions_in_pr_are_not_a_violation`,
  `test_full_run_is_recomputed`, `test_failure_leaves_cell_empty_and_goes_on`, `test_success_resets_the_row_of_failures`,
  `test_failed_cell_does_not_push_back_the_whole_industry`, `test_interrupted_collection_updates_table`,
  `test_agent_gets_the_sites_of_its_country`, `test_changed_search_sites_expire_one_country`; проверка: `python -m pytest` проходит до новых тестов
- [x] 1.2 Написать новые и изменить названные в карте тесты; `test_facts_for_human_check` и
  `test_every_proven_stop_is_for_the_human` удалить; вызовы `run.verify` и `decide.cell` в прежних тестах перевести на новые
  функции; проверка: `agent-process check_red <новые и изменённые тесты>` завершился с кодом 0
- [x] 1.3 Закоммитить RED с отметками группы

## 2. Сверка ответа вторым агентом

- [x] 2.1 `rules/questions.yaml` и `decide.VALUES`: `recheck_model` со словами «почему»; остановка, если модель та же, что у
  сборщика (решение 6); проверка: `test_incomplete_or_repeated_rule_stops`
- [x] 2.2 `run.py`: разделить `verify` на чтение страницы и `judge` с повтором, проверкой цитаты и ценой; `prove` получает пару
  моделей и после согласия проверяющего спрашивает сверяющего о том же тексте (решение 1); проверка:
  `test_verifier_does_not_see_collected_answer`, `test_one_slip_of_verifier_does_not_lose_the_card`
- [x] 2.3 `decide.outcome` вместо `decide.cell`; из неё берут ответ `prove` и `check_evidence`, причину — `reason`; `proofs`
  перенести в `decide.py`; `reasons` включает цену сверки (решения 2, 8); проверка: `test_rechecker_decides_the_cell`,
  `test_uncounted_product_is_not_checked_further`, `test_answer_without_rechecker_consent_is_reported`
- [x] 2.4 Модель сверяющего — в `run.version`, новые шаги — в `METHOD_STEPS`, `METHOD_VERSION = 2`, новый `METHOD_SOURCE`
  (решение 7); проверка: `test_changed_model_or_limit_makes_answers_stale`, `test_method_source_is_declared`
- [x] 2.5 Закоммитить группу с отметками

## 3. Приёмка пробы программой

- [x] 3.1 `rules/questions.yaml` и `decide.VALUES`: `human_check` заменить на `misses_allowed`, `facts_per_miss` и
  `stop_misses_allowed`, добавить `probe`; границы чисел и число контрольных отраслей проверить при чтении; в
  `rules/countries/us.yaml` переписать «почему» у `open` (решения 3, 4); проверка:
  `test_incomplete_or_repeated_rule_stops`, `test_changed_explanation_keeps_answers`
- [x] 3.2 `decide.trial` по `decide.outcome` и `decide.enough`; список отсеивающих ответов перенести из `proof_rows` в `decide.py`;
  выделить из `next_steps` подготовку строк, полных отраслей и итога `trial` (решения 3, 4, 8); проверка:
  `test_probe_is_accepted_by_misses`
- [x] 3.3 `opened` берёт число открытых из `trial`; `unfilled` отдаёт клетки в порядке сбора без остановленных стран; `collect`
  берёт из неё по одной клетке и держит ответы в памяти; после последней клетки, если способ негоден и продолжать негде, —
  `Stop`; иначе печатается следующий шаг (решение 4); проверка: `python -m pytest`, в том числе `test_probe_opens_the_rest`, `test_bad_probe_stops_the_collection`,
  `test_limit_crossed_after_the_probe`, `test_bad_country_does_not_stop_another`, и ни один из тестов, названных в 1.1, не изменён
- [x] 3.4 `decide.next_step` и `run.control` печатают числа и причину из `trial`, свои подсчёты убрать; вместо просьбы к человеку —
  «чиним способ» или «открыть следующие через PR» (решение 4); проверка: `test_bad_probe_stops_the_collection`,
  `test_collected_open_industries_ask_to_open_more`
- [x] 3.5 Убрать из `results/answers.csv` столбец `check` и отбор строк для человека; проверка: `test_every_fact_is_in_answers`,
  `pre-commit run pylint --hook-stage manual --all-files`
- [x] 3.6 Закоммитить группу с отметками

## 4. Документы

- [x] 4.1 `README.md`: порядок сбора, как заполняется клетка (сверяющий), когда ответ устаревает, чего защита не даёт (одна
  фраза со ссылкой на docs/28); проверка: `git grep -nE "строки «сверить»|human_check|[Чч]еловек сверяет" -- README.md rules decide.py run.py`
  ничего не находит
- [x] 4.2 `docs/28-agent-architecture.md`: принцип 5, схема, таблица ролей, строка `results/`, проверки 3 и 8, этап 3 и раздел
  «Решение 2026-12-25: факты сверяет агент»: кто сверяет, чего не заметит никто, порядок цены; без копии таблиц из design.md; проверка: `git grep -nE "для сверки человеком|ты: сверяешь" docs/28-agent-architecture.md`
  ничего не находит
- [x] 4.3 `CLAUDE.md`, «Что решено человеком»: собранные факты сверяет агент, человек в сверке не участвует; за ним запуск сбора,
  Approve и выбор отрасли; проверка: `git diff origin/main -- CLAUDE.md` показывает только это
- [x] 4.4 Закоммитить группу с отметками

## 5. Verify

- [x] 5.1 `/simplify` без аргумента, закоммитить правки
- [x] 5.2 `openspec validate --strict --all`; проверка: код 0
- [x] 5.3 `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`; проверка: код 0
- [x] 5.4 `python run.py check`; проверка: код 0, новые правила показаны как «ещё не действует»

## 6. Deliver

- [x] 6.1 `agent-process archive_change recheck-by-agent`
- [ ] 6.2 `gh pr create --title "feat: recheck-by-agent" --body-file <отчёт>`: ссылка на issue 11 без `Closes`, карта сценариев,
  что изменится в отборе, цена, что перестаёт доказываться, решения из Open Questions, которые человек утверждает этим PR; рядом
  с пределом — что доля расхождений сверяющего не измерена и мерка по проверяющему (7 «наоборот» и 16 «не подтвердил» из 237);
  сказать, что после слияния нужен PR с пересчитанными `results/`
- [ ] 6.3 `gh pr merge <PR> --auto --squash`, затем `agent-process wait_for_pr <PR>`; замечания — не больше трёх кругов

## Scenario → test map

| Сценарий | Тест |
| --- | --- |
| Rechecker sees only the question and the page | `test_verifier_does_not_see_collected_answer` (дополнен: третий запуск, другая модель, страница открыта один раз) |
| Rechecker gives the opposite answer | `test_rechecker_decides_the_cell` (новый, параметр «наоборот»; фильтр не «no») |
| Rechecker does not confirm | `test_rechecker_decides_the_cell` (новый, параметры «неизвестно» и «цитаты нет») |
| Rechecker does not reply | `test_one_slip_of_verifier_does_not_lose_the_card` (новые параметры `lost`) |
| Page does not open | `test_page_that_does_not_open_is_unknown` (дополнен: сверяющий не вызван, расхождений 0) |
| Unconfirmed required fact ends the service | `test_uncounted_product_is_not_checked_further` (новые параметры) |
| Recorded answer contradicts the rechecker | `test_answer_without_rechecker_consent_is_reported` (новый) |
| Large open number waits for the probe | `test_probe_opens_the_rest` (новый) |
| Changed method returns to the probe | `test_probe_opens_the_rest` (новый, продолжение: способ изменён) |
| Misses above the limit stop the collection | `test_probe_is_accepted_by_misses` (новый, границы 1, 2, 4 и 5 на 179), `test_bad_probe_stops_the_collection` (новый) |
| Single miss does not stop | `test_probe_is_accepted_by_misses` (новый) |
| Miss in a proven stop | `test_probe_is_accepted_by_misses` (новый, `stop_misses_allowed` 0 и 1), `test_bad_probe_stops_the_collection` (новый, проба не собрана, проверен и `status`) |
| Limit is crossed after the probe | `test_limit_crossed_after_the_probe` (новый, `collect(1)`: таблица записана, код 1) |
| Control industries stop the collection | `test_bad_probe_stops_the_collection` (новый, параметр «контрольные», проба не собрана) |
| One country does not stop another | `test_bad_country_does_not_stop_another` (новый) |
| Closed industries are not collected | `test_closed_industries_are_not_collected` (изменён: `611` убрана из `control`, чтобы неконтрольных стало три; `probe: 1`, `open: 2`, проба принята, третья не собрана) |
| Industry failing a statistic filter can be opened | `test_failing_industry_opens_last` (изменён: `probe: 1`, `open: 2`; до приёмки открыта одна, после — и не прошедшая) |
| Collected industry outlives a new order | `test_collected_industry_outlives_new_order` |
| Changed rechecker model expires the answer | `test_changed_model_or_limit_makes_answers_stale` (новый параметр) |
| Changed wording expires the answer | `test_changed_wording_expires_only_its_question` |
| Changed explanation keeps the answer | `test_changed_explanation_keeps_answers` (дополнен: предел расхождений) |
| New question adds only its own cells | `test_new_question_adds_only_its_cells` |
| New country keeps the old one | `test_new_country_keeps_old_answers` |
| Changed search sites expire one country | `test_changed_search_sites_expire_one_country` |
| Rechecker is the same model | `test_incomplete_or_repeated_rule_stops` (новый параметр) |
| Limits that cannot accept a probe | `test_incomplete_or_repeated_rule_stops` (параметр на каждое число и на `control`) |
| Incomplete or repeated rule | `test_incomplete_or_repeated_rule_stops` (новые поля) |
| Filter on an unknown column | `test_filter_on_unknown_column_stops` |
| Country without a loader | `test_country_without_loader_stops` |
| List files do not match the loader | `test_country_sources_are_validated` |
| New code meets the old rules | `test_new_code_meets_old_rules` |
| Broken rules of main | `test_broken_rules_of_main_are_a_problem` |
| Country counts are shown | `test_status_counts_by_country` |
| Control industries fail | `test_bad_probe_stops_the_collection` (вместо `test_failed_control_asks_to_fix_method`: тот же случай, проверен и `status`) |
| Too many misses | `test_bad_probe_stops_the_collection` (новый, проверен и `status`) |
| Open industries are collected | `test_collected_open_industries_ask_to_open_more` (вместо `…_ask_for_human_check`) |
| Table is complete | `test_complete_table_leaves_choice_to_human` |

Без сценария: `test_every_fact_is_in_answers` (вместо `test_facts_for_human_check`: все факты в таблице, столбца `check` нет,
правка руками видна).
