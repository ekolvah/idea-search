## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change fix-license-filter --planner Claude --implementer Claude` (tracking issue 12) и войти в созданную рабочую копию; проверка: команда завершилась с кодом 0

## 1. RED

- [x] 1.1 Исправить ожидания для «unknown» и «disputed» в `test_only_proven_answer_drops` (`tests/test_table.py`) и `test_only_proven_approval_stops` (`tests/test_process.py`); проверка: `agent-process check_red` с именами этих четырёх случаев завершается с кодом 0
- [x] 1.2 Добавить в `tests/test_table.py` `test_proven_opposite_answer_passes`: прямой вызов `decide.verdict` для `drop: "no"` и ответа «yes», без фикстур и сбора; этого значения `drop` не проверяет ни один тест; проверка: тест проходит и до правки, в `check_red` не входит
- [x] 1.3 Коммит RED с отметками группы 1

## 2. Фильтр

- [x] 2.1 Исправить `decide.verdict` (решение 1); проверка: тесты из карты и `test_method_source_is_declared` проходят, `run.py` не изменён (решение 2)
- [x] 2.2 Исправить комментарий о `drop` в `rules/filters.yaml` и строки о «yes» и «unknown» в разделе «Что в таблице» `README.md`; в `docs/28-agent-architecture.md` дополнить принцип 4: ответ «неизвестно» никого не отсеивает и не делает фильтр пройденным; проверка: `git diff origin/main -- rules` меняет только комментарии
- [x] 2.3 Коммит с отметками группы 2

## 3. Verify

- [x] 3.1 Запустить `/simplify` и закоммитить правки
- [x] 3.2 Запустить `openspec validate --strict --all` и `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`; проверка: оба завершились с кодом 0

## 4. Deliver

- [x] 4.1 `agent-process archive_change fix-license-filter`, затем `gh pr create --title "fix: fix-license-filter" --body-file <report>`: что изменится в отборе, риски из design.md, карта тестов; проверка: PR открыт
- [ ] 4.2 `gh pr merge <PR> --auto --squash`, затем `agent-process wait_for_pr <PR>`; проверка: проверки завершились, открытых P0/P1 нет, PR ждёт Approve человека

## Scenario → test map

Тесты — в `tests/test_table.py`, если не сказано иначе.

| Сценарий | Тест |
| --- | --- |
| Changed filter needs no collection | `test_changed_filter_needs_no_collection` |
| Unproven shortage is not a no | `test_unproven_shortage_is_unknown` |
| Only proven answer drops | `test_only_proven_answer_drops` |
| Proven opposite answer passes | `test_proven_opposite_answer_passes`; для `drop: "yes"` — `test_only_proven_approval_stops` в `tests/test_process.py` |
| Uncollected answer leaves the filter open | `test_uncollected_answer_leaves_filter_unknown` |
