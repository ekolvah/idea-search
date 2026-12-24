"""Решения по правилам. Чистые функции: без сети, файлов и агентов.

Действует расчёт из main на GitHub: если этот файл здесь другой, сбор и расчёт стоят, пока человек не слил PR.
"""
import hashlib
import re
import urllib.parse

YES, NO, UNKNOWN, DISPUTED = "yes", "no", "unknown", "disputed"


def at_least(low, high, threshold):
    """Сравнить с порогом число, о котором известны границы. high=None — верхняя граница неизвестна."""
    if low is not None and low >= threshold:
        return YES
    if high is not None and high < threshold:
        return NO
    return UNKNOWN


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


def stage2(rows, rules):
    """Одни и те же проверки для каждой строки. Отсеивает только доказанное «нет»."""
    t = rules["thresholds"]
    out = []
    for row in rows:
        low, high = capable_firms(row)
        delta = change(row)
        checks = {
            "enough_firms": at_least(low, high, t["min_capable_firms"]["value"]),
            "not_shrinking": UNKNOWN if delta is None else at_least(delta, delta, t["min_change"]["value"]),
        }
        out.append({"code": row["code"], "title": row["title"], "capable_firms": low, "complete": high is not None,
                    "change": None if delta is None else round(delta, 4), **checks, "result": overall(checks)})
    return sorted(out, key=lambda r: (-r["capable_firms"], r["code"]))


def overall(checks):
    if NO in checks.values():
        return NO
    return YES if all(v == YES for v in checks.values()) else UNKNOWN


def shuffled(items, key, seed):
    """Случайный порядок, который нельзя подобрать под ответ: он следует из записанного в правилах слова."""
    return sorted(items, key=lambda item: hashlib.sha256(f"{seed}/{key(item)}".encode()).hexdigest())


def shortlist(results, rules, known=()):
    """Отрасли для этапа 3: прошедшие в случайном порядке, за ними те, где не хватило данных. known — контрольные."""
    waiting = shuffled([r for r in results if r["result"] != NO and r["code"] not in known],
                       lambda r: r["code"], rules["order_seed"]["value"])
    waiting.sort(key=lambda r: r["result"] != YES)
    return waiting[: min(rules["industries"]["value"], rules["stop_after"]["value"])]


def cell(collected, quote_found, verdict):
    """Итог одной клетки. Без найденной цитаты — «неизвестно», при разногласии — «спорно»."""
    if collected["answer"] == UNKNOWN or not quote_found:
        return UNKNOWN
    return collected["answer"] if verdict == collected["answer"] else DISPUTED


def counted(products, rules):
    """Разные сервисы, у которых доказаны все обязательные факты."""
    needed = [f["id"] for f in rules["products"]["facts"] if f["required"]]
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


def unclear(row):
    """До порога не хватило сервисов, о которых страницы ничего не сказали: рынок мог быть, но его не видно."""
    return row["result"] == UNKNOWN and row["products"] + row["unclear"] >= row["threshold"]


def stage3(rows, answers, rules):
    """answers[(код, задание)] -> ответ или список сервисов. Не хватает хоть одной клетки — итога нет ни для кого.

    Порог у каждой отрасли свой: тот, что действовал, когда её собирали.
    """
    questions, extra = rules["questions"], [f["id"] for f in rules["products"]["facts"] if not f["required"]]
    missing = [(r["code"], q) for r in rows for q in ("products", *(q["id"] for q in questions))
               if (r["code"], q) not in answers]
    if missing:
        raise ValueError(f"этап не закрыт, пустых клеток: {len(missing)}, первая: {missing[0]}")
    out = []
    for r in rows:
        paid = counted(answers[r["code"], "products"], rules)
        got = {q["id"]: answers[r["code"], q["id"]] for q in questions}
        stopped = [q["id"] for q in questions if q["stop_on"] is not None and got[q["id"]] == q["stop_on"]]
        enough = YES if len(paid) >= r["threshold"] else UNKNOWN
        out.append({"code": r["code"], "title": r["title"], "capable_firms": r["capable_firms"],
                    "threshold": r["threshold"], "products": len(paid), "named": r["named"], "unclear": r["unclear"],
                    **{f: sum(p["facts"][f]["answer"] == YES for p in paid) for f in extra}, **got,
                    "stopped_by": " ".join(stopped), "result": NO if stopped else enough})
    return sorted(out, key=lambda r: ((YES, UNKNOWN, NO).index(r["result"]), *(-r[f] for f in extra),
                                      -r["capable_firms"], r["code"]))
