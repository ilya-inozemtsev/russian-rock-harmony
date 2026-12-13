"""Discovery через MusicBrainz (ТЗ §3.1, п.2): обогащение пилотного реестра MBID,
городом и датами. 1 запрос/сек, User-Agent, backoff, кэш на диске."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = "rrh-prototype/0.1 (harmony research prototype)"
API = "https://musicbrainz.org/ws/2/artist/"


def _get(url, cache: Path, tries=5):
    key = cache / (urllib.parse.quote(url, safe="")[-180:] + ".json")
    if key.exists():
        return json.loads(key.read_text())
    delay = 1.5
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read())
            if "error" in data:
                raise RuntimeError(data["error"])
            key.write_text(json.dumps(data, ensure_ascii=False))
            time.sleep(1.1)
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(delay)
            delay *= 2
    raise RuntimeError(f"MusicBrainz failed: {last}")


def enrich(artists: list[dict], cache_dir: Path, log) -> list[dict]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    for a in artists:
        q = f'artist:"{a["canonical_name"]}" AND (country:RU OR country:SU OR country:XC)'
        url = API + "?" + urllib.parse.urlencode({"query": q, "fmt": "json", "limit": 3})
        try:
            data = _get(url, cache_dir)
        except RuntimeError as e:
            log(f"[mb] {a['canonical_name']}: {e}")
            continue
        cands = data.get("artists", [])
        if not cands:
            a["decision_reason"] += "; mb: not found"
            continue
        best = cands[0]
        # не объединяем омонимы автоматически: низкий score -> review
        a["mbid"] = best["id"]
        a["mb_score"] = best.get("score")
        area = (best.get("begin-area") or best.get("area") or {}).get("name", "")
        a["origin"] = area or a["origin"]
        a["origin_evidence"] = f"https://musicbrainz.org/artist/{best['id']}"
        life = best.get("life-span", {})
        if life.get("begin"):
            a["begin_year"] = int(life["begin"][:4])
        if best.get("score", 0) < 90:
            a["status"] = "review"
            a["decision_reason"] += "; mb score<90"
    return artists
