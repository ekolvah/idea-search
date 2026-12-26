## MODIFIED Requirements

### Requirement: Thresholds are filters
Каждый порог SHALL быть фильтром отчёта: отдельный столбец с «yes», «no» или «unknown» и общий столбец по всем фильтрам.
«No» MUST ставиться только по доказанному ответу или числу с известной верхней границей. «Yes» у фильтра по ответу MUST
ставиться только по доказанному противоположному ответу. Правка фильтра MUST NOT делать собранные ответы устаревшими.

#### Scenario: Changed filter needs no collection
- **WHEN** в main попал новый порог числа сервисов
- **THEN** пересчёт таблицы даёт новый столбец фильтра, а список клеток для сбора не меняется

#### Scenario: Unproven shortage is not a no
- **WHEN** доказано меньше сервисов, чем требует фильтр
- **THEN** в столбце фильтра стоит «unknown»

#### Scenario: Only proven answer drops
- **WHEN** ответ на вопрос с фильтром равен «unknown» или «disputed»
- **THEN** в столбце этого фильтра стоит «unknown»

#### Scenario: Proven opposite answer passes
- **WHEN** доказан ответ, противоположный тому, который отсеивает фильтр
- **THEN** в столбце этого фильтра стоит «yes»

#### Scenario: Uncollected answer leaves the filter open
- **WHEN** ответ на вопрос с фильтром не собран
- **THEN** в столбце этого фильтра стоит «unknown»
