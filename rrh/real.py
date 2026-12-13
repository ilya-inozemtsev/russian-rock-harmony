"""Настоящие аккорды вместо генератора: те же таблицы, что делает demo.build_demo.

Источники:
  data/real/akkords_songs.jsonl            — rrh.akkords (akkords.pro)
  data/external/chordonomicon_v2.csv       — Chordonomicon (CC BY-NC 4.0), сопоставление по Spotify ID из Wikidata

Реестр групп берём из data/artists.csv (его строит demo из Wikidata + Last.fm + MusicBrainz).
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

AMDM_SECTIONS = {"вступ": "intro", "intro": "intro", "куплет": "verse", "verse": "verse", "припев": "chorus",
                 "chorus": "chorus", "проигрыш": "interlude", "бридж": "bridge", "bridge": "bridge", "кода": "outro",
                 "outro": "outro", "соло": "solo", "solo": "solo"}
SECTION_MAP = {"intro": "intro", "verse": "verse", "chorus": "chorus", "bridge": "bridge", "outro": "outro",
               "solo": "solo", "interlude": "interlude", "pre": "prechorus", "instrumental": "interlude"}


def _norm(s: str) -> str:
    s = s.lower().replace("ё", "е")
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[^0-9a-zа-я]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


MIN_DISTINCT = 3  # разборы, где меньше 3 разных аккордов, не берём

ALIASES = {"гроб": "гражданская оборона", "го": "гражданская оборона", "киш": "король и шут",
           "король и шут горшок": "король и шут", "кино виктор цой": "кино",
           "секрет": "бит квартет секрет", "1 5кг отличного пюре": "1 5кг отличного пюре",
           "1 5 кг отличного пюре": "1 5кг отличного пюре", "полтора кг отличного пюре": "1 5кг отличного пюре",
           "в цой кино": "кино", "виктор цой": "кино", "цой": "кино", "сектор газа юрий хой": "сектор газа",
           "ддт юрий шевчук": "ддт", "шевчук": "ддт", "земфира рамазанова": "земфира", "гр оборона": "гражданская оборона",
           "егор летов": "гражданская оборона", "наутилус": "наутилус помпилиус", "nautilus pompilius": "наутилус помпилиус"}


def _cho_label(tok: str) -> str:
    """Chordonomicon: Amin -> Am, Fs7 -> F#7, A/Cs -> A/C#."""
    def one(t):
        m = re.match(r"^([A-G])(s|b)?(.*)$", t)
        if not m:
            return t
        rest = m.group(3).replace("min", "m")
        return m.group(1) + ("#" if m.group(2) == "s" else "b" if m.group(2) == "b" else "") + rest
    return "/".join(one(p) for p in tok.split("/"))


_MAJ = [(0, ""), (2, "m"), (4, "m"), (5, ""), (7, ""), (9, "m"), (10, "")]  # + bVII, частый в роке


def _fit(labels, h):
    from rrh import chords as C
    tri = []
    for l in labels:
        try:
            c = C.parse_chord(l, h_notation=h)
        except Exception:  # noqa: BLE001
            continue
        iv = C.QUALITY_INTERVALS.get(c.quality, ())
        tri.append((c.root_pc, "m" if 3 in iv and 4 not in iv else ""))
    best = 0
    for k in range(12):
        ok = {((k + r) % 12, q) for r, q in _MAJ}
        best = max(best, sum(1 for r, q in tri if (r, q) in ok or (r, None) in ok))
    return best


def guess_h_notation(labels):
    """B = Bb (немецкая нотация) или B = си? Если есть H — точно немецкая.
    Иначе выбираем прочтение, при котором аккорды лучше ложатся в одну тональность."""
    if any(l.startswith("H") for l in labels):
        return True
    if not any(l.startswith("B") and not l.startswith(("Bb", "B#")) for l in labels):
        return False
    return _fit(labels, True) > _fit(labels, False)


def build_real(log=print):
    reg = pd.read_csv(DATA / "artists.csv", dtype=str).fillna("")
    by_name = {}
    for r in reg.itertuples():
        for n in (r.canonical_name, r.aliases):
            if n:
                by_name.setdefault(_norm(n), r.artist_id)
    snap = ROOT / "exports" / "amdm_artists.csv"   # снимок реестра, по которому AmDm делали выгрузку
    amdm_ids = dict(pd.read_csv(snap, dtype=str).fillna("")[["artist_id", "artist"]].values) if snap.exists() else {}
    songs, sources, raw = [], [], []
    skipped = defaultdict(int)
    per_artist = defaultdict(int)
    unmatched = defaultdict(int)

    def add_song(aid, title, year, url, stype, events, capo=0, h_notation=False, extra=None):
        if len({lab for lab, _ in events}) < MIN_DISTINCT:  # неполный разбор (один-два аккорда)
            skipped["short"] += 1
            return
        per_artist[aid] += 1
        sid = f"{aid}-R{per_artist[aid]:03d}"
        songs.append({"song_id": sid, "artist_id": aid, "title": title,
                      "release_date": f"{year}-01-01" if year else "", "year": year,
                      "album": "", "work_id": "", "recording_id": "", "version_flags": "",
                      "is_instrumental": False, "popularity": 1.0, "eligible": True})
        src = f"{sid}-{stype}"
        sources.append({"song_id": sid, "source_id": src, "type": stype, "url": url,
                        "retrieved_at": "2026-12-12", "rights_status": extra or "chords-only",
                        "access_status": "ok", "version": "real-0.1", "quality_status": "unvalidated",
                        "capo": capo, "h_notation": h_notation})
        for i, (lab, sec) in enumerate(events):
            raw.append({"song_id": sid, "source_id": src, "segment_id": sec, "event_index": i,
                        "start_sec": None, "end_sec": None, "raw_label": lab, "truth_label": "",
                        "section": sec, "confidence": None, "true_tonic": None, "true_mode": None})

    # 1) сайты с разборами: akkords.pro, guitarprofy.ru (дубли песен одной группы — берём первый)
    seen = set()
    n_by = defaultdict(int)
    def _amdm_records():
        p = DATA / "real" / "amdm_chords.csv"
        if not p.exists():
            return
        d = pd.read_csv(p, dtype=str).fillna("")
        d["_v"] = pd.to_numeric(d.views, errors="coerce").fillna(0)
        d = d.sort_values("_v", ascending=False)  # из нескольких версий — самая просматриваемая
        for r in d.itertuples():
            ev, sec = [], "verse"
            for line in r.chords.split("\n"):
                line = line.strip()
                m = re.match(r"^\[([^\]]+)\]\s*(.*)$", line)
                if m:
                    low = m.group(1).lower()
                    sec = next((v for w, v in AMDM_SECTIONS.items() if low.startswith(w)), "verse")
                    line = m.group(2)
                for tok in line.split():
                    ev.append([tok, sec])
            if ev:
                yield {"url": r.song_url, "artist": r.amdm_artist, "artist_id": r.artist_id, "title": r.title,
                       "capo": int(r.capo) if r.capo.isdigit() else 0, "events": ev}

    def _jsonl(fname):
        p = DATA / "real" / fname
        if p.exists():
            for line in p.read_text().splitlines():
                if line.strip():
                    yield json.loads(line)

    for stype, recs in (("amdm", _amdm_records()), ("akkords", _jsonl("akkords_songs.jsonl")),
                        ("guitarprofy", _jsonl("guitarprofy_songs.jsonl"))):
        for s in recs:
            key = _norm(s["artist"])
            key = ALIASES.get(key, key)
            slug = _norm(s.get("artist_slug", ""))
            aid = None
            if s.get("artist_id") in amdm_ids:   # номер из списка, отправленного в AmDm (может устареть)
                aid = by_name.get(_norm(amdm_ids[s["artist_id"]]))
            aid = aid or by_name.get(key) or (slug and by_name.get(ALIASES.get(slug, slug)))
            if not aid:
                unmatched[s["artist"]] += 1
                continue
            tkey = (aid, _norm(s["title"]))
            if tkey in seen:
                continue
            seen.add(tkey)
            labels = [e[0] for e in s["events"]]
            h_not = guess_h_notation(labels)
            add_song(aid, s["title"], None, s["url"], stype, s["events"], capo=s.get("capo", 0), h_notation=h_not)
            n_by[stype] += 1
    n_ak = len(songs)

    # 2) Chordonomicon — по Spotify ID из Wikidata
    cho = DATA / "external" / "chordonomicon_v2.csv"
    spf = DATA / "wikidata_spotify.json"
    if cho.exists() and spf.exists():
        sp = json.loads(spf.read_text())
        q2a = dict(zip(reg.wikidata_id, reg.artist_id))
        sp2a = {s: q2a[q] for q, ss in sp.items() for s in ss if q in q2a}
        d = pd.read_csv(cho, usecols=["id", "chords", "release_date", "spotify_artist_id"], dtype=str).fillna("")
        d = d[d.spotify_artist_id.isin(sp2a)]
        for r in d.itertuples():
            ev, sec = [], "verse"
            for tok in r.chords.split():
                m = re.match(r"^<([a-z]+)", tok)
                if m:
                    sec = SECTION_MAP.get(m.group(1), "verse")
                    continue
                ev.append([_cho_label(tok), sec])
            if not ev:
                continue
            year = int(r.release_date[:4]) if r.release_date[:4].isdigit() else None
            add_song(sp2a[r.spotify_artist_id], f"Chordonomicon #{r.id}", year,
                     f"https://huggingface.co/datasets/ailsntua/Chordonomicon#{r.id}", "chordonomicon", ev,
                     extra="CC BY-NC 4.0")
    log(f"real: amdm {n_by['amdm']}, akkords {n_by['akkords']}, guitarprofy {n_by['guitarprofy']} песен, chordonomicon {len(songs) - n_ak}, групп {len(per_artist)}; "
        f"не сопоставлено исполнителей с сайтов: {len(unmatched)}; отброшено неполных разборов: {skipped['short']}")
    top_un = sorted(unmatched.items(), key=lambda kv: -kv[1])[:15]
    if top_un:
        log("  не в реестре: " + ", ".join(f"{n} ({c})" for n, c in top_un))
    return reg, songs, sources, raw
