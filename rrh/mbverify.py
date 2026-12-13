"""Сверка кандидатов Last.fm с MusicBrainz (ТЗ §3.2): страна/город основания,
год начала, тип (группа/персона), MBID для склейки дублей.

1 запрос/сек, кэш на диске, возобновление: уже обработанные имена пропускаются.
Порядок — по популярности, поэтому частичный результат тоже полезен.

python -m rrh.mbverify            # весь список (часы), пишет data/mb_verified.csv
python -m rrh.mbverify --limit 20 # проба
"""
from __future__ import annotations

import argparse
import json
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "cache_mb"
OUT = DATA / "mb_verified.csv"
UA = "rrh-prototype/0.1 (russian rock harmony research prototype)"
CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem") if Path("/etc/ssl/cert.pem").exists() else None
API = "https://musicbrainz.org/ws/2/"
RU_LIKE = {"RU", "SU", "XU"}
_last = [0.0]


def norm(s):
    return re.sub(r"[^\w]", "", str(s or "").lower().replace("ё", "е"))


def get(path, params):
    key = CACHE / (re.sub(r"[^\w-]+", "_", path + "_" + json.dumps(params, ensure_ascii=False, sort_keys=True))[:150]
                   + ".json")
    if key.exists():
        return json.loads(key.read_text())
    url = API + path + "?" + urllib.parse.urlencode({**params, "fmt": "json"})
    delay = 1.5
    for _ in range(25):
        wait = 1.1 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
                data = json.loads(r.read())
            if "error" in data:
                raise RuntimeError(data["error"])
            key.write_text(json.dumps(data, ensure_ascii=False))
            return data
        except urllib.error.HTTPError as e:
            if e.code == 404:
                key.write_text("{}")
                return {}
            time.sleep(delay); delay = min(delay * 1.3, 8)
        except Exception:  # noqa: BLE001
            time.sleep(delay); delay = min(delay * 1.3, 8)
    return None


_area_country = {}


def area_country(area):
    """Страна области: если у артиста указан город, поднимаемся по «part of»."""
    if not area:
        return ""
    if area.get("iso-3166-1-codes"):
        return area["iso-3166-1-codes"][0]
    aid = area["id"]
    if aid in _area_country:
        return _area_country[aid]
    cur, res = aid, ""
    for _ in range(5):
        d = get(f"area/{cur}", {"inc": "area-rels"})
        if not d:
            break
        if d.get("iso-3166-1-codes"):
            res = d["iso-3166-1-codes"][0]
            break
        parent = next((r["area"]["id"] for r in d.get("relations", [])
                       if r.get("type") == "part of" and r.get("direction") == "backward"), None)
        if not parent:
            break
        cur = parent
    _area_country[aid] = res
    return res


def pick(hits, name):
    k = norm(name)
    def names(a):
        return {norm(a.get("name")), norm(a.get("sort-name"))} | {norm(x.get("name")) for x in a.get("aliases", []) or []}
    exact = [a for a in hits if k in names(a) and int(a.get("score", 0)) >= 85]
    if not exact:
        return None, len(exact)
    ru = [a for a in exact if a.get("country") in RU_LIKE or "russia" in json.dumps(a.get("area", {})).lower()]
    return (ru or exact)[0], len(exact)


def _esc(s):
    return re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", s)


def _rec(name, a, method, homonyms=None):
    rec = {"name": name, "method": method, "homonyms": homonyms}
    if not a:
        return rec
    life = a.get("life-span", {}) or {}
    # страна по месту основания важнее текущей (area может быть местом жительства)
    country = area_country(a.get("begin-area")) or a.get("country") or area_country(a.get("area"))
    rec.update({
        "mbid": a["id"], "mb_name": a.get("name"), "type": a.get("type"), "country": country,
        "begin_area": (a.get("begin-area") or {}).get("name", ""), "area": (a.get("area") or {}).get("name", ""),
        "begin": (life.get("begin") or "")[:4], "end": (life.get("end") or "")[:4],
        "disambiguation": a.get("disambiguation", ""),
        "mb_tags": "|".join(t["name"] for t in sorted(a.get("tags", []) or [], key=lambda t: -t.get("count", 0))[:6]),
        "origin": "ru" if country in RU_LIKE else "unknown" if not country else "other",
    })
    return rec


def verify_batch(items, ranks=None):
    """items: [(name, lastfm_mbid)]. Два пакетных поиска вместо N запросов:
    arid:(…) по MBID из Last.fm и artist:"…" OR … по именам."""
    by_id = {}
    ids = [m for _, m in items if m]
    if ids:
        d = get("artist/", {"query": " OR ".join(f"arid:{m}" for m in ids), "limit": 100})
        for a in (d or {}).get("artists", []):
            by_id[a["id"]] = a
    d = get("artist/", {"query": " OR ".join(f'artist:"{_esc(n)}"' for n, _ in items), "limit": 100})
    hits = (d or {}).get("artists", []) if d is not None else None
    out = []
    for name, mbid in items:
        a = by_id.get(mbid) if mbid else None
        cand, n_exact = pick(hits or [], name)
        if a and not (a.get("country") in RU_LIKE) and cand and cand.get("country") in RU_LIKE:
            # MBID из Last.fm указывает на омоним (Kino -> британская группа) -> берём российское совпадение
            out.append(_rec(name, cand, "search_over_lastfm_mbid", n_exact))
        elif a:
            out.append(_rec(name, a, "lastfm_mbid", n_exact))
        elif hits is None:
            out.append({"name": name, "method": "error"})
        elif cand:
            out.append(_rec(name, cand, "search", n_exact))
        elif ranks and ranks.get(name, 99999) <= 3000:
            d1 = get("artist/", {"query": f'artist:"{_esc(name)}"', "limit": 10})
            c1, n1 = pick((d1 or {}).get("artists", []), name)
            out.append(_rec(name, c1, "search_single" if c1 else "not_found", n1))
        else:
            out.append(_rec(name, None, "not_found", n_exact))
    return out


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=0)
    args = p.parse_args(argv)
    CACHE.mkdir(parents=True, exist_ok=True)
    cls = pd.read_csv(DATA / "lastfm_classified.csv")
    allr = pd.read_csv(DATA / "lastfm_russian_all.csv")[["name", "mbid"]].drop_duplicates("name")
    raw = pd.read_csv(DATA / "lastfm_raw.csv")[["name", "mbid"]].drop_duplicates("name")
    mb = pd.concat([allr, raw]).drop_duplicates("name").set_index("name").mbid.fillna("").to_dict()
    cand = cls[cls.verdict.isin(["rock", "borderline"])].copy()
    wd = json.loads((DATA / "registry_wikidata.json").read_text())
    known = {norm(x.get(k)) for x in wd for k in ("ruLabel", "aLabel", "en") if x.get(k)}
    cand = cand[~cand.name.map(norm).isin(known)]
    cand["rank"] = cand["rank"].fillna(99999)
    cand = cand.sort_values("rank")
    done = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame(columns=["name"])
    done_names = set(done.name)
    todo = [n for n in cand.name if n not in done_names]
    if args.limit:
        todo = todo[: args.limit]
    print(f"к сверке {len(todo)}, уже {len(done_names)}", flush=True)
    ranks = cand.set_index("name")["rank"].to_dict()
    t0, B = time.time(), 10
    for i in range(0, len(todo), B):
        batch = [(n, mb.get(n, "")) for n in todo[i:i + B]]
        res = verify_batch(batch, ranks)
        done = pd.concat([done, pd.DataFrame(res)], ignore_index=True)
        if (i // B) % 5 == 0 or i + B >= len(todo):
            done.to_csv(OUT, index=False)
            o = done.get("origin", pd.Series(dtype=str)).value_counts().to_dict()
            k = min(i + B, len(todo))
            print(f"{k}/{len(todo)} · {(time.time() - t0) / k:.2f} с/шт · {o}", flush=True)
    done.to_csv(OUT, index=False)


if __name__ == "__main__":
    sys.exit(main())
