"""Общие для тестов выдуманные данные: список отраслей, агент, который отвечает по сценарию, и человек, нажавший Merge."""
import csv
import hashlib
import re
import shutil
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest
import yaml

HOME = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HOME))
import decide  # noqa: E402
import run  # noqa: E402

HEAD = "ST,NAICS,LFO,RCPTOT_SIZE,ESTAB_F,ESTAB,RCPTOT_N_F,RCPTOT_F,RCPTOT"


def solo_zip(path, totals, hidden=()):
    lines = [HEAD, "00,00,-,001,,999999,,,1"]
    for code, count in totals.items():
        lines += [f"00,{code},-,001,,{count},,,1", f"00,{code},S,001,,{count},,,1",
                  f"00,{code},-,122,{'S' if code in hidden else ''},{0 if code in hidden else count // 2},,,1"]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("nonemp.txt", "\n".join(lines) + "\n")


class Memory:
    """Ветка evidence без git: помнит, какие файлы каждый запуск отправил. closed — не читается, refused — не принимает."""

    def __init__(self, folder):
        self.folder, self.closed, self.refused = folder, False, False
        self.sent, self.titles, self.received, self.known = [], [], 0, {}

    def receive(self):
        if self.closed:
            raise run.Stop("ветка закрыта")
        self.received += 1

    def send(self, title="Ответы"):
        here = {p.relative_to(self.folder).as_posix(): p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        fresh = sorted(name for name, text in here.items() if self.known.get(name) != text)
        if not fresh:
            return
        if self.refused:
            raise run.Stop("не принято")
        self.known = here
        self.sent.append(fresh)
        self.titles.append(title)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "ROOT", tmp_path)
    memory = Memory(tmp_path / "evidence")
    monkeypatch.setattr(run, "store", lambda: memory, raising=False)
    shutil.copytree(HOME / "rules", tmp_path / "rules")
    choose(tmp_path, None)  # выбранной отрасли в выдуманном списке нет
    add(tmp_path, None)
    # большинство тестов не о приёмке пробы: без этого сбор остановился бы на первой же контрольной без сервисов
    alter(tmp_path / "rules/questions.yaml", "control_pass:\n  value: 3", "control_pass:\n  value: 0")
    alter(tmp_path / "rules/questions.yaml", "traps:\n  value: 60", "traps:\n  value: 0")  # ловушкам нужны свои сервисы: test_traps.py
    for name in run.PROGRAM:
        shutil.copy(HOME / name, tmp_path)
    monkeypatch.setattr(run, "refresh", lambda: None)
    monkeypatch.setattr(run, "in_main", lambda name: (tmp_path / "main" / name).read_bytes()
                        if (tmp_path / "main" / name).exists() else None)
    monkeypatch.setattr(run, "main_names", lambda: sorted(
        p.relative_to(tmp_path / "main").as_posix() for p in (tmp_path / "main/rules").rglob("*.yaml")))
    raw = tmp_path / "data/raw/us"
    raw.mkdir(parents=True)
    book = openpyxl.Workbook()
    for line in [(None, "Code", "Title"), (None, 561, "ServicesT"), (None, 5617, "Building servicesT"),
                 (None, 56172, "Cleaning"), (None, 56173, "Lawn"), (None, 611, "Teaching"), (None, 111, "Farms"),
                 (None, 238, "Building trades"), (None, 711, "Arts")]:
        book.active.append(line)
    book.save(raw / "naics.xlsx")
    now = {"561": 1, "5617": 1, "56172": 100000, "56173": 80000, "611": 30000, "238": 90000, "711": 60000}
    solo_zip(raw / "solo_now.zip", now, hidden={"711"})
    solo_zip(raw / "solo_before.zip", {**now, "238": 200000})
    firms = {"56172": 1000, "56173": 500, "611": 100, "238": 5000}
    (raw / "employers.txt").write_text("STATE,NAICS,ENTRSIZE,FIRM,ENTRSIZEDSCR\n" + "".join(
        f'00,{c},33,{n},05: <20\n00,{c},37,{n + 9},08: <500\n' for c, n in firms.items()), "latin-1")
    listed = yaml.safe_load((tmp_path / "rules/countries/us.yaml").read_text("utf8"))["list_files"]
    run.write_json(tmp_path / "data/us/sources.json", {
        item["file"]: {"url": item["url"], "sha256": hashlib.sha256((raw / item["file"]).read_bytes()).hexdigest()}
        for item in listed})
    return tmp_path


def merge(project):
    """Человек нажал Merge: правила и программа из папки попали в main."""
    (project / "main").mkdir(exist_ok=True)
    shutil.rmtree(project / "main/rules", ignore_errors=True)
    shutil.copytree(project / "rules", project / "main/rules")
    for name in run.PROGRAM:
        shutil.copy(project / name, project / "main")


@pytest.fixture
def counted(project):
    merge(project)
    run.load()
    run.table()
    assert run.check() == []
    return project


def trace(searches=(True,), opened=()):
    return {"models": ["model-1"], "cost_usd": 0.5,
            "searches": [{"query": "software price", "ok": ok} for ok in searches],
            "opened": [{"url": "https://example.com/a", "code": code} for code in opened]}


QUOTE = "this product costs $10 every month"


RECHECKER = "claude-opus-5-6"  # recheck_model в rules/questions.yaml: сверяющего видно только по модели


def fake_agent(answer="yes", verdict="yes", names=("Alpha",), recheck=None, **seen):
    """Сборщик, у которого answer="unknown", ничего не нашёл: и карточка у него пустая. Сверяющий без своего ответа
    (recheck=None) повторяет проверяющего."""
    def agent(prompt, tools, schema, model):
        if not tools:
            said = recheck if model == RECHECKER and recheck else verdict
            return {"answer": said, "quote": QUOTE}, trace(searches=())
        if "products" not in schema["properties"]:
            return {"answer": answer, "urls": ["https://example.com/a"]}, trace(**seen)
        facts = [f["id"] for f in run.rules()["products"]["facts"]]
        found = [] if answer == "unknown" else names
        return {"products": [{"name": n, **{f: ["https://example.com/a"] for f in facts}} for n in found]}, trace(**seen)
    return agent


@pytest.fixture
def questions_first(monkeypatch):
    """Первым в очереди вопрос, а не карточка: эти проверки — об одном ответе."""
    monkeypatch.setattr(run, "tasks", lambda agreed: [*agreed["questions"], agreed["products"]])


@pytest.fixture
def answered(counted, monkeypatch):
    monkeypatch.setattr(run, "agent", fake_agent())
    monkeypatch.setattr(run, "page_text", lambda url: f"Well, {QUOTE}. Bye. Alpha")
    run.collect(1)
    return counted


def alter(path, old, new):
    text = path.read_text("utf8")
    assert old in text
    path.write_text(text.replace(old, new, 1), "utf8", newline="\n")


NAMES = ("Alpha", "Beta", "Gamma", "Delta", "Epsilon")


def product(name, site="example.com", **answers):
    facts = {"customers": "yes", "price": "yes", "small_team": "unknown", "complaint": "unknown", **answers}
    return {"name": name, "facts": {f: {"answer": a, "pages": [{"url": f"https://{site}/{f}"}]} for f, a in facts.items()}}


def choose(project, code):
    """Записать выбранную отрасль в правила страны; None — убрать запись. Действует после merge."""
    path = project / "rules/countries/us.yaml"
    text = re.sub(r"(?m)^chosen:\n(?:(?: .*)?\n)+", "", path.read_text("utf8"))
    path.write_text(text + (f'\nchosen:\n  code: "{code}"\n  why: проверка\n' if code else ""), "utf8", newline="\n")


def add(project, code):
    """Вписать в правила страны отрасль, которой нет в списке; None — убрать вписанные. Действует после merge."""
    path = project / "rules/countries/us.yaml"
    text = re.sub(r"(?m)^added:\n(?:(?: .*)?\n)+", "", path.read_text("utf8"))
    entry = f'\nadded:\n  - code: "{code}"\n    title: Firms that build AI agents\n    why: проверка\n'
    path.write_text(text + (entry if code else ""), "utf8", newline="\n")


def limits(project, control=0, drop="yes"):
    """Сколько контрольных отраслей должно пройти и какой ответ отсеивает отрасль."""
    alter(project / "rules/questions.yaml", "control_pass:\n  value: 0", f"control_pass:\n  value: {control}")
    alter(project / "rules/filters.yaml", 'drop: "yes"', f'drop: "{drop}"')
    merge(project)


def answering(monkeypatch, names=NAMES, **said):
    monkeypatch.setattr(run, "agent", fake_agent(names=names, **said))
    monkeypatch.setattr(run, "page_text", lambda url: " ".join((QUOTE, *NAMES)))


def finished(project, monkeypatch, names=NAMES, control=2, drop="no"):
    """Собрано всё, что открыто правилами. Контрольных отраслей в выдуманном списке две."""
    answering(monkeypatch, names)
    limits(project, control, drop)
    run.collect(100)
    assert run.check() == []


def opened(agreed=None):
    """Отрасли, открытые правилами и собранными ответами."""
    agreed = agreed or run.rules()
    return decide.opened(run.universe(agreed), agreed, run.trials(agreed, run.current_cells(agreed)))


def empty_cells():
    agreed = run.rules()
    ours = run.current_cells(agreed)
    return set(run.unfilled(agreed, ours, run.trials(agreed, ours)))


def open_only(project, number, probe=3):
    alter(project / "rules/countries/us.yaml", "open:\n  value: 3", f"open:\n  value: {number}")
    alter(project / "rules/questions.yaml", "probe:\n  value: 3", f"probe:\n  value: {probe}")
    merge(project)


def others(agreed=None):
    """Открытые отрасли, кроме контрольных."""
    return [r["code"] for r in opened(agreed) if not r["control"]]


def rows_of(project, name):
    """Строки записанного файла итогов."""
    with (project / f"results/{name}.csv").open(encoding="utf8", newline="") as file:
        return list(csv.DictReader(file))


def facts_file(project):
    return rows_of(project, "answers")


# ---------- работы выбранной отрасли ----------

WORK_QUOTE = "firms pay $300 for this work and spend 5 hours on it"
FACTS = ("pays", "time")
FIVE = ("Sending invoices", "Booking visits", "Training cleaners", "Ordering supplies", "Washing cloths")


class Crew:
    """Агенты по сценарию. passes — что сборщик назовёт в каждом проходе: работа -> факты, для которых он нашёл страницы.
    same — новое имя -> известное: так ответит сопоставитель. broken — роль, у которой каждый запуск сорвётся."""

    def __init__(self, *passes, same=(), broken=None, quote=WORK_QUOTE):
        self.passes, self.same, self.broken, self.quote, self.asked = list(passes), dict(same), broken, quote, []

    def __call__(self, prompt, tools, schema, model):
        role = "сборщик" if tools else "судья" if "quote" in schema["properties"] else "сопоставитель"
        self.asked.append((role, prompt))
        if role == self.broken:
            raise run.AgentFailed("обрыв", [trace(searches=())])
        if role == "сборщик":
            return {"works": [{"name": name, **{f: [f"https://example.com/{f}"] if f in found else [] for f in FACTS}}
                              for name, found in self.passes.pop(0).items()]}, trace()
        if role == "судья":
            return {"answer": "yes", "quote": self.quote}, trace(searches=())
        listed = {key: name for key, name in re.findall(r"(?m)^([KN]\d+)\. (.+)$", prompt)}
        known = {name: key for key, name in listed.items() if key[0] == "K"}
        return {key: known.get(self.same.get(name), "new") for key, name in listed.items() if key[0] == "N"}, trace(searches=())

    def prompts(self, role):
        return [prompt for who, prompt in self.asked if who == role]


def hire(monkeypatch, *passes, **how):
    crew = Crew(*passes, **how)
    monkeypatch.setattr(run, "agent", crew)
    monkeypatch.setattr(run, "page_text", lambda url: f"They say {crew.quote}. Bye.")
    return crew


@pytest.fixture
def chosen(counted, monkeypatch):
    """Все отрасли собраны, выбрана 56172: она прошла все фильтры."""
    finished(counted, monkeypatch)
    choose(counted, "56172")
    merge(counted)
    return counted


def collected(monkeypatch, *passes, **how):
    """Собрать столько проходов, сколько дано сборщику."""
    crew = hire(monkeypatch, *passes, **how)
    for _ in passes:
        assert run.main(["works"]) == 0
    return crew


def proven(*names):
    return dict.fromkeys(names, FACTS)


def edit(project, change, name="questions"):
    """Правка файла правил, попавшая в main."""
    path = project / f"rules/{name}.yaml"
    rules = yaml.safe_load(path.read_text("utf8"))
    change(rules)
    path.write_text(yaml.safe_dump(rules, allow_unicode=True, sort_keys=False), "utf8", newline="\n")
    merge(project)


UNUSABLE = [("99999", "нет в списке"), ("238", "not_shrinking"), ("711", "enough_firms"), ("closed", "не собрана")]


def choose_unusable(project, monkeypatch, code):
    """Собрать пробу и выбрать отрасль, для которой работы собирать нельзя. closed — ещё не открытая, early — проба не собрана."""
    if code == "early":
        choose(project, "56172")
        merge(project)
        return "56172"
    open_only(project, 3 if code in ("238", "711") else 1)
    finished(project, monkeypatch)
    if code == "closed":
        code = next(c for c in ("238", "711") if c not in others())
    choose(project, code)
    merge(project)
    return code


def price(capsys):
    """Цена всех действующих ответов, как её печатает reasons."""
    capsys.readouterr()
    assert run.main(["reasons"]) == 0
    return float(re.search(r"цена: \$([\d.]+)", capsys.readouterr().out)[1])
