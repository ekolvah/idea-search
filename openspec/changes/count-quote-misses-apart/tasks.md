## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change count-quote-misses-apart --planner Claude --implementer Claude` (tracking issue 29)
  и войти в созданную рабочую копию; проверка: команда завершилась с кодом 0

## 1. RED

- [ ] 1.1 `tests/test_table.py`: `test_probe_is_accepted_by_misses` получает число ответов «согласен без цитаты», в том числе в
  отсеивающем ответе, и проверяет строку `decide.measured`; ответ наоборот без годной цитаты там — расхождение;
  `test_status_counts_by_country` ждёт числа сверки при пустых клетках; в `test_collected_open_industries_ask_to_open_more` ожидание дополнено
  новым числом. `tests/test_process.py`: в `test_rechecker_decides_the_cell` случай `no-quote` больше не ждёт остановки сбора — ответ
  прежний, «неизвестно», но отсеивающим расхождением он не считается; проверка: `agent-process check_red` на эти тесты завершился
  с кодом 0
- [ ] 1.2 Закоммитить RED с отметками группы

## 2. Счёт

- [ ] 2.1 `decide.trial`: расхождение — ответ сверяющего не равен утверждению сборщика; равен, но ответ не доказан — число
  `unquoted` (решения 1, 2); проверка: `test_probe_is_accepted_by_misses`
- [ ] 2.2 `decide.measured` печатает новое число, `decide.next_step` показывает его и при пустых клетках (решение 3); проверка:
  `test_probe_is_accepted_by_misses`, `test_status_counts_by_country`, `test_collected_open_industries_ask_to_open_more`
- [ ] 2.3 `rules/questions.yaml`: «почему» у `misses_allowed` — что считается расхождением; проверка: `python run.py check` с
  кодом 0
- [ ] 2.4 `README.md` (порядок сбора, пункт 2) и `docs/28-agent-architecture.md` (раздел «Решение 2026-12-25»): что считается
  расхождением; проверка: `git grep -n "согласен без цитаты" -- README.md docs rules decide.py` находит все четыре места
- [ ] 2.5 Закоммитить группу с отметками

## 3. Verify

- [ ] 3.1 `/simplify` без аргумента, закоммитить правки
- [ ] 3.2 `openspec validate --strict --all`; проверка: код 0
- [ ] 3.3 `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`; проверка: код 0
- [ ] 3.4 `python run.py check`; проверка: код 0
- [ ] 3.5 `decide.trials` на ответах пробы (`evidence/` из PR 27, только чтение, вне рабочей копии); проверка: 3 расхождения из
  205, предел 5, согласен без цитаты 3, причины остановки нет

## 4. Deliver

- [ ] 4.1 `agent-process archive_change count-quote-misses-apart`
- [ ] 4.2 `gh pr create --title "fix: count-quote-misses-apart" --body-file <отчёт>`: ссылка на issue без `Closes`, карта
  сценариев, что изменится в отборе, что перестаёт доказываться (до и после приёмки пробы; цитаты нет на странице — тоже без предела), совет не открывать новые отрасли до ловушек
- [ ] 4.3 `gh pr merge <PR> --auto --squash`, затем `agent-process wait_for_pr <PR>`; замечания — не больше трёх кругов

## Scenario → test map

| Сценарий | Тест |
| --- | --- |
| Rechecker does not confirm | `test_rechecker_decides_the_cell`, `test_probe_is_accepted_by_misses` |
| Rechecker agrees without a valid quote | `test_rechecker_decides_the_cell` (ответ), `test_probe_is_accepted_by_misses` (счёт) |
| Agreement without a valid quote does not stop | `test_probe_is_accepted_by_misses` |
| Country counts are shown | `test_status_counts_by_country` |
| Open industries are collected | `test_collected_open_industries_ask_to_open_more` |
| остальные сценарии трёх требований | не меняются, их прежние тесты остаются |
