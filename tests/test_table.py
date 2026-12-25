"""Таблица всех отраслей: ни одна не выпадает, пороги — столбцы, а ответ устаревает только по причине."""
import csv
import shutil

import pytest
from conftest import HOME, NAMES, QUOTE, alter, fake_agent, finished, merge, trace

import decide
import run

US = "rules/countries/us.yaml"
EMPTY = "не собрано"


def industries(project):
    """Строки записанной таблицы: (страна, код) -> строка."""
    with (project / "results/industries.csv").open(encoding="utf8", newline="") as file:
        return {(r["country"], r["code"]): r for r in csv.DictReader(file)}


def table(project):
    assert run.main(["table"]) == 0
    return industries(project)


def collected():
    """Единственная собранная отрасль."""
    (key,) = {(country, code) for country, code, _ in run.current_cells(run.rules())}
    return key


def empty_cells():
    return run.unfilled(run.rules())


def open_only(project, number):
    alter(project / US, "open:\n  value: 3", f"open:\n  value: {number}")
    merge(project)


def second_country(project, monkeypatch):
    """Вторая страна с теми же кодами отраслей. Правила лежат в папке, в main их ещё нет."""
    monkeypatch.setitem(run.LOADERS, "ca", run.LOADERS["us"])
    text = (project / US).read_text("utf8").replace("label: US", "label: Canada")
    (project / "rules/countries/ca.yaml").write_text(text, "utf8", newline="\n")
    shutil.copytree(project / "data/raw/us", project / "data/raw/ca")


# ---------- строки ----------

def test_failing_industry_stays_in_table(counted):
    rows = table(counted)
    assert {code for _, code in rows} == {"238", "56172", "56173", "611", "711"}
    assert (rows["us", "238"]["not_shrinking"], rows["us", "238"]["result"]) == ("no", "no")


def test_control_industry_is_marked(counted):
    marks = {code: r["control"] for (_, code), r in table(counted).items()}
    assert marks == {"56172": "True", "56173": "True", "611": "True", "238": "False", "711": "False"}


def test_same_code_in_two_countries(answered, monkeypatch):
    _, code = collected()
    second_country(answered, monkeypatch)
    merge(answered)
    assert run.main(["load"]) == 0
    rows = table(answered)
    assert (rows["us", code]["products"], rows["ca", code]["products"]) == ("1", EMPTY)
    canada, us = [r for r in run.universe(run.rules()) if r["code"] == code]
    card = run.rules()["products"]
    assert run.products_text(us, card).startswith("US industry")
    assert run.products_text(canada, card).startswith("Canada industry")


# ---------- пустые клетки ----------

def test_partly_collected_table(answered):
    key, rows = collected(), industries(answered)
    assert len(rows) == 5 and rows[key]["products"] == "1"
    for other, row in rows.items():
        assert {row["vendor_needs_approval"], row["vendor_handles_health_data"]} == {EMPTY}
        assert other == key or {row[c] for c in ("products", "products_at_limit", "named", "unclear", "complaint")} == {EMPTY}


@pytest.mark.parametrize("number, mark", [(14, "False"), (15, "True")])
def test_product_list_at_limit_is_marked(counted, monkeypatch, number, mark):
    names = [f"Service{i}" for i in range(number)]
    monkeypatch.setattr(run, "agent", fake_agent(names=names))
    monkeypatch.setattr(run, "page_text", lambda url: " ".join((QUOTE, *names)))
    run.collect(1)
    row = industries(counted)[collected()]
    assert (row["products"], row["products_at_limit"]) == (str(number), mark)


# ---------- фильтры ----------

def test_changed_filter_needs_no_collection(answered):
    before, key = empty_cells(), collected()
    assert industries(answered)[key]["enough_products"] == "unknown"
    alter(answered / "rules/filters.yaml", "at_least: 5", "at_least: 1")
    merge(answered)
    assert "python run.py table" in run.status()
    assert table(answered)[key]["enough_products"] == "yes"
    assert empty_cells() == before


def test_unproven_shortage_is_unknown(answered):
    row = industries(answered)[collected()]
    assert (row["products"], row["enough_products"]) == ("1", "unknown")
    assert row["result"] != "no"


@pytest.mark.parametrize("answer, verdict, shown, passed", [("yes", "yes", "yes", "no"), ("unknown", "yes", "unknown", "yes"),
                                                            ("yes", "no", "disputed", "yes")])
def test_only_proven_answer_drops(counted, monkeypatch, questions_first, answer, verdict, shown, passed):
    monkeypatch.setattr(run, "agent", fake_agent(answer, verdict))
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE)
    run.collect(1)
    row = industries(counted)[collected()]
    assert (row["vendor_needs_approval"], row["approval_not_needed"]) == (shown, passed)


def test_uncollected_answer_leaves_filter_unknown(counted):
    assert {r["approval_not_needed"] for r in table(counted).values()} == {"unknown"}


# ---------- происхождение ----------

def test_column_without_origin_stops(counted, monkeypatch, capsys):
    real = decide.table
    monkeypatch.setattr(decide, "table", lambda *a, **k: [{**r, "guess": 1} for r in real(*a, **k)])
    assert run.main(["table"]) == 1
    assert "guess" in capsys.readouterr().err
    monkeypatch.setattr(decide, "table", real)
    alter(counted / US, "\n  change:\n", "\n  trend:\n")
    merge(counted)
    assert run.main(["table"]) == 1
    assert "origins.change" in capsys.readouterr().err


def test_answer_carries_proof_and_date(answered):
    with (answered / "results/answers.csv").open(encoding="utf8", newline="") as file:
        fact = next(r for r in csv.DictReader(file) if r["fact"] == "price")
    (cell,) = run.current_cells(run.rules()).values()
    assert (fact["country"], fact["code"], fact["answer"]) == ("us", cell["code"], "yes")
    assert (fact["why"], fact["quote"], fact["url"], fact["at"]) == ("доказано", QUOTE, "https://example.com/a", cell["at"])


# ---------- пересчёт ----------

@pytest.mark.parametrize("name, old, new", [("industries", "Cleaning", "Gardening"), ("answers", QUOTE, "costs $99"),
                                            ("columns", "rules/filters.yaml", "Gartner")])
def test_table_edited_by_hand(answered, name, old, new):
    assert run.check() == []
    alter(answered / f"results/{name}.csv", old, new)
    assert any(f"results/{name}.csv" in problem for problem in run.check())
    (answered / f"results/{name}.csv").unlink()
    assert any(f"results/{name}.csv" in problem for problem in run.check())


@pytest.mark.parametrize("failure, shown", [(lambda: run.AgentFailed("нет сети", [trace()]), "сбоев подряд: 3"),
                                            (KeyboardInterrupt, None)])
def test_interrupted_collection_updates_table(counted, monkeypatch, capsys, failure, shown):
    good, calls = fake_agent(), []

    def agent(prompt, tools, schema, model):
        calls.append(tools)
        if calls.count("WebSearch,WebFetch") > 1:
            raise failure()
        return good(prompt, tools, schema, model)
    monkeypatch.setattr(run, "agent", agent)
    monkeypatch.setattr(run, "page_text", lambda url: f"{QUOTE} Alpha")
    if shown:
        assert run.main(["collect", "10"]) == 1
        assert shown in capsys.readouterr().err
    else:
        with pytest.raises(KeyboardInterrupt):
            run.main(["collect", "10"])
    assert industries(counted)[collected()]["products"] == "1"
    assert run.check() == []


# ---------- очередь ----------

def test_closed_industries_are_not_collected(counted, monkeypatch):
    open_only(counted, 1)
    finished(counted, monkeypatch)
    assert {code for _, code, _ in run.cells()} == {"56172", "56173", "611", "711"}


def test_failing_industry_opens_last(counted):
    agreed = run.rules()
    order = [r["code"] for r in decide.queue(run.universe(agreed), agreed["filters"], agreed["order_seed"]["value"])]
    assert set(order[:2]) == {"56172", "56173"} and order[2] == "711" and set(order[3:]) == {"238", "611"}
    assert [r["code"] for r in run.opened(agreed) if not r["control"]] == ["711", "238"]


def test_first_open_industries_match_the_probe():
    agreed = run.rules(here=True)
    assert run.ROOT == HOME
    assert [r["code"] for r in run.opened(agreed) if not r["control"]][:3] == ["48411", "54194", "722511"]


def test_collected_industry_outlives_new_order(counted, monkeypatch):
    open_only(counted, 1)
    finished(counted, monkeypatch)
    alter(counted / "rules/filters.yaml", "at_least: -0.05", "at_least: -0.9")
    merge(counted)
    assert [r["code"] for r in run.opened(run.rules()) if not r["control"]] == ["238"]
    rows = table(counted)
    assert (rows["us", "711"]["products"], rows["us", "238"]["products"]) == ("5", EMPTY)


# ---------- когда ответ устаревает ----------

def test_changed_wording_expires_only_its_question(counted, monkeypatch):
    finished(counted, monkeypatch)
    alter(counted / "rules/questions.yaml", "even for scheduling or invoicing", "even for scheduling")
    merge(counted)
    assert {question for *_, question in empty_cells()} == {"vendor_needs_approval"}
    assert {r["vendor_needs_approval"] for r in table(counted).values()} == {EMPTY}


def test_changed_explanation_keeps_answers(counted, monkeypatch):
    finished(counted, monkeypatch)
    alter(counted / "rules/questions.yaml", "criteria: [30, 32]", "criteria: [30]")
    alter(counted / "rules/questions.yaml", "Любой сервис для этой отрасли", "Всякий сервис для этой отрасли")
    alter(counted / "rules/questions.yaml", "За какие сервисы", "За какие программы")
    merge(counted)
    assert empty_cells() == set()


def test_new_question_adds_only_its_cells(counted, monkeypatch):
    finished(counted, monkeypatch)
    path = counted / "rules/questions.yaml"
    path.write_text(path.read_text("utf8").rstrip() + '\n  - id: seasonal\n    ask: Is it seasonal?\n    "yes": it is.\n'
                    '    "no": it is not.\n', "utf8", newline="\n")
    merge(counted)
    assert empty_cells() == {("us", code, "seasonal") for code in ("238", "56172", "56173", "611", "711")}


def test_new_country_keeps_old_answers(counted, monkeypatch):
    finished(counted, monkeypatch)
    second_country(counted, monkeypatch)
    merge(counted)
    assert run.main(["load"]) == 0
    assert {(country, code) for country, code, _ in empty_cells()} == {
        ("ca", code) for code in ("238", "56172", "56173", "611", "711")}


# ---------- способ сбора ----------

def undeclared():
    """Что решить автору, если код способа изменён, а запись о нём прежняя. Пусто — решение записано."""
    now = run.method_source()
    return "" if now == run.METHOD_SOURCE else (
        f"Код способа изменён. Ответы от этого меняются — подними METHOD_VERSION и поставь METHOD_SOURCE = {now}. "
        "Не меняются — поставь только METHOD_SOURCE и объясни в описании PR, почему ответы прежние.")


def test_method_source_is_declared():
    assert not undeclared(), undeclared()


def test_undeclared_method_edit_is_named(monkeypatch):
    monkeypatch.setattr(run, "METHOD_STEPS", (*run.METHOD_STEPS[:-1], merge))
    assert "подними METHOD_VERSION" in undeclared() and "только METHOD_SOURCE" in undeclared()


def test_new_method_version_expires_answers(counted, monkeypatch):
    finished(counted, monkeypatch)
    assert empty_cells() == set()
    monkeypatch.setattr(run, "METHOD_VERSION", run.METHOD_VERSION + 1)
    assert run.current_cells(run.rules()) == {}


# ---------- проверка правил ----------

def test_filter_on_unknown_column_stops(counted, capsys):
    alter(counted / "rules/filters.yaml", "column: products", "column: prices")
    merge(counted)
    assert run.main(["table"]) == 1
    shown = capsys.readouterr().err
    assert "enough_products" in shown and "prices" in shown


def test_country_without_loader_stops(counted, capsys):
    shutil.copy(counted / US, counted / "rules/countries/fr.yaml")
    merge(counted)
    assert run.main(["table"]) == 1
    assert "rules/countries/fr.yaml: программа не умеет читать список отраслей страны fr" in capsys.readouterr().err


@pytest.mark.parametrize("name, old, new, field", [
    ("rules/filters.yaml", "    why: >-", "    note: >-", "why"),
    ("rules/filters.yaml", "    at_least: 5\n", "", "at_least"),
    ("rules/filters.yaml", "at_least: 5", 'at_least: "5"', "at_least"),
    ("rules/filters.yaml", "at_least: 5", 'at_least: 5\n    drop: "yes"', "drop"),
    ("rules/filters.yaml", 'drop: "yes"', "drop: yes", "drop"),
    ("rules/filters.yaml", "column: products", "column: vendor_needs_approval", "column"),
    ("rules/filters.yaml", "column: products", "column: complaint", "products"),
    ("rules/filters.yaml", "id: enough_products", "id: enough_firms", "id"),
    ("rules/filters.yaml", "id: enough_products", "id: small_team", "id"),
    ("rules/filters.yaml", "filters:", "filters: [", "YAML"),
    ("rules/questions.yaml", '    "no": >-', "    no: >-", "no"),
    ("rules/questions.yaml", "id: vendor_handles_health_data", "id: vendor_needs_approval", "id"),
    ("rules/questions.yaml", "  max: 15\n", "", "max"),
    ("rules/questions.yaml", "order_seed:\n  value:", "order_seed:\n  word:", "order_seed.value"),
    (US, "label: US\n", "", "label"),
    (US, "open:\n  value: 3", "open:\n  value: three", "open.value"),
    (US, "solo_receipt_classes:", "receipts:", "solo_receipt_classes.value"),
    (US, 'code: "611"', 'code: "56172"', "code"),
    (US, "    product: ZenMaid\n", "", "product"),
])
def test_incomplete_or_repeated_rule_stops(counted, capsys, name, old, new, field):
    alter(counted / name, old, new)
    merge(counted)
    assert run.main(["table"]) == 1
    shown = capsys.readouterr().err
    assert name in shown and field in shown


def test_proposed_country_file_stops_work(counted, monkeypatch, capsys):
    second_country(counted, monkeypatch)
    for command in ("collect", "table"):
        assert run.main([command]) == 1
        assert "rules/countries/ca.yaml" in capsys.readouterr().err


def test_first_rules_in_a_pr_are_validated(project, capsys):
    assert run.main(["check"]) == 0
    shown = capsys.readouterr().out
    assert "ещё не действует" in shown and "rules/filters.yaml" in shown
    alter(project / "rules/filters.yaml", "column: products", "column: prices")
    assert run.main(["check"]) == 1
    assert "rules/filters.yaml" in capsys.readouterr().out


def test_broken_edit_of_existing_rules(counted, capsys):
    alter(counted / "rules/filters.yaml", "column: products", "column: prices")
    assert run.main(["check"]) == 1
    shown = capsys.readouterr().out
    assert "rules/filters.yaml" in shown and "prices" in shown


# ---------- что дальше ----------

def test_status_counts_by_country(counted, monkeypatch):
    open_only(counted, 1)
    monkeypatch.setattr(run, "agent", fake_agent(names=NAMES))
    monkeypatch.setattr(run, "page_text", lambda url: " ".join((QUOTE, *NAMES)))
    run.collect(9)  # четыре карточки, четыре первых вопроса и один второй: готова одна отрасль
    shown = run.status()
    assert "us: в списке 5, вне списка 1, открыто 1 и контрольных 3, собрано 1" in shown
    assert "python run.py collect" in shown


def test_failed_control_asks_to_fix_method(counted, monkeypatch):
    open_only(counted, 1)
    finished(counted, monkeypatch, names=NAMES[:4])
    shown = run.status()
    assert "чиним способ" in shown and "открыть следующие" not in shown


def test_collected_open_industries_ask_for_human_check(counted, monkeypatch):
    open_only(counted, 1)
    finished(counted, monkeypatch)
    shown = run.status()
    assert "results/answers.csv" in shown and "открыть следующие" in shown and US in shown


def test_complete_table_leaves_choice_to_human(counted, monkeypatch):
    finished(counted, monkeypatch)
    shown = run.status()
    assert "выбирает человек" in shown and "открыть следующие" not in shown
