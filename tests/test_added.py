"""Отрасль, которой нет в статистике: человек вписал её в правила страны."""
import pytest
from conftest import (add, alter, answering, choose, empty_cells, finished, limits, merge, open_only, others, rows_of)

import decide
import run


@pytest.fixture
def added(counted):
    add(counted, "AGENTS")
    merge(counted)
    return counted


def row_of(code):
    return run.listed(run.rules())["us", code]


@pytest.mark.parametrize("written, shown", [
    ("[{title: Firms, why: проверка}]", "code"), ("[{code: AGENTS, why: проверка}]", "title"),
    ("[{code: AGENTS, title: Firms}]", "why"), ("", "added"),
    ('[{code: "56172", title: Firms, why: проверка}]', "56172"), ("[{code: agents, title: Firms, why: проверка}]", "agents"),
    ("[{code: AGENTS, title: Firms, why: раз}, {code: AGENTS, title: Firms, why: два}]", "AGENTS")])
def test_added_is_validated(counted, capsys, written, shown):
    path = counted / "rules/countries/us.yaml"
    path.write_text(f"{path.read_text('utf8')}\nadded: {written}\n", "utf8", newline="\n")
    merge(counted)
    assert run.main(["table"]) == 1
    told = capsys.readouterr().err
    assert "rules/countries/us.yaml" in told and "added" in told and shown in told


def test_chosen_code_may_be_added(counted):
    choose(counted, "AGENTS")
    assert any("AGENTS" in problem for problem in run.check())
    add(counted, "AGENTS")
    assert run.check() == []


def test_added_industry_is_marked(added):
    run.main(["table"])
    rows = {r["code"]: r for r in rows_of(added, "industries")}
    assert [code for code, r in rows.items() if r["added"] == "True"] == ["AGENTS"]
    row = rows["AGENTS"]
    assert (row["title"], row["control"], row["capable_firms"], row["complete"], row["change"]) == (
        "Firms that build AI agents", "False", "0", "False", "")
    assert row["enough_firms"] == row["not_shrinking"] == row["result"] == decide.UNKNOWN


def test_origin_names_the_added(counted):
    def sources():
        return {c["column"]: c["source"] for c in decide.columns(run.rules())}
    place = "rules/countries/us.yaml, added"
    before = sources()
    assert place in before["added"] and place not in before["code"] + before["title"]
    add(counted, "AGENTS")
    merge(counted)
    assert all(place in sources()[column] for column in ("added", "code", "title"))


def test_agent_sees_there_is_no_code(added):
    assert run.industry(row_of("AGENTS")) == "US industry: Firms that build AI agents (no NAICS code, AGENTS).\n"


def test_collected_answers_stay(counted, monkeypatch):
    finished(counted, monkeypatch)
    before = run.current_cells(run.rules())
    add(counted, "AGENTS")
    merge(counted)
    assert before and run.current_cells(run.rules()) == before


def test_added_industry_waits_for_the_method(added, monkeypatch):
    open_only(added, 1)
    queued = others()
    assert len(queued) == 1 and "AGENTS" not in queued
    assert not any(code == "AGENTS" for _, code, _ in empty_cells())
    answering(monkeypatch)
    run.collect(len(empty_cells()))  # ровно проба и контрольные
    assert others() == [*queued, "AGENTS"]
    assert {code for _, code, _ in empty_cells()} == {"AGENTS"}
    assert "вписано человеком 1" in run.status()


def test_added_choice_leads_to_works(added, monkeypatch):
    open_only(added, 1)
    choose(added, "AGENTS")
    merge(added)
    answering(monkeypatch)
    run.collect(len(empty_cells()))  # проба и контрольные: приёмка пройдена, вписанная открылась
    shown = run.status()
    assert "вписано человеком 1" in shown and "python run.py collect" in shown and "run.py works" not in shown
    finished(added, monkeypatch)
    shown = run.status()
    assert "AGENTS Firms that build AI agents" in shown and "Дальше: python run.py works" in shown
    assert row_of("AGENTS")["added"]


@pytest.mark.parametrize("names, drop, why", [(("Alpha",), "no", "enough_products"), (None, "yes", "approval_not_needed")])
def test_added_choice_needs_page_filters(added, monkeypatch, names, drop, why):
    choose(added, "AGENTS")
    merge(added)
    finished(added, monkeypatch, **({"names": names} if names else {}), control=0, drop=drop)
    shown = run.status()
    assert f"AGENTS Firms that build AI agents: фильтр {why}" in shown and "run.py works" not in shown
    assert "enough_firms" not in shown and "not_shrinking" not in shown


def test_mark_column_is_taken(counted, capsys):
    alter(counted / "rules/questions.yaml", "id: vendor_needs_approval", "id: added")
    alter(counted / "rules/filters.yaml", "column: vendor_needs_approval", "column: added")
    merge(counted)
    assert run.main(["table"]) == 1
    assert "id added уже занято" in capsys.readouterr().err
