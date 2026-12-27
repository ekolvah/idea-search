"""Чтение веб-страниц: скачать, достать текст и ссылки из скриптов, найти на странице название и цитату.

Чему страница доказательство, решает не этот файл, а run.py. Почему страница ничего не доказала — причины ниже.
"""
import html
import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

PAGE_BYTES = 10_000_000
MENU = "\n\n<menu>\n"  # отделяет эти ссылки от текста. В самом тексте переводов строки нет, совпасть он не может
QUOTE_WORDS = 5
ROBOT_PAGE = 3000  # проверка на робота — короткая страница; длинная может просто упоминать капчу
SHORT_PAGE = 200  # меньше знаков — страница без содержания: заглушка или текст, который рисует скрипт

# Почему страница ничего не доказала. BARRIERS — преграды: доказательство на ней могло быть, но его не прочитали.
CLOSED, MISSING, BROKEN = "сайт закрыт", "страницы нет", "страница не открылась"
EMPTY, NOT_TEXT, TOO_BIG = "страница пустая", "не текст, а файл", "страница слишком большая"
CUT, SHORT_QUOTE = "прочитано только начало", "цитата слишком короткая"
NO_QUOTE, SILENT = "цитаты на странице нет", "страница не отвечает на вопрос"
NOT_NAMED, INCOMPLETE = "сервис на странице не назван", "в цитате нет суммы и периода"
BARRIERS = (CLOSED, MISSING, BROKEN, EMPTY, NOT_TEXT, TOO_BIG, CUT)
PROBLEMS = (*BARRIERS, SHORT_QUOTE, NO_QUOTE, INCOMPLETE, SILENT, NOT_NAMED)
ROBOT = re.compile(r"(?i)\b(complete|solve|enter)\W+(\w+\W+){0,3}captcha|"
                   r"verify (that )?you are (a )?human|you are not a (ro)?bot|unusual traffic")


class Unreadable(Exception):
    """Страницу не удалось прочитать. Первый аргумент — причина из PROBLEMS, второй — подробность."""


def page_text(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("не веб-адрес")
    for info in socket.getaddrinfo(parts.hostname, None):
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError("адрес внутри домашней сети")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research reader)"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            kind, body = response.headers.get_content_type(), response.read(PAGE_BYTES + 1)
    except urllib.error.HTTPError as error:
        known = {**dict.fromkeys((401, 402, 403, 407, 429, 451), CLOSED), 404: MISSING, 410: MISSING}
        reason = known.get(error.code, BROKEN)
        raise Unreadable(reason, f"код {error.code}") from None
    return readable(kind, body)


def readable(kind, body):
    """Текст страницы, если она прочитана целиком и в ней есть что читать. В конце — ссылки из скриптов, если они есть."""
    if not (kind.startswith("text/") or kind == "application/xhtml+xml") or body.startswith(b"%PDF"):
        raise Unreadable(NOT_TEXT, kind)
    if len(body) > PAGE_BYTES:
        raise Unreadable(TOO_BIG, f"больше {PAGE_BYTES} байт")
    markup = body.decode("utf8", "replace")
    page = plain(markup)
    if len(page) < SHORT_PAGE:
        raise Unreadable(EMPTY, f"знаков: {len(page)}")
    if len(page) < ROBOT_PAGE and ROBOT.search(page):
        raise Unreadable(CLOSED, "проверка на робота")
    links = script_links(markup)
    return page + MENU + "\n".join(links) if links else page


def script_links(markup):
    """Ссылки, которые страница держит в скриптах: так многие сайты хранят закрытое меню. Каждая — название и адрес.

    Ссылка — самая внутренняя скобка {...}, где есть и название, и адрес. Меню, которое сайт догружает отдельным
    файлом, так не увидеть.
    """
    links = {}
    for script in re.findall(r"(?is)<script\b[^>]*>(.*?)</script>", markup):
        script = re.sub(r"\\+([\"/])", r"\1", script)
        script = re.sub(r"\\+u([0-9a-fA-F]{4})", lambda code: chr(int(code[1], 16)), script)
        for item in re.findall(r"\{[^{}]*\}", script):
            name = re.search(r'"(?:label|title|name|text|children)"\s*:\s*"([^"]{2,80})"', item)
            url = re.search(r'"(?:href|url|path|link|to|slug)"\s*:\s*"([^"\s]{1,200})"', item)
            if name and url and not re.search(r"(?i)\.(svg|png|jpe?g|webp|gif|ico)\b", url[1]):
                links[f"{' '.join(name[1].split())} ({url[1]})"] = None
    return list(links)


def plain(markup):
    markup = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", markup)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^<>]+>", " ", markup))).strip()


def squash(text):
    """Только буквы и цифры. Разрыв внутри числа остаётся: $4.99 и $499 — разные цены."""
    return re.sub(r"[\W_]+", "", re.sub(r"(?<=\d)[\s.,]+(?=\d)", "x", text)).lower()


def is_named(page, name):
    """Название стоит на странице отдельно, а не внутри другого слова. Пробелы и знаки внутри него не важны."""
    letters = re.sub(r"[\W_]+", "", name)
    spelled = r"[\W_]*".join(map(re.escape, letters))
    return bool(letters) and bool(re.search(rf"(?i)(?<![^\W_]){spelled}(?![^\W_])", page))


def has_quote(page, quote):
    return len(quote.split()) >= QUOTE_WORDS and squash(quote) in squash(page)
