"""Таблица всех отраслей: ни одна не выпадает, пороги — столбцы, а ответ устаревает только по причине."""
import hashlib
import io
import shutil
import urllib.error

import pytest
import yaml
from conftest import HOME, NAMES, QUOTE, alter, facts_file, fake_agent, finished, merge, rows_of, solo_zip, trace

import decide
import run

US = "rules/countries/us.yaml"
EMPTY = "не собрано"


def industries(project):
    """Строки записанной таблицы: (страна, код) -> строка."""
    return {(r["country"], r["code"]): r for r in rows_of(project, "industries")}


def table(project):
    assert run.main(["table"]) == 0
    return industries(project)


def collected():
    """Единственная собранная отрасль."""
    (key,) = {(country, code) for country, code, _ in run.current_cells(run.rules())}
    return key


def empty_cells():
    agreed = run.rules()
    return run.unfilled(agreed, run.current_cells(agreed))


def open_only(project, number):
    alter(project / US, "open:\n  value: 3", f"open:\n  value: {number}")
    merge(project)


def second_country(project, monkeypatch):
    """Вторая страна с теми же кодами отраслей. Правила лежат в папке, в main их ещё нет."""
    monkeypatch.setitem(run.LOADERS, "ca", run.LOADERS["us"])
    text = (project / US).read_text("utf8").replace("label: US", "label: Canada")
    (project / "rules/countries/ca.yaml").write_text(text, "utf8", newline="\n")
    shutil.copytree(project / "data/raw/us", project / "data/raw/ca")
    (project / "data/ca").mkdir(parents=True)
    shutil.copy(project / "data/us/sources.json", project / "data/ca")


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


@pytest.mark.parametrize("said, seen", [(("yes", "yes"), ("yes", "no")), (("unknown", "yes"), ("unknown", "yes")),
                                        (("yes", "no"), ("disputed", "yes"))])
def test_only_proven_answer_drops(counted, monkeypatch, questions_first, said, seen):
    monkeypatch.setattr(run, "agent", fake_agent(*said))
    monkeypatch.setattr(run, "page_text", lambda url: QUOTE)
    run.collect(1)
    row = industries(counted)[collected()]
    assert (row["vendor_needs_approval"], row["approval_not_needed"]) == seen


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
    fact = next(r for r in facts_file(answered) if r["fact"] == "price")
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
    loaded = run.read_json(HOME / "data/us/sources.json")
    for item in agreed["countries"]["us"]["list_files"]:
        item["url"] = loaded[item["file"]]["url"]  # тест о порядке отраслей, новый адрес в PR ему не помеха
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


# ---------- источники страны ----------

NEW = "https://example.com/new"
FILES = ("naics.xlsx", "solo_now.zip", "solo_before.zip", "employers.txt")


def edit(project, country, change=lambda rule: None, moved=None):
    """Правка источников страны, попавшая в main. moved — файл списка, у которого сменился адрес."""
    record = run.read_json(project / "data/us/sources.json")
    path = project / f"rules/countries/{country}.yaml"
    rule = yaml.safe_load(path.read_text("utf8"))
    rule["list_files"] = [{"file": file, "what": "список", "page": "https://example.com/",
                           "url": NEW if file == moved else record[file]["url"]} for file in FILES]
    rule["search_sites"] = {"value": f"Pages of {country}.", "why": "проверено"}
    change(rule)
    path.write_text(yaml.safe_dump(rule, allow_unicode=True), "utf8", newline="\n")
    merge(project)


def network(monkeypatch, body):
    """Сеть, где по любому адресу лежит body. Возвращает список запрошенных адресов."""
    asked = []

    def urlopen(request, timeout):
        asked.append(request.full_url)
        return io.BytesIO(body)
    monkeypatch.setattr(run.urllib.request, "urlopen", urlopen)
    return asked


def test_changed_address_stops_until_load(counted, monkeypatch, capsys):
    monkeypatch.setattr(run, "agent", lambda *a: pytest.fail("агент запущен по старому списку"))
    edit(counted, "us", moved="employers.txt")
    for command in ("table", "collect"):
        assert run.main([command]) == 1
        shown = capsys.readouterr().err
        assert "страны us" in shown and "employers.txt" in shown and "python run.py load" in shown
    shown = run.status()
    assert "страны us" in shown and "employers.txt" in shown and "python run.py load" in shown
    assert "python run.py table" not in shown


def test_proposed_address_waits_for_main(counted, capsys):
    url = run.read_json(counted / "data/us/sources.json")["employers.txt"]["url"]
    alter(counted / US, url, NEW)
    assert run.main(["check"]) == 0
    assert f"ещё не действует: {US}" in capsys.readouterr().out


def test_changed_address_is_downloaded_again(counted, monkeypatch):
    edit(counted, "us", moved="employers.txt")
    body = (counted / "data/raw/us/employers.txt").read_bytes().replace(b"1000", b"2000")
    asked = network(monkeypatch, body)
    assert run.main(["load"]) == 0
    assert asked == [NEW]
    assert run.read_json(counted / "data/us/sources.json")["employers.txt"] == {
        "url": NEW, "sha256": hashlib.sha256(body).hexdigest()}
    assert table(counted)["us", "56172"]["capable_firms"] == "52000"


@pytest.mark.parametrize("lost", ["запись", "содержимое"], ids=["record", "content"])
def test_file_without_matching_record_is_downloaded(counted, monkeypatch, lost):
    record, raw = counted / "data/us/sources.json", counted / "data/raw/us/employers.txt"
    known, body = run.read_json(record), raw.read_bytes()
    if lost == "запись":
        run.write_json(record, {file: entry for file, entry in known.items() if file != raw.name})
    else:
        raw.write_bytes(body.replace(b"1000", b"2000"))
    asked = network(monkeypatch, body)
    assert run.main(["load"]) == 0
    assert asked == [known[raw.name]["url"]]
    assert (run.read_json(record), raw.read_bytes()) == (known, body)


@pytest.mark.parametrize("failure", ["сеть", "пустой список", "запись на диск"],
                         ids=["network", "empty", "disk"])
def test_failed_load_keeps_the_calculation_stopped(counted, monkeypatch, capsys, failure):
    edit(counted, "us", moved="solo_now.zip")
    record = (counted / "data/us/sources.json").read_bytes()
    solo_zip(counted / "new.zip", {} if failure == "пустой список" else {"56172": 7})
    network(monkeypatch, (counted / "new.zip").read_bytes())
    real = run.write

    def broken(path, text):
        if path.name == "not_covered.csv":
            raise OSError("диск полон")
        real(path, text)

    def refuse(request, timeout):
        raise urllib.error.URLError("нет сети")
    if failure == "пустой список":
        assert run.main(["load"]) == 1
        assert "страны us" in capsys.readouterr().err
    else:
        with monkeypatch.context() as patch, pytest.raises(OSError, match="нет сети" if failure == "сеть" else "диск"):
            patch.setattr(run, "write", broken)
            if failure == "сеть":
                patch.setattr(run.urllib.request, "urlopen", refuse)
            run.main(["load"])
    assert (counted / "data/us/sources.json").read_bytes() == record
    assert run.main(["table"]) == 1
    shown = capsys.readouterr().err
    assert "solo_now.zip" in shown and "python run.py load" in shown


def two_countries(project, monkeypatch):
    """Две загруженные страны, у каждой свои сайты поиска."""
    second_country(project, monkeypatch)
    for country in ("us", "ca"):
        edit(project, country)
    assert run.main(["load"]) == 0


def test_changed_search_sites_expire_one_country(counted, monkeypatch):
    two_countries(counted, monkeypatch)
    finished(counted, monkeypatch)
    assert empty_cells() == set()
    edit(counted, "us", lambda rule: rule["search_sites"].update(value="Other pages."))
    assert {country for country, *_ in empty_cells()} == {"us"}
    assert {(c, r["products"] == EMPTY) for (c, _), r in table(counted).items()} == {("us", True), ("ca", False)}


def test_agent_gets_the_sites_of_its_country(counted, monkeypatch):
    two_countries(counted, monkeypatch)
    good, prompts = fake_agent(), []

    def agent(prompt, tools, schema, model):
        prompts.extend([prompt] if tools else [])
        return good(prompt, tools, schema, model)
    monkeypatch.setattr(run, "agent", agent)
    monkeypatch.setattr(run, "page_text", lambda url: f"{QUOTE} Alpha")
    run.collect(100)
    assert {(p.startswith("Canada"), "Pages of us." in p, "Pages of ca." in p) for p in prompts} == {
        (False, True, False), (True, False, True)}


@pytest.mark.parametrize("change, shown", [
    (lambda rule: rule["list_files"][0].pop("page"), "page"),
    (lambda rule: rule["list_files"].append(rule["list_files"][0]), "naics.xlsx уже занято"),
    (lambda rule: rule["list_files"].append({**rule["list_files"][0], "file": "extra.txt"}), "extra.txt"),
    (lambda rule: rule["list_files"].pop(), "employers.txt"),
    (lambda rule: rule.pop("list_files"), "list_files"),
    (lambda rule: rule.pop("search_sites"), "search_sites.value"),
    (lambda rule: rule["search_sites"].pop("why"), "search_sites.why"),
], ids=["no-field", "repeated", "unknown", "missing", "no-files", "no-sites", "no-why"])
def test_country_sources_are_validated(counted, capsys, change, shown):
    edit(counted, "us", change)
    assert run.main(["table"]) == 1
    error = capsys.readouterr().err
    assert US in error and shown in error


def test_new_code_meets_old_rules(counted, capsys):
    alter(counted / "main/run.py", "at most {limit} searches", "at most {limit} web searches")
    alter(counted / "main" / US, "label: US\n", "")
    assert run.main(["check"]) == 0
    shown = capsys.readouterr().out
    assert "ещё не действует" in shown and f"{US}: нет поля label" in shown


def test_broken_rules_of_main_are_a_problem(counted, capsys):
    alter(counted / "main" / US, "label: US\n", "")
    assert run.main(["check"]) == 1
    assert f"правила в main: {US}: нет поля label" in capsys.readouterr().out


def test_origin_leads_to_the_country_sources(counted, monkeypatch):
    two_countries(counted, monkeypatch)
    table(counted)
    sources = {(r["country"], r["column"]): r["source"] for r in rows_of(counted, "columns")}
    for country in ("us", "ca"):
        rule = f"rules/countries/{country}.yaml"
        for column in ("code", "title", *decide.ORIGINS):
            assert f"{rule}, list_files" in sources[country, column]
        for column in (*decide.CARD_COLUMNS, "complaint", "vendor_needs_approval"):
            assert f"{rule}, search_sites" in sources[country, column]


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
