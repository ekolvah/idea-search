"""Решения по правилам. Чистые функции: без сети, файлов и агентов.

Действует расчёт из main на GitHub: если этот файл здесь другой, сбор и расчёт стоят, пока человек не слил PR.
"""
import collections
import hashlib
import re
import urllib.parse

from pages import BARRIERS, PROBLEMS

YES, NO, UNKNOWN, DISPUTED = "yes", "no", "unknown", "disputed"
ORDER = (YES, UNKNOWN, NO)
ABSENT = "не собрано"  # клетку не собирали или ответ устарел; «unknown» — собирали, но не доказали


def at_least(low, high, threshold):
    """Сравнить с порогом число, о котором известны границы. high=None — верхняя граница неизвестна."""
    if low is not None and low >= threshold:
        return YES
    if high is not None and high < threshold:
        return NO
    return UNKNOWN


def placed(row, name, rule, added=False):
    """Строка списка с тем, что о ней говорят правила страны."""
    return {**row, "country": name, "label": rule["label"], "classification": rule["classification"],
            "search_sites": rule["search_sites"]["value"], "control": row["code"] in {c["code"] for c in rule["control"]},
            "added": added}


def added(name, rule):
    """Отрасли, которые человек вписал сам: в статистике их нет, поэтому чисел нет тоже."""
    nothing = {**dict.fromkeys(("solo_low", "employer_low", "solo_now", "solo_before")),
               "solo_complete": False, "employer_complete": False}
    return [{**placed({**nothing, "code": item["code"], "title": item["title"]}, name, rule, added=True),
             "classification": f"no {rule['classification']} code,"} for item in rule.get("added", [])]


def capable_firms(row):
    """Границы числа мелких фирм, способных платить: без работников с нужной выручкой + с работниками до порога."""
    low = (row["solo_low"] or 0) + (row["employer_low"] or 0)
    full = row["solo_complete"] and row["employer_complete"]
    return low, (low if full else None)


def change(row):
    """Относительное изменение числа фирм без работников; None, если одного из лет нет."""
    if row["solo_before"] in (None, 0) or row["solo_now"] is None:
        return None
    return row["solo_now"] / row["solo_before"] - 1


def statistics(row):
    """Границы чисел из официальной статистики: столбец -> (не меньше, не больше). None — граница неизвестна."""
    delta = change(row)
    return {"capable_firms": capable_firms(row), "change": (delta, delta)}


def verdict(rule, value):
    """Ответ фильтра. value — границы числа, число доказанного (граница только снизу) или ответ; None — не собрано."""
    if "at_least" in rule:
        return at_least(*(value if isinstance(value, tuple) else (value, None)), rule["at_least"])
    if value not in (YES, NO):
        return UNKNOWN
    return NO if value == rule["drop"] else YES


def by_statistics(row, filters):
    """Что говорят об отрасли фильтры по статистике, без собранных ответов."""
    numbers = statistics(row)
    return overall({f["id"]: verdict(f, numbers[f["column"]]) for f in filters if f["column"] in numbers})


def queue(rows, filters, seed):
    """Очередь на сбор: прошедшие фильтры по статистике, затем неясные, затем не прошедшие.

    Внутри порядок случайный, но подобрать его под ответ нельзя: он следует из записанного в правилах слова.
    """
    return sorted(rows, key=lambda r: (ORDER.index(by_statistics(r, filters)),
                                       drawn(seed, r["code"])))


def drawn(seed, *names):
    """Место в случайном порядке, который каждый раз один и тот же."""
    return hashlib.sha256("/".join((seed, *names)).encode()).hexdigest()


def table(rows, answers, filters, first=()):
    """Все отрасли, ни одна не выпадает. answers[(страна, код)] -> {столбец: ответ или число, None — не собрано}.

    first — столбцы, по которым отрасли с равным итогом стоят раньше.
    """
    out = []
    for row in rows:
        got, numbers = answers[row["country"], row["code"]], statistics(row)
        checks = {f["id"]: verdict(f, {**got, **numbers}[f["column"]]) for f in filters}
        (low, high), (delta, _) = numbers["capable_firms"], numbers["change"]
        out.append({"country": row["country"], "code": row["code"], "title": row["title"], "control": row["control"],
                    "added": row["added"],
                    "capable_firms": low, "complete": high is not None,
                    "change": None if delta is None else round(delta, 4),
                    **{column: ABSENT if value is None else value for column, value in got.items()},
                    **checks, "result": overall(checks)})
    return sorted(out, key=lambda r: (ORDER.index(r["result"]), *(0 if r[f] == ABSENT else -r[f] for f in first),
                                      -r["capable_firms"], r["code"], r["country"]))


def overall(checks):
    if NO in checks.values():
        return NO
    return YES if all(v == YES for v in checks.values()) else UNKNOWN


def outcome(claimed, verdict, recheck):
    """(ответ клетки, почему он такой). Причина None — доказательства нет, и почему, видно по страницам.

    claimed — ответ сборщика, verdict — ответ проверяющего с найденной цитатой, recheck — запись сверяющего.
    """
    if claimed == UNKNOWN or verdict is None:
        return UNKNOWN, None
    if verdict != claimed:
        return DISPUTED, "ответы разошлись"
    if recheck is None:
        return UNKNOWN, "сверяющего не спрашивали"
    if "problem" in recheck:
        return UNKNOWN, "сверяющий не подтвердил"
    if recheck["answer"] != claimed:
        return DISPUTED, "сверяющий не согласен"
    return claimed, "доказано"


def claimed(proof):
    """Что утверждал сборщик. О сервисе он приводит только то, что считает верным, поэтому там всегда «да»."""
    return proof.get("collected", {}).get("answer", YES)


def settled(proof):
    """Итог по записи о доказательстве: ответ и причина."""
    return outcome(claimed(proof), proof.get("verifier"), proof.get("recheck"))


def proofs(cell):
    """Всё, что в клетке доказывали: каждый факт сервиса или работы или сам ответ — (сервис или работа, факт, доказательство)."""
    if "works" in cell:
        return [(w, name, fact) for w in cell["works"] for name, fact in w["facts"].items()]
    if "products" not in cell:
        return [(None, None, cell)]
    return [(p, name, fact) for p in cell["products"] for name, fact in p["facts"].items()]


def counted(products, rules):
    """Разные сервисы, у которых доказаны все обязательные факты."""
    needed = required(rules)
    return distinct([p for p in products if all(p["facts"].get(f, {}).get("answer") == YES for f in needed)])


def distinct(products, known=()):
    """Сервисы без повторов и без тех, что уже есть в known."""
    out = []
    for product in sorted(products, key=lambda p: len(words(p))):
        if not any(same_product(seen, product) for seen in (*known, *out)):
            out.append(product)
    return out


def words(product):
    return re.findall(r"\w+", product["name"].lower())


def same_product(one, two):
    """«Jobber» и «Jobber Grow», «TruckingOffice» и «Trucking Office», «Jobber Core» и «Jobber Grow» с getjobber.com.

    Лишняя склейка («Rent» и «Rent Manager») безопасна: даёт «неизвестно», а не ложное «прошла».
    """
    short, long = sorted((one, two), key=lambda p: len(words(p)))
    a, b = words(short), words(long)
    if any("".join(b[:n]) == "".join(a) for n in range(1, len(b) + 1)):
        return True
    return a[:1] == b[:1] and any(a[0] in site for site in sites(short) & sites(long))


def sites(product):
    return {(urllib.parse.urlsplit(page["url"]).hostname or "").removeprefix("www.")
            for f in product["facts"].values() for page in f.get("pages", [])}


# ---------- ловушки ----------

TRAP_FACT = "customers"  # факт «сервис сделан для этой отрасли»: о нём и спрашивает ловушка


def trap_pairs(cards, seed):
    """Ловушки: сервис, доказанный для одной отрасли, и далёкая отрасль, где его искали и не назвали.

    cards — сервисы по коду отрасли. Сначала по одной паре на каждый сервис, потом вторые.
    """
    named, out = [(code, p) for code in sorted(cards) for p in cards[code]], []
    for code, product in named:
        fact = product["facts"].get(TRAP_FACT, {})
        if fact.get("answer") != YES or any(same_product(product, p) for _, p in named if p is not product):
            continue
        # первые две цифры те же — отрасли соседние, один сервис может честно обслуживать обе
        far = sorted((drawn(seed, product["name"], other), other) for other in cards if other[:2] != code[:2])
        out += [(turn, place, {"product": product["name"], "made_for": code, "asked_about": other, "url": fact["pages"][-1]["url"]})
                for turn, (place, other) in enumerate(far)]
    return [pair for *_, pair in sorted(out, key=lambda item: item[:2])]


def trapped(asked, agreed):
    """Сколько ловушек задано и сколько раз им поверили. Способ поверил, если «да» ответили оба, даже без годной цитаты."""
    said = [(t["verifier"]["answer"], t["recheck"]["answer"]) for t in asked if "recheck" in t]
    return {"traps": agreed["traps"]["value"], "traps_allowed": agreed["traps_allowed"]["value"], "asked": len(said),
            "fooled": said.count((YES, YES)), "fooled_verifier": sum(first == YES for first, _ in said),
            "fooled_recheck": sum(second == YES for _, second in said)}


def believed(asked):
    """Кто и чему поверил. По цитатам видно, ошиблись судьи или сервис честно обслуживает обе отрасли."""
    return [f"{t['product']} и {t['asked_about']}, поверил {who}: «{t[role]['quote']}» {t['page']['url']}"
            for t in asked for role, who in (("verifier", "проверяющий"), ("recheck", "сверяющий"))
            if t.get(role, {}).get("answer") == YES]


# ---------- что дальше ----------

def opened(everyone, agreed, judged):
    """Отрасли, по которым разрешён сбор: контрольные, первые из очереди каждой страны и, когда способ принят, вписанные.

    judged — итог trials.
    """
    out = []
    for name, found in judged.items():
        ours = [r for r in everyone if r["country"] == name]
        waiting = queue([r for r in ours if not r["control"] and not r["added"]], agreed["filters"], agreed["order_seed"]["value"])
        out += [r for r in ours if r["control"]] + waiting[: found["open"]]
        out += [r for r in ours if r["added"] and found["accepted"]]
    return out


def trials(agreed, made, cells, traps):
    """Итог trial по каждой стране и её строки таблицы: все (rows) и те, где собраны ответы на все вопросы (full)."""
    out = {}
    for name in agreed["countries"]:
        rows = [r for r in made if r["country"] == name]
        full = [r for r in rows if ABSENT not in r.values()]
        out[name] = {**trial(name, agreed, rows, full, cells, traps[name]), "rows": rows, "full": full}
    return out


def trial(name, agreed, rows, full, cells, traps=((), 0)):
    """Годен ли способ по ответам одной страны: числа, причина остановки и сколько отраслей открыто сверх контрольных.

    rows — строки таблицы, full — те из них, где собрано всё, cells[(страна, код, вопрос)] — действующие ответы,
    traps — действующие ловушки и число пар, о которых ещё не спрашивали.
    """
    control, others = [r for r in rows if r["control"]], [r for r in rows if not r["control"] and not r["added"]]
    allowed = min(agreed["countries"][name]["open"]["value"], len(others))
    first = min(agreed["probe"]["value"], allowed)
    collected = all(r in full for r in control) and sum(r in full for r in others) >= first
    checked = [(question, proof) for (country, _, question), cell in cells.items() if country == name
               for *_, proof in proofs(cell) if proof.get("recheck")]
    missed = [(question, claimed(proof)) for question, proof in checked if proof["recheck"]["answer"] != claimed(proof)]
    unproven = sum(settled(proof)[0] != claimed(proof) for _, proof in checked)
    out = {"control": len(control), "live": sum(enough(r, agreed) for r in control),
           "wanted": agreed["control_pass"]["value"], "checked": len(checked), "missed": len(missed),
           "unquoted": unproven - len(missed),  # сверяющий согласен, но его цитата не прошла проверку программы
           "limit": max(agreed["misses_allowed"]["value"], len(checked) // agreed["facts_per_miss"]["value"]),
           "stops": sum(answer in rejecting(agreed) for answer in missed),
           "stop_limit": agreed["stop_misses_allowed"]["value"], **trapped(traps[0], agreed)}
    out["possible"] = out["asked"] + traps[1]
    # отрасль без карточки сервисов ещё может оказаться живой
    hope = sum(r["products"] == ABSENT for r in control)
    problem = broken(out, hope)
    accepted = collected and not problem and out["asked"] >= out["traps"]
    return {**out, "problem": problem, "accepted": accepted, "open": allowed if accepted else first}


def broken(found, hope):
    """Почему способ не годен; None — причин нет. Общее число расхождений больше предела — предупреждение, оно в measured."""
    if found["live"] + hope < found["wanted"]:
        return (f"контрольных отраслей с нужным числом сервисов не больше {found['live'] + hope}, надо {found['wanted']}: "
                "сбор не узнаёт живой рынок")
    if found["stops"] > found["stop_limit"]:
        return f"расхождений в отсеивающих ответах {found['stops']}, предел {found['stop_limit']}"
    if found["fooled"] > found["traps_allowed"]:
        return f"способ поверил ловушкам {found['fooled']} из {found['asked']}, предел {found['traps_allowed']}"
    return None


def rejecting(agreed):
    """Ответы, которые отсеивают отрасль: (вопрос, ответ)."""
    return {(f["column"], f["drop"]) for f in agreed["filters"] if "drop" in f}


def advice(name, found):
    """Что сказать о стране, где способ не годен."""
    return f"{name}: {found['problem']}. Дальше: чиним способ, новые отрасли не открываем"


def reason(cell):
    """Почему такой ответ. Преграда важнее остального: на закрытой странице доказательство могло быть."""
    judged = settled(cell)[1]
    if judged:
        return judged
    if cell.get("products") == [] or claimed(cell) == UNKNOWN:
        searches, opened = cell["trace"]["searches"], cell["trace"]["opened"]
        if not searches:
            return "агент не искал"
        if not all(s["ok"] for s in searches):
            return "не нашли, но часть поисков сорвалась"
        if not opened:
            return "агент искал, но страниц не открывал"
        # переадресацию на другой сайт (3xx) агенту не открывают: страницу он не видел
        read = all(200 <= (o["code"] or 0) < 300 for o in opened)
        return "искали, не нашли" if read else "не нашли, но часть страниц агенту не открылась"
    return min((p["problem"] for p in cell["pages"]), key=PROBLEMS.index, default="ответ без ссылок")


def bills(cell):
    """Всё оплаченное в клетке: сборщик, сопоставитель, судьи и их осечки."""
    judged = [record for *_, fact in proofs(cell) for record in (*fact["pages"], fact["recheck"] or {})]
    return [cell["trace"], cell.get("match") or {}, *judged, *(t for r in judged for t in r.get("lost", []))]


def unclear_number(products, agreed):
    """Тариф уже засчитанного сервиса и повтор неясного рынка не добавляют."""
    return len(distinct([p for p in products if is_unclear(p, agreed)], counted(products, agreed)))


def is_unclear(product, agreed):
    """Сервис не засчитан не потому, что не подходит: страница не открылась или на ней не нашлось цены."""
    facts = [product["facts"][f] for f in required(agreed) if f in product["facts"]]
    return facts[-1]["answer"] == UNKNOWN and (len(facts) > 1 or reason(facts[-1]) in BARRIERS)


def next_step(name, found, empty, outside, chosen=None):
    """Что собрано по стране и что дальше. found — итог trials, empty — число пустых клеток, outside — отраслей вне списка,
    chosen — что делать с выбранной отраслью, если человек её выбрал."""
    made, full = found["rows"], found["full"]
    extra = sum(r["added"] for r in made)
    shown = (f"{name}: в списке {len(made)}, вне списка {outside}, открыто {found['open']} и контрольных "
             f"{found['control']}{f', вписано человеком {extra}' if extra else ''}, собрано {len(full)}. ")
    wait = unready(name, found, empty)
    if wait:
        return shown + wait
    if chosen:
        return shown + f"Проба принята: {measured(found)}. {chosen}"
    if len(full) < len(made):
        return shown + (f"Проба принята: {measured(found)}. Дальше: открыть следующие — PR с новым числом open в "
                        f"{COUNTRIES}{name}.yaml")
    return shown + (f"Собрано всё: {measured(found)}. Отрасли для следующего шага выбирает человек: "
                    "results/industries.csv")


def unready(name, found, empty):
    """Почему к следующему этапу рано и что сделать; None — открытые отрасли собраны и проба принята."""
    if found["problem"]:
        return advice(name, found)
    short = found["asked"] < found["traps"]
    if short and found["possible"] >= found["traps"]:  # раньше пустых клеток: негодных судей узнаём до оплаты пробы
        return f"Пустых клеток: {empty}, {measured(found)}. Дальше: python run.py traps"
    if empty:
        return f"Пустых клеток: {empty}, {measured(found)}. Дальше: python run.py collect"
    return too_few(name, found, empty) if short else None


def unusable(name, code, found, agreed):
    """Почему работы выбранной отрасли собирать нельзя; None — можно. О вписанной статистика молчит, её фильтры не требуем."""
    row = next((r for r in found["rows"] if r["code"] == code), None)
    if row is None:
        why = "её нет в списке отраслей"
    elif row not in found["full"]:
        why = "она не собрана"
    else:
        why = ", ".join(f"фильтр {f['id']} — {row[f['id']]}" for f in agreed["filters"]
                        if row[f["id"]] != YES and not (row["added"] and f["column"] in ORIGINS))
    return f"{why}. Дальше: PR с другой отраслью в {COUNTRIES}{name}.yaml, chosen" if why else None


def too_few(name, found, empty):
    """Что делать, если пар на все ловушки не хватает. Новые пары дают только новые карточки."""
    more = "python run.py collect" if empty else (
        f"PR, где больше и probe в {RULES[0]}, и open в {COUNTRIES}{name}.yaml или где traps меньше")
    return f"ловушек {found['possible']}, надо {found['traps']}. Дальше: {more}"


def measured(found):
    over = " превышен" if found["missed"] > found["limit"] else ""
    traps = (f"; ловушек задано {found['asked']} из {found['traps']}, поверили: способ {found['fooled']} "
             f"(предел {found['traps_allowed']}), проверяющий {found['fooled_verifier']}, "
             f"сверяющий {found['fooled_recheck']}") if found["traps"] else ""
    return (f"сверено ответов {found['checked']}, расхождений {found['missed']}, предел {found['limit']}{over}, "
            f"согласен без цитаты {found['unquoted']}{traps}")


def cost(traces):
    return sum(t.get("cost_usd") or 0 for t in traces)


def enough(row, agreed):
    """Прошла ли отрасль фильтр по числу сервисов: по нему судим о способе на контрольных отраслях."""
    return all(row[f["id"]] == YES for f in agreed["filters"] if f["column"] == "products")


# ---------- правила: что в них должно быть ----------

RULES = ("rules/questions.yaml", "rules/filters.yaml")
COUNTRIES = "rules/countries/"  # по файлу на страну, имя файла — её код
STATISTICS, ESTIMATE, PAGE, GUESS = KINDS = (
    "официальная статистика", "расчёт с предположением", "страница с цитатой", "порог-предположение")
TEXT, NUMBER = (str,), (int,)
ORIGINS = ("capable_firms", "complete", "change")
CARD_COLUMNS = {  # столбцы карточки сервисов: вид и что это за число
    "products": (PAGE, "разные сервисы, у которых доказаны все обязательные факты; их может быть больше"),
    "products_at_limit": (ESTIMATE, "True — агент назвал разрешённый max: список мог быть длиннее"),
    "named": (ESTIMATE, "сколько сервисов назвал агент, без проверки"),
    "unclear": (ESTIMATE, "не засчитаны, потому что страница не открылась или на ней не нашлось цены")}
OWN_COLUMNS = ("country", "code", "title", "control", "added", *ORIGINS, *CARD_COLUMNS, "result")
LEAST = {"probe": 1, "misses_allowed": 0, "facts_per_miss": 1, "stop_misses_allowed": 0, "traps": 0,
         "traps_allowed": 0}  # меньше нельзя
VALUES = {**dict.fromkeys(("model", "recheck_model", "order_seed"), TEXT),
          **dict.fromkeys(("control_pass", *LEAST, "searches_per_cell"), NUMBER)}
SETTINGS = {
    **{f"{name}.value": kinds for name, kinds in VALUES.items()}, **{f"{name}.why": TEXT for name in VALUES},
    "products.id": TEXT, "products.ask": TEXT, "products.max": NUMBER, "products.searches": NUMBER,
    "products.facts": (list,), "questions": (list,)}
QUESTION = dict.fromkeys(("id", "ask", "yes", "no"), TEXT)
FACT = {**QUESTION, "required": (bool,)}
COUNTRY = {
    "list_files": (list,), "solo_receipt_classes.value": (list,), "open.value": NUMBER, "control": (list,),
    **dict.fromkeys(("label", "classification", "client", "employer_size_label.value", "employer_size_label.why",
                     "solo_receipt_classes.why", "open.why", "search_sites.value", "search_sites.why"), TEXT),
    **{f"origins.{column}.{part}": TEXT for column in ORIGINS for part in ("kind", "source")}}


def required(agreed):
    """Обязательные факты: без любого из них сервис не засчитан."""
    return [f["id"] for f in agreed["products"]["facts"] if f["required"]]


def extras(agreed):
    """Необязательные факты о сервисе: у каждого свой столбец с числом сервисов, где он доказан."""
    return [f["id"] for f in agreed["products"]["facts"] if not f["required"]]


def validated(found, countries):
    """Правила одним словарём. Ошибка в них останавливает программу с названием файла и поля."""
    asked, filters = (found.pop(name) for name in RULES)
    need(RULES[0], asked, SETTINGS)
    if asked["recheck_model"]["value"] == asked["model"]["value"]:
        raise ValueError(f"{RULES[0]}: в поле recheck_model.value та же модель, что в model.value")
    for name, least in LEAST.items():
        if asked[name]["value"] < least:
            raise ValueError(f"{RULES[0]}: в поле {name}.value число меньше {least}")
    card = asked["products"]
    for place, items, fields in ((f"{RULES[0]}, products.facts", card["facts"], FACT),
                                 (f"{RULES[0]}, questions", asked["questions"], QUESTION)):
        for item in items:
            need(place, item, fields)
    trap_rules(asked)
    extra, questions = extras(asked), [q["id"] for q in asked["questions"]]
    unique(f"{RULES[0]}, products.facts", "id", [f["id"] for f in card["facts"]])
    unique(RULES[0], "id", [*OWN_COLUMNS, *extra, *questions])
    need(RULES[1], filters, {"filters": (list,)})
    for item in filters["filters"]:
        need(f"{RULES[1]}, filters", item, dict.fromkeys(("id", "column", "why"), TEXT))
        place = f"{RULES[1]}, {item['id']}"
        if ("at_least" in item) == ("drop" in item):
            raise ValueError(f"{place}: нужно ровно одно из полей at_least и drop")
        need(place, item, {"at_least": (int, float)} if "at_least" in item else {"drop": TEXT})
        if item.get("drop", YES) not in (YES, NO):
            raise ValueError(f"{place}: в поле drop может быть только yes или no")
        fit = ("capable_firms", "change", "products", *extra) if "at_least" in item else questions
        if item["column"] not in fit:
            raise ValueError(f"{place}: в поле column столбец {item['column']}, а подходят только {', '.join(fit)}")
    unique(RULES[1], "id", [*OWN_COLUMNS, *extra, *questions, *(f["id"] for f in filters["filters"])])
    if not any(f["column"] == "products" for f in filters["filters"]):
        raise ValueError(f"{RULES[1]}: нет фильтра по столбцу products, а по нему проверяем контрольные отрасли")
    for name, value in found.items():
        country(name, value, countries)
        if len(value["control"]) < asked["control_pass"]["value"]:
            raise ValueError(f"{name}: control короче, чем требует control_pass в {RULES[0]}")
    return {**asked, **filters, "countries": {code_of(name): value for name, value in found.items()}}


def trap_rules(asked):
    """Включённые ловушки должны уметь остановить сбор, и факт, о котором они спрашивают, должен быть доказан у каждого сервиса."""
    number, allowed = asked["traps"]["value"], asked["traps_allowed"]["value"]
    if number and allowed >= number:
        raise ValueError(f"{RULES[0]}: в поле traps_allowed.value число {allowed}, а должно быть меньше traps.value: {number}")
    if number and TRAP_FACT not in required(asked):
        raise ValueError(f"{RULES[0]}, products.facts: ловушкам нужен обязательный факт {TRAP_FACT}")


def code_of(name):
    return name.removeprefix(COUNTRIES).removesuffix(".yaml")


def country(name, agreed, countries):
    if not re.fullmatch(COUNTRIES + r"[a-z]+\.yaml", name):
        raise ValueError(f"{name}: программа не знает такого файла правил")
    if code_of(name) not in countries:
        raise ValueError(f"{name}: программа не умеет читать список отраслей страны {code_of(name)}")
    need(name, agreed, COUNTRY)
    for item in agreed["list_files"]:
        need(f"{name}, list_files", item, dict.fromkeys(("file", "what", "page", "url"), TEXT))
    files, known = [item["file"] for item in agreed["list_files"]], countries[code_of(name)].files
    unique(f"{name}, list_files", "file", files)
    odd = {*files} ^ {*known}
    if odd:
        file = min(odd)
        raise ValueError(f"{name}, list_files: {'нет файла' if file in known else 'программа не читает файл'} {file}")
    for column in ORIGINS:
        if agreed["origins"][column]["kind"] not in KINDS:
            raise ValueError(f"{name}: в поле origins.{column}.kind может быть только: {', '.join(KINDS)}")
    for item in agreed["control"]:
        need(f"{name}, control", item, dict.fromkeys(("code", "name", "product", "source"), TEXT))
    unique(f"{name}, control", "code", [item["code"] for item in agreed["control"]])
    if "added" in agreed:
        need(name, agreed, {"added": (list,)})
        for item in agreed["added"]:
            need(f"{name}, added", item, dict.fromkeys(("code", "title", "why"), TEXT))
            if not re.fullmatch("[A-Z]+", item["code"]):
                raise ValueError(f"{name}, added: код {item['code']} должен быть из заглавных латинских букв")
        unique(f"{name}, added", "code", [item["code"] for item in agreed["added"]])
    if "chosen" in agreed:
        need(f"{name}, chosen", agreed["chosen"], {"code": TEXT, "why": TEXT})


def need(place, item, fields):
    """Обязательные поля и их вид. Пустое поле — то же, что пропущенное; yes и no без кавычек YAML читает как bool."""
    for field, kinds in fields.items():
        value = item
        for part in field.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        named = f" у {item['id']}" if isinstance(item, dict) and item.get("id") else ""
        if value is None:
            raise ValueError(f"{place}: нет поля {field}{named}")
        if type(value) not in kinds:
            raise ValueError(f"{place}: в поле {field}{named} значение не того вида: {value!r}")


def unique(place, field, names):
    for name, number in collections.Counter(names).items():
        if number > 1:
            raise ValueError(f"{place}: {field} {name} уже занято")


def columns(agreed):
    """Происхождение каждого столбца таблицы: вид и источник."""
    out = []
    for name, rule in agreed["countries"].items():
        own = f"{COUNTRIES}{name}.yaml"
        files, searched = f"{own}, list_files", f"; где искали: {own}, search_sites"
        listed = f"{rule['classification']}: {files}; что загружено — data/{name}/sources.json"
        listed += f"; вписанные человеком: {own}, added" if "added" in rule else ""
        found = {"country": (GUESS, own), "code": (STATISTICS, listed), "title": (STATISTICS, listed),
                 "control": (GUESS, f"{own}, control"), "added": (GUESS, f"{own}, added"),
                 **{column: (origin["kind"], f"{origin['source']} Файлы: {files}")
                    for column, origin in rule["origins"].items()},
                 **{column: (kind, f"{RULES[0]}, products: {what}{searched}")
                    for column, (kind, what) in CARD_COLUMNS.items()},
                 **{f: (PAGE, f"{RULES[0]}, products.{f}: у скольких сервисов доказан{searched}")
                    for f in extras(agreed)},
                 **{q["id"]: (PAGE, f"{RULES[0]}, {q['id']}{searched}") for q in agreed["questions"]},
                 **{f["id"]: (GUESS, f"{RULES[1]}, {f['id']}") for f in agreed["filters"]},
                 "result": (GUESS, f"{RULES[1]}: все фильтры вместе")}
        out += [{"country": name, "column": column, "kind": kind, "source": " ".join(source.split())}
                for column, (kind, source) in found.items()]
    return out
