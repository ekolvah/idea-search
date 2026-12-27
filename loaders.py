"""Как читать официальные списки отраслей каждой страны."""
import collections
import csv
import io
import re
import zipfile


def as_csv(rows, columns=None):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns or list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


class Stop(Exception):
    """Нарушено правило процесса. Текст видит человек."""


def official_codes(path):
    """Все отрасли официального классификатора: код -> название."""
    import openpyxl
    codes = {}
    for line in openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True):
        code = str(line[1]).strip() if len(line) > 2 and line[1] is not None else ""
        if re.fullmatch(r"\d{3,6}", code):
            # «T» в конце названия — сноска о соглашении трёх стран, приклеенная к слову
            codes[code] = re.sub(r"(?<=[a-z)])T$", "", str(line[2]).strip())
    if not codes:
        raise Stop("в официальном классификаторе не нашлось ни одной отрасли: изменился вид файла")
    return codes


def most_detailed(codes):
    """Самые подробные строки: код, у которого в той же таблице нет более длинного продолжения."""
    parents = {c[:n] for c in codes for n in range(2, len(c))}
    return {c for c in codes if c not in parents}


def records(stream, needed):
    reader = csv.DictReader(stream)
    reader.fieldnames = [f.strip().strip('"').upper() for f in reader.fieldnames or []]
    absent = set(needed) - set(reader.fieldnames)
    if absent:
        raise Stop(f"в файле нет столбцов {sorted(absent)}, есть {reader.fieldnames}")
    for line in reader:
        yield {k: (v or "").strip() for k, v in line.items() if k}


def solo(path, sizes):
    """Фирмы без работников: всего и с выручкой из нужных классов. «S» и «D» — число скрыто."""
    total, capable = {}, {}
    with zipfile.ZipFile(path) as archive:
        name = next(n for n in archive.namelist() if n.lower().endswith((".txt", ".csv", ".dat")))
        with io.TextIOWrapper(archive.open(name), "latin-1", newline="") as stream:
            for r in records(stream, ("ST", "NAICS", "LFO", "RCPTOT_SIZE", "ESTAB_F", "ESTAB")):
                if r["ST"].zfill(2) != "00" or r["LFO"] != "-" or not re.fullmatch(r"\d{3,6}", r["NAICS"]):
                    continue
                count = None if r["ESTAB_F"] in ("S", "D") else int(r["ESTAB"])
                size = r["RCPTOT_SIZE"].zfill(3)
                if size == "001":
                    total[r["NAICS"]] = count
                elif size in sizes:
                    capable.setdefault(r["NAICS"], []).append(count)
    return total, capable


def employers(path, label):
    firms = {}
    labels = set()
    with path.open(encoding="latin-1", newline="") as stream:
        for r in records(stream, ("STATE", "NAICS", "ENTRSIZEDSCR", "FIRM")):
            if r["STATE"].zfill(2) != "00" or not re.fullmatch(r"\d{3,6}", r["NAICS"]):
                continue
            labels.add(r["ENTRSIZEDSCR"])
            if re.search(label, r["ENTRSIZEDSCR"], re.I):
                if r["NAICS"] in firms:
                    raise Stop(f"размер фирмы «{label}» подошёл к двум строкам отрасли {r['NAICS']}")
                firms[r["NAICS"]] = int(r["FIRM"].replace(",", ""))
    if not firms:
        raise Stop(f"не нашёл размер фирмы «{label}», в файле есть: {sorted(labels)}")
    return firms


def build_universe(raw, agreed):
    codes = official_codes(raw / "naics.xlsx")
    sizes = set(agreed["solo_receipt_classes"]["value"])
    total, capable = solo(raw / "solo_now.zip", sizes)
    before, _ = solo(raw / "solo_before.zip", sizes)
    firms = employers(raw / "employers.txt", agreed["employer_size_label"]["value"])
    rows = []
    for code in sorted(most_detailed(total)):
        if code not in codes:
            raise Stop(f"отрасли {code} нет в официальном классификаторе")
        parts = capable.get(code)
        rows.append({
            "code": code, "title": codes[code],
            "solo_low": sum(p or 0 for p in parts) if parts else None,
            "solo_complete": bool(parts) and None not in parts,
            "employer_low": firms.get(code), "employer_complete": code in firms,
            "solo_now": total.get(code), "solo_before": before.get(code),
        })
    return rows


def not_covered(raw, rows):
    """Отрасли классификатора, которых нет в таблице: их не проверяем и говорим об этом вслух."""
    codes = official_codes(raw / "naics.xlsx")
    ours = {r["code"] for r in rows}
    return [{"code": c, "title": codes[c]} for c in sorted(most_detailed(codes))
            if not any(c[:n] in ours for n in range(3, len(c) + 1))]


Loader = collections.namedtuple("Loader", "files build gaps")
US_FILES = ("naics.xlsx", "solo_now.zip", "solo_before.zip", "employers.txt")  # откуда их брать — rules/countries/us.yaml
LOADERS = {"us": Loader(US_FILES, build_universe, not_covered)}  # страна -> имена её файлов и как их читать
