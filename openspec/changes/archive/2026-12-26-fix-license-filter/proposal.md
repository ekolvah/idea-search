## Why

Фильтр `approval_not_needed` даёт «yes», когда ответ искали и не доказали («unknown») или ответы разошлись («disputed»). Так
отрасль с непроверенным вопросом о лицензии получает пройденный фильтр и может получить общий итог «yes». Это расходится с
правилом проекта: «не нашли» — это «неизвестно». На это указало ревью
[PR 7](https://github.com/ekolvah/idea-search/pull/7#discussion_r5053428628).

Воспроизведение: `tests/test_table.py`, `test_only_proven_answer_drops` закрепляет пары `("unknown", "yes")` и
`("disputed", "yes")`, то же делает `test_only_proven_approval_stops` в `tests/test_process.py`. На
`dd13d05` оба теста проходят, то есть ошибка на месте.

Причина: `decide.verdict` отличает от отсеивающего ответа только пустую клетку. Всё остальное попадает в ветку «yes»:
`return NO if value == rule["drop"] else YES`.

## What Changes

- Фильтр вида `drop` даёт «no» по доказанному ответу из `drop`, «yes» — по доказанному противоположному, во всех остальных
  случаях «unknown».

Что изменится в отборе: без доказанного ответа о лицензии общий итог «yes» станет невозможен. В первой пробе недоказанных
ответов было шесть из семи (`git show a64cd3f:evidence/<код>/vendor_needs_approval.json`), поэтому «yes» в общем итоге будет
редким. Строки из таблицы не выпадают, очередь на сбор не меняется: она смотрит только на статистику.

## Capabilities

### New Capabilities

Нет.

### Modified Capabilities

- `industry-table`: требование `Thresholds are filters` — «yes» у фильтра по ответу тоже требует доказательства.

## Impact

- Изменяются: `decide.py`, `tests/test_table.py`, `tests/test_process.py`, `rules/filters.yaml` (только комментарии), `README.md`,
  `docs/28-agent-architecture.md`, `openspec/specs/industry-table/spec.md` (при архивации). Новых и удалённых файлов нет.
- `evidence/`, `results/`, `data/` не меняются: ответов в main нет, и таблица, посчитанная с правкой, совпала с записанной
  (проверено на `dd13d05`).
