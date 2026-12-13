"""Discovery через Last.fm tag.getTopArtists (ТЗ §3.1, п.1).

Перебирает страницы каждого тега до исчерпания, сохраняет тег, ранг, дату.
Ключ: LASTFM_API_KEY в russian-rock-harmony/.env (не коммитить)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import ssl
import urllib.request
from pathlib import Path

API = "https://ws.audioscrobbler.com/2.0/"
UA = "rrh-prototype/0.1"
_CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem") if Path("/etc/ssl/cert.pem").exists() else None
TAGS = [
    "russian rock", "русский рок", "russian alternative", "russian indie", "russian indie rock",
    "russian punk", "russian post-punk", "russian metal", "russian alternative rock", "soviet rock",
    "russian shoegaze", "russian progressive rock", "russian garage rock",
    # дополнительно, ручная проверка
    "russian post punk", "русский панк", "русский постпанк", "russian folk rock", "russian psychedelic",
    "russian noise rock", "russian heavy metal", "russian hardcore", "russian grunge", "russian emo",
    "russian new wave", "leningrad rock club", "русская альтернатива", "рок", "russian art rock",
]


def api_key(root: Path) -> str:
    for p in (root / ".env", root.parent / "rapper-vocab" / ".env"):
        if p.exists():
            for line in p.read_text().splitlines():
                if line.startswith("LASTFM_API_KEY="):
                    return line.split("=", 1)[1].strip()
    return os.environ.get("LASTFM_API_KEY", "")


def _call(params, cache: Path):
    key = cache / (re.sub(r"[^\w-]+", "_", f"{params['method']}_{params.get('tag')}_{params.get('page', 1)}") + ".json")
    if key.exists():
        return json.loads(key.read_text())
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json"})
    delay = 1.0
    for _ in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20, context=_CTX) as r:
                data = json.loads(r.read())
            if "error" in data:
                raise RuntimeError(data.get("message"))
            key.write_text(json.dumps(data, ensure_ascii=False))
            time.sleep(0.25)
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(delay)
            delay *= 2
    raise RuntimeError(last)


def discover(root: Path, log, max_pages=40):
    k = api_key(root)
    if not k:
        raise SystemExit("LASTFM_API_KEY не найден")
    cache = root / "data" / "cache_lastfm"
    cache.mkdir(parents=True, exist_ok=True)
    rows, tag_stats = [], {}
    for tag in TAGS:
        info = _call({"method": "tag.getinfo", "tag": tag, "api_key": k}, cache).get("tag", {})
        n = 0
        for page in range(1, max_pages + 1):
            d = _call({"method": "tag.gettopartists", "tag": tag, "page": page, "limit": 50, "api_key": k}, cache)
            arts = d.get("topartists", {}).get("artist", [])
            if not arts:
                break
            for a in arts:
                n += 1
                rows.append({"tag": tag, "rank": int(a.get("@attr", {}).get("rank", n)),
                             "name": a["name"], "mbid": a.get("mbid", ""), "url": a.get("url", ""),
                             "retrieved_at": time.strftime("%Y-%m-%d")})
            total_pages = int(d["topartists"]["@attr"].get("totalPages", 1))
            if page >= total_pages:
                break
        tag_stats[tag] = {"artists": n, "taggings": info.get("total"), "reach": info.get("reach")}
        log(f"[lastfm] {tag}: {n}")
    return rows, tag_stats


# --- Классификация «рок или нет» по тегам артиста ------------------------------
ROCK = ("rock", "punk", "metal", "indie", "alternative", "shoegaze", "grunge", "emo", "hardcore",
        "garage", "psychedelic", "new wave", "noise", "post-rock", "progressive", "darkwave", "coldwave",
        "gothic", "industrial", "math", "stoner", "doom", "sludge", "screamo", "ska", "surf", "dream pop",
        "рок", "панк", "метал", "инди", "альтернатив")
NOT_ROCK = ("rap", "hip-hop", "hip hop", "hiphop", "trap", "рэп", "хип", "pop", "поп", "chanson", "шансон",
            "electronic", "techno", "house", "dance", "edm", "estrada", "эстрада", "r&b", "rnb", "jazz",
            "classical", "soundtrack", "phonk", "witch house")


def _score(tags):
    rock = sum(c for n, c in tags if any(k in n for k in ROCK))
    other = sum(c for n, c in tags if any(k in n for k in NOT_ROCK) and not any(k in n for k in ("punk", "rock", "metal")))
    return rock, other


def classify(root: Path, names: list[str], log, workers=4):
    """artist.getTopTags для каждого имени (с кэшем). -> list of dict(name, rock, other, top_tags, verdict)."""
    from concurrent.futures import ThreadPoolExecutor
    k = api_key(root)
    cache = root / "data" / "cache_lastfm" / "toptags"
    cache.mkdir(parents=True, exist_ok=True)

    def one(name):
        f = cache / (re.sub(r"[^\w-]+", "_", name)[:120] + "_" + hashlib.md5(name.encode()).hexdigest()[:8] + ".json")
        if f.exists():
            d = json.loads(f.read_text())
        else:
            d = None
            url = API + "?" + urllib.parse.urlencode({"method": "artist.gettoptags", "artist": name, "api_key": k, "format": "json"})
            for t in range(4):
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": UA})
                    with urllib.request.urlopen(req, timeout=20, context=_CTX) as r:
                        d = json.loads(r.read())
                    break
                except Exception:
                    time.sleep(1.5 * (t + 1))
            if d is None:
                return {"name": name, "verdict": "error"}
            f.write_text(json.dumps(d, ensure_ascii=False))
            time.sleep(0.2)
        tags = [(t["name"].lower(), int(t.get("count", 0))) for t in d.get("toptags", {}).get("tag", [])[:12]]
        rock, other = _score(tags)
        verdict = "rock" if rock >= 60 and rock >= other else "borderline" if rock >= 30 and rock >= other * 0.5 else "no"
        return {"name": name, "rock": rock, "other": other, "verdict": verdict,
                "top_tags": "|".join(n for n, _ in tags[:6])}

    out = []
    with ThreadPoolExecutor(workers) as ex:
        for i, r in enumerate(ex.map(one, names)):
            out.append(r)
            if i % 500 == 0:
                log(f"[toptags] {i}/{len(names)}")
    return out
