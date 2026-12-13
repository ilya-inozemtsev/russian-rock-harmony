"""Зарубежные ориентиры для карты: те же метрики, что у русских групп.

Аккорды — Chordonomicon (CC BY-NC 4.0), исполнитель сопоставлен по Spotify ID из Wikidata.
Неожиданность считается моделью, обученной на всех русских песнях реальной сборки
(ориентиры в обучение не входят, сами русские группы — leave-artist-out, как на карте).

    RRH_MODE=real python3 -m rrh.benchmarks   → data_real/benchmarks.csv, viz/real/bench.js
"""
import json
import ssl
import time
import urllib.error
import re
import urllib.parse
import urllib.request
from collections import Counter

import pandas as pd

from . import chords as C
from . import metrics as M
from .real import _cho_label, MIN_DISTINCT

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
EXT = ROOT / "data" / "external" / "chordonomicon_v2.csv"
OUT = ROOT / "data_real"
VIZ = ROOT / "viz" / "real"
CACHE = ROOT / "data" / "benchmarks_spotify.json"
RAREFY_N, MIN_EVENTS, MIN_SONGS = 20, 4, 20

BENCH = ["The Beatles", "Queen", "The Rolling Stones", "Tool", "Radiohead", "Pink Floyd", "Led Zeppelin",
         "Nirvana", "Metallica", "The Cure", "Joy Division", "U2", "Red Hot Chili Peppers", "Muse", "Oasis",
         "David Bowie", "Steely Dan", "The Beach Boys", "AC/DC", "Ramones", "Arctic Monkeys", "Coldplay"]


_CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem")

# поиск Wikidata по этим названиям находит не то — Spotify ID заданы вручную
FIXED = {"Muse": {"qid": None, "spotify": ["12Chz98pHFMPJEknJQMWvI"]},
         "Coldplay": {"qid": "Q45188", "spotify": ["4gzpq5DPGxSnKTe4SA8HAU"]}}


def _get(url, tries=5):
    req = urllib.request.Request(url, headers={"User-Agent": "rrh-prototype/0.1 (research)"})
    for i in range(tries):
        try:
            time.sleep(1.5)
            return json.load(urllib.request.urlopen(req, timeout=30, context=_CTX))
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == tries - 1:
                raise
            time.sleep(10 * (i + 1))


def spotify_ids():
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    cache.update(FIXED)
    for name in BENCH:
        if name in cache:
            continue
        q = urllib.parse.urlencode({"action": "wbsearchentities", "search": name, "language": "en",
                                    "type": "item", "limit": 5, "format": "json"})
        hits = [h["id"] for h in _get("https://www.wikidata.org/w/api.php?" + q).get("search", [])]
        ids = []
        if hits:
            q = urllib.parse.urlencode({"action": "wbgetentities", "ids": "|".join(hits), "props": "claims",
                                        "format": "json"})
            ents = _get("https://www.wikidata.org/w/api.php?" + q)["entities"]
            for qid in hits:  # первый кандидат с Spotify ID — это и есть группа
                cl = ents[qid].get("claims", {}).get("P1902", [])
                ids = [c["mainsnak"]["datavalue"]["value"] for c in cl if "datavalue" in c["mainsnak"]]
                if ids:
                    cache[name] = {"qid": qid, "spotify": ids}
                    break
        if not ids:
            cache[name] = {"qid": None, "spotify": []}
        CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    return cache


def to_roman(tokens):
    """Тот же путь, что в normalize: разбор, схлопывание повторов в секции, тональность, ступени."""
    parsed, sec = [], "verse"
    for tok in tokens:
        m = re.match(r"^<([a-z]+)", tok)
        if m:
            sec = m.group(1)
            continue
        try:
            ch = C.parse_chord(_cho_label(tok))
        except C.ChordParseError:
            continue
        if parsed and parsed[-1][1].canonical == ch.canonical and parsed[-1][0] == sec:
            continue
        parsed.append((sec, ch))
    if len({c.canonical for _, c in parsed}) < MIN_DISTINCT or len(parsed) < MIN_EVENTS:
        return None
    tonic, _, _ = C.estimate_key([c for _, c in parsed])
    return [C.roman(c, tonic) for _, c in parsed]


def main():
    sp = spotify_ids()
    s2n = {s: n for n, v in sp.items() for s in v["spotify"]}
    d = pd.read_csv(EXT, usecols=["id", "chords", "spotify_artist_id", "spotify_song_id"], dtype=str).fillna("")
    d = d[d.spotify_artist_id.isin(s2n)]
    # одна версия на песню
    d = pd.concat([d[d.spotify_song_id == ""], d[d.spotify_song_id != ""].drop_duplicates("spotify_song_id")])
    seqs = {n: [] for n in BENCH}
    for r in d.itertuples():
        q = to_roman(r.chords.split())
        if q:
            seqs[s2n[r.spotify_artist_id]].append(q)

    # модель на всех русских песнях реальной сборки
    ru = pd.read_csv(OUT / "scores_songs.csv", usecols=["seq"]).seq.dropna().str.split(" ")
    base = M.NGramCounts(4)
    for q in ru:
        base.add_seq(q)
    model = M.WittenBellModel(base)

    rows = []
    for n in BENCH:
        ss = seqs[n]
        row = {"name": n, "qid": sp[n]["qid"], "n_songs": len(ss)}
        if len(ss) >= MIN_SONGS:
            rar = M.rarefied(ss, RAREFY_N, reps=100)
            row["eff_vocab_chords_mean"] = rar["eff_vocab_chords"]["mean"]
            row["chord_types_mean"] = rar["chord_types"]["mean"]
            sur = [sum(x) / len(x) for x in (model.surprise(q) for q in ss)]
            row["surprise_mean"] = sum(sur) / len(sur)
            loops = Counter()
            for q in ss:
                c = [t for i, t in enumerate(q) if i == 0 or q[i - 1] != t]
                loops.update({tuple(c[i:i + 4]) for i in range(len(c) - 3) if len(set(c[i:i + 4])) >= 3})
            row["loop"] = " – ".join(loops.most_common(1)[0][0]) if loops else ""
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "benchmarks.csv", index=False)
    ok = df[df.n_songs >= MIN_SONGS]
    js = ok[["name", "n_songs", "eff_vocab_chords_mean", "surprise_mean", "chord_types_mean", "loop"]].round(3)
    (VIZ / "bench.js").write_text("window.RRH_BENCH = " + js.to_json(orient="records", force_ascii=False) + ";\n")
    print(df[["name", "n_songs", "eff_vocab_chords_mean", "surprise_mean"]].round(2).to_string())


if __name__ == "__main__":
    main()
