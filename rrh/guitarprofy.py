"""Сбор аккордов с guitarprofy.ru.

robots.txt закрывает только /wp-admin/; сайт разрешает копирование со ссылкой (проверено 12.12.2026).
Берём только строки, целиком состоящие из аккордов (разборы там — аккорды над строками текста),
плюс исполнителя и название. Тексты песен не сохраняем. Не чаще одного запроса в секунду.

python -m rrh.guitarprofy      # -> data/real/guitarprofy_songs.jsonl
"""
import html
import json
import re
import sys

from rrh import akkords as A

A.CACHE = A.DATA / "cache_guitarprofy"
OUT = A.DATA / "real" / "guitarprofy_songs.jsonl"
SITEMAP = "https://www.guitarprofy.ru/sitemap.xml"
SECTION_WORDS = dict(A.SECTION_WORDS, **{"вступ": "intro", "запев": "verse", "окончание": "outro"})


def song_urls():
    xml = A.fetch(SITEMAP)
    return [u for u in re.findall(r"<loc>([^<]*)</loc>", xml) if "akkord" in u]


def _artist_title(h1):
    h1 = html.unescape(re.sub(r"<[^>]+>", "", h1)).strip()
    tm = re.search(r"«([^»]+)»", h1)
    title = tm.group(1).strip() if tm else ""
    pm = re.search(r"\(([^()]+)\)\s*\.?\s*$", h1)
    pre = h1[:tm.start()].strip(" .,—–-") if tm else ""
    if pre:                      # «Исполнитель «Песня», аккорды…»
        artist = pre
    elif pm:
        artist = pm.group(1)
    else:
        am = re.search(r"песни\s+(.+?)\s*\.?\s*$", h1, re.I)
        artist = am.group(1) if am else ""
    if not title:  # «Исполнитель — Песня, аккорды…»
        m = re.match(r"(.+?)\s+[—–-]\s+(.+?)(,|\s+аккорды)", h1)
        if m:
            artist, title = m.group(1), m.group(2)
    return artist.strip(" .,"), title.strip(" .,")


def parse_song(url, page):
    m = re.search(r'(?s)<div class="post-entry">(.*?)(<pre>Другие песни|<div class="post-footer|<!--Тип баннера)', page)
    hm = re.search(r"(?s)<h1>(.*?)</h1>", page)
    if not m or not hm:
        return None
    artist, title = _artist_title(hm.group(1))
    body = re.sub(r"(?s)<(script|style|div)[^>]*>.*?</\1>", "\n", m.group(1))
    body = re.sub(r"(?i)<br\s*/?>|</p>|<p[^>]*>", "\n", body)
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    capo = 0
    cm = re.search(r"[Кк]аподастр[^0-9\n]{0,40}(\d{1,2})", text)
    if cm:
        capo = int(cm.group(1))
    events, section = [], "verse"
    for line in text.split("\n"):
        plain = line.strip()
        if not plain:
            section = "verse"
            continue
        low = plain.lower()
        line_sec = next((sec for w, sec in SECTION_WORDS.items() if low.startswith(w)), None)
        if line_sec:
            plain = plain.split(":", 1)[1] if ":" in plain else ""
            if line_sec in ("chorus", "verse", "bridge"):
                section = line_sec
        toks = [t.strip(",;:()[]{}") for t in re.sub(r"[.…|\-–—]+", " ", plain).split()]
        toks = [t for t in toks if t]
        if not toks or not all(A.CHORD_RE.match(t) for t in toks):
            continue  # строка текста (или смешанная) — пропускаем целиком
        cur = line_sec or section
        events += [[t, cur] for t in toks]
    if len(events) < 4 or not artist:
        return None
    return {"url": url, "artist_slug": "", "artist": artist, "title": title, "capo": capo, "events": events}


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["url"] for l in OUT.read_text().splitlines() if l.strip()} if OUT.exists() else set()
    urls = song_urls()
    print(f"страниц с аккордами: {len(urls)}, уже собрано: {len(done)}", flush=True)
    n_ok = n_empty = 0
    with OUT.open("a") as f:
        for i, u in enumerate(urls):
            if u in done:
                continue
            rec = parse_song(u, A.fetch(u))
            if rec:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n_ok += 1
            else:
                n_empty += 1
            if (i + 1) % 100 == 0:
                f.flush()
                print(f"{i + 1}/{len(urls)} · новых {n_ok} · пропущено {n_empty}", flush=True)
    print(f"готово: новых {n_ok}, пропущено {n_empty}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
