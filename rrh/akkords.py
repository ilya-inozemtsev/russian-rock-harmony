"""Сбор настоящих аккордов с akkords.pro (пилот).

robots.txt сайта не ограничивает обход, правил использования нет (проверено 12.12.2026).
Берём только последовательности аккордов, название песни и исполнителя — без текстов песен.
Скорость — не больше одного запроса в секунду; кэш страниц в data/cache_akkords, запуск можно прерывать.

python -m rrh.akkords          # все песни из карты сайта -> data/real/akkords_songs.jsonl
"""
import hashlib
import html
import json
import re
import ssl
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "cache_akkords"
OUT = DATA / "real" / "akkords_songs.jsonl"
UA = "rrh-research/0.1 (harmony statistics; chords only, no lyrics)"
_CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
_last = [0.0]

CHORD_RE = re.compile(r"^[A-H](#|b)?(m|maj|min|dim|aug|sus|add|M)?[0-9]*(sus[24]?|add[0-9]+|maj[0-9]*|dim[0-9]*|aug|\+|-|m)?[0-9]*(\([^)]*\))?(/[A-H](#|b)?)?$")
SECTION_WORDS = {"вступление": "intro", "куплет": "verse", "припев": "chorus", "проигрыш": "interlude",
                 "бридж": "bridge", "кода": "outro", "концовка": "outro", "соло": "solo", "переход": "bridge"}


def fetch(url):
    key = CACHE / (hashlib.md5(url.encode()).hexdigest() + ".html")
    if key.exists():
        return key.read_text()
    wait = 1.1 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30, context=_CTX) as r:
                text = r.read().decode("utf-8", "replace")
            _last[0] = time.time()
            CACHE.mkdir(parents=True, exist_ok=True)
            key.write_text(text)
            return text
        except Exception as e:  # noqa: BLE001
            _last[0] = time.time()
            if getattr(e, "code", None) == 404:
                return ""
            time.sleep(3 * (attempt + 1))
    return ""


def song_urls():
    xml = fetch("https://akkords.pro/post-sitemap.xml")
    urls = re.findall(r"<loc>([^<]*)</loc>", xml)
    return [u for u in urls if re.match(r"https://akkords\.pro/songs/[^/]+/[^/]+/$", u)]


def _text(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s)).strip()


def parse_song(url, page):
    m = re.search(r'(?s)<p class="chords">(.*?)</p>', page)
    if not m:
        return None
    body = m.group(1)
    title = _text(re.search(r"(?s)<h1[^>]*>(.*?)</h1>", page).group(1)) if "<h1" in page else ""
    # исполнитель: последняя ссылка на категорию в «хлебных крошках»
    crumbs = re.findall(r'<a[^>]*href="https://akkords\.pro/songs/([^/"]+)/"[^>]*>(.*?)</a>', page)
    slug = url.split("/songs/")[1].split("/")[0]
    artist = next((_text(t) for s, t in crumbs if s == slug and _text(t)), slug)
    capo = 0
    cm = re.search(r"[Кк]аподастр[^0-9<]{0,40}(\d{1,2})", _text(page))
    if cm:
        capo = int(cm.group(1))
    events, section = [], "verse"
    for line in body.split("\n"):
        plain = _text(line).lower()
        if not plain:
            section = "verse"          # пустая строка закрывает блок
            continue
        line_sec = None
        for w, sec in SECTION_WORDS.items():
            if plain.startswith(w):
                line_sec = sec
                break
        if line_sec in ("chorus", "verse", "bridge"):
            section = line_sec        # вокальные секции тянутся до пустой строки
        cur = line_sec or section     # вступление/проигрыш/соло — только эта строка
        for span in re.findall(r"(?s)<span[^>]*>(.*?)</span>", line):
            for tok in _text(span).replace("|", " ").split():
                tok = tok.strip(",.;:()[]{}")
                if CHORD_RE.match(tok):
                    events.append([tok, cur])
    if not events:
        return None
    return {"url": url, "artist_slug": slug, "artist": artist, "title": re.sub(r"\s*[—-]?\s*аккорды.*$", "", title, flags=re.I).strip(" :"),
            "capo": capo, "events": events}


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if OUT.exists():
        done = {json.loads(l)["url"] for l in OUT.read_text().splitlines() if l.strip()}
    urls = song_urls()
    print(f"песен в карте сайта: {len(urls)}, уже собрано: {len(done)}", flush=True)
    n_ok = n_empty = 0
    with OUT.open("a") as f:
        for i, u in enumerate(urls):
            if u in done:
                continue
            rec = parse_song(u, fetch(u))
            if rec:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n_ok += 1
            else:
                n_empty += 1
            if (i + 1) % 50 == 0:
                f.flush()
                print(f"{i + 1}/{len(urls)} · новых {n_ok} · без аккордов {n_empty}", flush=True)
    print(f"готово: новых {n_ok}, без аккордов {n_empty}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
