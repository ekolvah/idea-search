## 0. Delivery start

- [x] 0.1 Запустить `agent-process start_change evidence-branch --planner Claude --implementer Claude` (tracking issue 35) и войти в созданную
  рабочую копию; проверка: код 0

## 1. RED

- [x] 1.1 Перенос без изменения поведения, до RED (§I, исключение для перемещения): `storage.py` — `sha`, `read_json`, `write`, `write_json`, `git`
  (папка — параметром), `git_failed`; `run.PROGRAM` дополнен. Отдельный коммит. Проверка: прежние тесты зелёные
- [x] 1.2 `tests/conftest.py`: хранилище в памяти для `project`, подмена с `raising=False`: `run.store` ещё нет. В `test_only_main_on_github_counts` — тоже
  хранилище в памяти. `tests/test_storage.py`: тесты из карты сценариев, ветка — на временном
  репозитории. Тесты, которые иначе зелёные ещё до кода, сначала требуют нового поведения:
  `test_nothing_collected_sends_nothing` — что ветка получена, `test_killed_run_does_not_block` — что при живом процессе второй сбор остановлен.
  `test_branch_refused_push_keeps_answers` — два случая: GitHub недоступен и истекло время отправки. Проверка: `agent-process check_red` завершился с кодом 0
- [x] 1.3 Закоммитить RED с отметками группы

## 2. Ветка ответов

- [x] 2.1 `storage.Storage`, `storage.Branch`: `receive`, `send` (решения 1, 2, 2а, 5, 6), `only_one` (решение 4а); `TimeoutExpired` при отправке — `Stop`; проверка: тесты `test_branch_*`
- [x] 2.2 `storage.afterwards`, `run.store`, `run.begin`, блокировка, `ready`, `collect`, `traps`, `reasons` (решения 3, 4, 4а); проверка: `tests/test_storage.py`
- [x] 2.3 `run.check` получает ветку и всегда считает таблицу (решение 8); проверка: `test_check_reads_the_branch`, `test_check_always_calculates`, `test_check_without_the_branch_fails`
- [x] 2.4 Закоммитить группу с отметками

## 3. Переезд

- [x] 3.1 Создать ветку `evidence` (план переезда, шаги 1–2, решение 7); проверка: `git diff` между `origin/main:evidence` и веткой показывает только
  три служебных файла
- [x] 3.2 Убрать `evidence/` и `results/` из `main`, дополнить `.gitignore` (`/evidence/`, `/results/`, `/evidence.lock*`), убрать исключение из `.pre-commit-config.yaml`; проверка:
  `git ls-files evidence results` пуст
- [x] 3.3 `README.md`, `CLAUDE.md`, `docs/28-agent-architecture.md`: где лежат ответы и таблица, порядок сбора, что не защищено, чем заменена
  история `results/` (`README.md`, раздел «Папки»), решение 2026-12-27 с причиной; проверка: `git grep -n "storage.py\|ветк[аеиу] .evidence" -- README.md CLAUDE.md docs`
- [x] 3.4 Закоммитить группу с отметками

## 4. Verify

- [x] 4.1 Проход по четырём темам `/simplify` (без субагентов), закоммитить правки
- [ ] 4.2 `openspec validate --strict --all`; проверка: код 0
- [ ] 4.3 `pre-commit run --hook-stage manual --all-files --show-diff-on-failure`; проверка: код 0
- [ ] 4.4 `python run.py check` с настоящей веткой; проверка: код 0
- [ ] 4.5 Чистая копия: таблица, посчитанная из ветки `evidence` кодом этой ветки, побайтно равна `origin/main:results`

## 5. Deliver

- [ ] 5.1 `agent-process archive_change evidence-branch`
- [ ] 5.2 `gh pr create --title "feat: evidence-branch" --body-file <отчёт>`: ссылка на issue без `Closes`, карта сценариев, что отбор не меняется,
  что перестаёт доказываться, «до слияния не собирать»
- [ ] 5.3 `agent-process wait_for_pr <PR>`; замечания — не больше трёх кругов. Слияние включает `auto-merge.yml` после Approve
- [ ] 5.4 Переписать задачу 18: защита ветки `evidence` и папки `data/`

## 6. После слияния

Отметок в репозитории не оставляет.

- [ ] 6.1 `git ls-tree origin/main evidence results` пуст; `git diff <родитель слияния>:evidence origin/evidence` показывает только три служебных файла
- [ ] 6.2 Перезапустить проверку GitHub на ветке `evidence`; проверка: зелёная, выполнял её новый `run.py`
- [ ] 6.3 Новая копия проекта, `python run.py table`; проверка: таблица побайтно равна `<родитель слияния>:results`

## Scenario → test map

| Сценарий | Тест |
| --- | --- |
| Collected answers are sent | `test_branch_gets_one_commit_per_run`, `test_collection_is_sent_once` |
| Traps are sent | `test_traps_are_sent` |
| Nothing is collected | `test_nothing_collected_sends_nothing` |
| Fresh copy of the project | `test_branch_opens_in_a_fresh_copy`; таблица — задача 4.5 |
| Newer answers arrive | `test_branch_moves_to_newer_answers` |
| GitHub does not respond | `test_no_collection_without_the_branch`, `test_branch_unavailable` |
| Answer edited by hand | `test_edited_answer_stops_collection` |
| Leftover is sent first | `test_leftover_is_sent_first`, `test_branch_refused_push_keeps_answers`, `test_branch_keeps_a_leftover_when_newer_answers_arrive` |
| Leftover cannot be sent | `test_unsent_leftover_stops_collection` |
| Interrupted collection | `test_interrupted_collection_is_sent` |
| Sending fails | `test_failed_sending_keeps_answers`, `test_branch_refused_push_keeps_answers` |
| Two collections in one folder | `test_second_run_in_the_folder_stops` |
| Killed collection does not block | `test_killed_run_does_not_block` |
| Two collections in different copies | `test_branch_race_stops_the_second` |
| Recorded answers disappeared | `test_branch_never_sends_a_wipe` |
| Folder with unsent answers is deleted | `test_branch_finds_answers_of_a_deleted_copy` |
| Folder is not the branch | `test_branch_leaves_a_plain_folder` |
| Table cannot be calculated | `test_check_always_calculates` |
| Forged answer in the branch | `test_check_reads_the_branch` |
| Branch is unavailable to check | `test_check_without_the_branch_fails` |
