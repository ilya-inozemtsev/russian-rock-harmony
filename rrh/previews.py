"""30-секундные превью хитов из iTunes Search API (официальный открытый API Apple для превью).

Кэш: data/charts/previews.json  {"<artist_id>|<title>": {"p": previewUrl, "u": trackViewUrl, "a": artistName, "t": trackName} | null}
Лимит API ~20 запросов в минуту, поэтому пауза 3,2 с.

    RRH_MODE=real python3 -m rrh.previews
"""
import json
import re
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIZ = ROOT / "viz" / "real"
CACHE = ROOT / "data" / "charts" / "previews.json"
CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem")


def norm(x):
    x = re.sub(r"\(.*?\)|\[.*?\]", " ", str(x).lower().replace("ё", "е"))
    return re.sub(r"[^a-zа-я0-9]+", " ", x).strip()


def load(p):
    t = p.read_text()
    return json.loads(t[t.index("=") + 1:].rstrip().rstrip(";"))


def search(term):
    q = urllib.parse.urlencode({"term": term, "entity": "song", "limit": 15, "country": "RU"})
    req = urllib.request.Request("https://itunes.apple.com/search?" + q, headers={"User-Agent": "rrh-prototype/0.1 (research)"})
    for k in range(4):
        try:
            with urllib.request.urlopen(req, context=CTX, timeout=30) as r:
                return json.load(r)["results"]
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                time.sleep(30 * (k + 1))
                continue
            raise
    return []


def main():
    D = load(VIZ / "data.js")
    names = {a["id"]: a["name"] for a in D["artists"]}
    hits = load(VIZ / "charts.js")["hits"]
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo = [h for h in hits if f'{h["id"]}|{h["t"]}' not in cache]
    print(f"превью: в кэше {len(cache)}, искать {len(todo)}", flush=True)
    for i, h in enumerate(todo):
        art, tit = names[h["id"]], h["t"]
        best = None
        for r in search(f"{art} {tit}"):
            if "previewUrl" not in r:
                continue
            an, tn = norm(r.get("artistName", "")), norm(r.get("trackName", ""))
            if norm(art) in an and (tn == norm(tit) or tn.startswith(norm(tit))):
                best = {"p": r["previewUrl"], "u": r.get("trackViewUrl", ""), "a": r["artistName"], "t": r["trackName"]}
                if tn == norm(tit):
                    break
        cache[f"{h['id']}|{tit}"] = best
        if i % 10 == 9:
            CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0))
            print(f"  {i + 1}/{len(todo)}, найдено {sum(1 for v in cache.values() if v)}", flush=True)
        time.sleep(3.2)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0))
    print(f"превью: найдено {sum(1 for v in cache.values() if v)} из {len(cache)}")


if __name__ == "__main__":
    main()
