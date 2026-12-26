## Context

Мотив и причина — в proposal.md, раздел Why. Решение 4 изменения `industry-table` задавало прежнее поведение: «иначе «yes»».
Это изменение отменяет именно эту часть решения 4, остальное действует.

Сливается раньше сверки фактов агентом ([issue 11](https://github.com/ekolvah/idea-search/issues/11)). Та добавит случаи, когда
ответ становится «disputed» или «unknown»; фильтр даст по ним «unknown» без новой правки.

## Standard approach

Трёхзначная логика: недоказанное значение — отдельный исход, а не «ложь» и не «истина»
([PostgreSQL, Logical Operators](https://www.postgresql.org/docs/current/functions-logical.html)). Общий итог уже считается так
в `decide.overall`; отступал от неё только фильтр `drop`.

## Goals / Non-Goals

**Goals:** см. What Changes в proposal.md.

**Non-Goals:** слова вопросов, пороги, отбор ответов для сверки (его меняет issue 11).

## Decisions

**1. «Yes» и «no» только по доказанным «yes» и «no».** В `decide.verdict` условие `value is None` становится
`value not in (YES, NO)`. Доказанными бывают только эти два ответа: `decide.cell` превращает недоказанное в «unknown», а
расхождение — в «disputed».

Другой вариант — перечислить `None`, «unknown» и «disputed». Отклонён: новый вид ответа снова молча попал бы в «yes».

**2. `METHOD_VERSION` и `METHOD_SOURCE` не меняются.** `verdict` не входит в `METHOD_STEPS`, фильтры — в метку ответа. Это
ловят существующие `test_method_source_is_declared` и `test_changed_filter_needs_no_collection`.

## Risks / Trade-offs

- [Общий итог «yes» станет редким, см. proposal.md] → менять ли вопрос о лицензии, решает человек.
- [Доказанный противоположный ответ теперь единственный путь к «yes», а человек сверяет только отсеивающий] → issue 11 отдаёт
  агенту сверку каждого доказанного ответа, проба идёт после него.

## Migration Plan

Переноса данных нет, `results/` пересчитывать не нужно (см. Impact в proposal.md). Если к слиянию в main появятся ответы,
понадобится отдельный PR с пересчитанной таблицей. Откат — вернуть коммит.
