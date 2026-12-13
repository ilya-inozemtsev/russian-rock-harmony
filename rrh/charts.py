"""Хит-парады → популярность групп по десятилетиям и хит-парад самых сложных хитов.

Источники:
  data/charts/soundtrack_years/*.json — база проекта «Саундтрек» (dkdanceblog.github.io/soundtrack):
      на каждую дату — песня из ближайшего выпуска хит-парада и другие песни того же выпуска,
      с источником (МК, «Хит-парад двух столиц», «Золотой граммофон», «Чартова дюжина», 2М, iTunes, стриминги…).
  data/charts/chartova_yearend.csv — годовые итоги «Чартовой дюжины» 1999–2025 (Википедия).

    RRH_MODE=real python3 -m rrh.charts   → viz/real/charts.js
"""
import glob
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CH = ROOT / "data" / "charts"
DATA = ROOT / "data_real"
VIZ = ROOT / "viz" / "real"
SITE = "https://dkdanceblog.github.io/soundtrack/"
WIKI = "https://ru.wikipedia.org/wiki/Чартова_дюжина"
TOP_PER_DECADE = 20
MIN_LEN = 12  # короткие разборы в хит-парад не берём


def norm(x):
    x = str(x).lower().replace("ё", "е")
    x = re.sub(r"^(виа|вокально инструментальный ансамбль|группа|гр\.|рок группа|ансамбль)\s*", "", x)
    return re.sub(r"[^a-zа-я0-9]+", " ", x).strip()


def norm_title(x):
    x = re.sub(r"\(.*?\)|\[.*?\]", " ", str(x))  # (Ivanov Club mix), (live)…
    return norm(x)


def chart_label(lbl):
    """«Хит-парад двух столиц» (Радио Максимум): #5 · выпуск … → «Хит-парад двух столиц» (Радио Максимум)."""
    return re.split(r":\s*#|\s·\s", str(lbl))[0].strip()


def chart_rows():
    rows = []
    for f in sorted(glob.glob(str(CH / "soundtrack_years" / "*.json"))):
        d = json.loads(Path(f).read_text())
        for md, e in d["days"].items():
            y = int(Path(f).stem)
            src = {"src": chart_label(e.get("sourceLabel")), "url": e.get("sourceUrl"), "date": e.get("chartDate"),
                   "page": f"{SITE}?date={y}-{md}"}
            rows.append({"year": y, "artist": e["artist"], "title": e["title"], "win": 1, **src})
            for a in e.get("alternatives") or []:
                rows.append({"year": y, "artist": a.get("artist"), "title": a.get("title"), "win": 0, **src})
    df = pd.DataFrame(rows)
    ce = pd.read_csv(CH / "chartova_yearend.csv")
    ce = ce[ce["rank"] <= 13]
    df = pd.concat([df, pd.DataFrame({"year": ce.year, "artist": ce.artist, "title": ce.title, "win": 0,
                                      "src": "«Чартова дюжина» (Наше радио), итоги года", "url": WIKI,
                                      "date": ce.year.astype(str), "page": WIKI})])
    return df


def main():
    t = (VIZ / "data.js").read_text()
    D = json.loads(t[t.index("=") + 1:].rstrip().rstrip(";"))
    on = {x["id"] for x in D["artists"] if x["eligibility"] == "ok" and x.get("eff_vocab_chords_mean") is not None
          and "non_ru" not in x["flags"] and "origin_unverified" not in x["flags"]}
    reg = pd.read_csv(DATA / "artists.csv", dtype=str).fillna("")
    name2id = {}
    for r in reg.itertuples():
        for al in [r.canonical_name] + r.aliases.split("|"):
            if al.strip():
                name2id.setdefault(norm(al), r.artist_id)

    def ids(s):
        s2 = re.sub(r"[«»\"]", " ", str(s))
        parts = [s, s2] + re.split(r"\s*(?:,|&| и | feat\.? | ft\.? | x | при участии |/|;)\s*", s2)
        return sorted({name2id[norm(p)] for p in parts if p.strip() and norm(p) in name2id} & on)

    df = chart_rows()
    df["aid"] = df.artist.map(ids)
    df = df[df.aid.str.len() > 0].explode("aid")
    df["dec"] = df.year // 10 * 10
    df["tkey"] = df.title.map(norm_title)

    # 1) популярность по десятилетиям: сколько разных песен группы в чартах + дни лидерства
    pop = {}
    for dec, g in df.groupby("dec"):
        songs = g.drop_duplicates(["aid", "tkey"]).groupby("aid").size()
        wins = g[g.win == 1].groupby("aid").size()
        s = pd.DataFrame({"songs": songs, "wins": wins}).fillna(0)
        s["score"] = s.songs + s.wins / 100
        s = s.sort_values("score", ascending=False).head(TOP_PER_DECADE)
        pop[str(int(dec))] = [{"id": i, "songs": int(r.songs)} for i, r in s.iterrows()]

    # 2) сложность хитов: песни из чартов, для которых есть наш разбор
    ss = pd.read_csv(DATA / "scores_songs.csv", usecols=["song_id", "artist_id", "title", "surprise", "seq"]).dropna(subset=["seq"])
    ss["seq"] = ss.seq.str.split(" ")
    ss = ss[ss.seq.str.len() >= MIN_LEN].copy()

    def vocab(q):
        c = Counter(q)
        n = len(q)
        return 2 ** -sum(v / n * math.log2(v / n) for v in c.values())
    ss["v"] = ss.seq.map(vocab)
    ss["d"] = ss.seq.map(lambda q: len(set(q)))
    # сложность = среднее процентилей разнообразия и неожиданности среди всех песен корпуса
    ss["score"] = (ss.v.rank(pct=True) + ss.surprise.rank(pct=True)) / 2 * 100
    ss["tkey"] = ss.title.map(norm_title)
    best = ss.sort_values("score").drop_duplicates(["artist_id", "tkey"], keep="last").set_index(["artist_id", "tkey"])

    first = df.sort_values(["year", "win"], ascending=[True, False]).drop_duplicates(["aid", "tkey"])
    hits = []
    for r in first.itertuples():
        k = (r.aid, r.tkey)
        if k not in best.index:
            continue
        b = best.loc[k]
        seq = [x for i, x in enumerate(b.seq) if i == 0 or x != b.seq[i - 1]]
        hits.append({"id": r.aid, "t": r.title, "y": int(r.year), "score": round(float(b.score)), "d": int(b.d),
                     "v": round(float(b.v), 1), "src": r.src, "url": r.url, "page": r.page,
                     "start": " – ".join(seq[:6])})
    hits.sort(key=lambda h: -h["score"])
    n_chart = first.shape[0]
    out = {"pop": pop, "hits": hits, "n_chart_songs": int(n_chart), "n_hits": len(hits)}
    (VIZ / "charts.js").write_text("window.RRH_CHARTS = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"charts: песен групп с карты в чартах {n_chart}, с разбором {len(hits)}; "
          + ", ".join(f"{d}: {len(v)}" for d, v in pop.items()))


if __name__ == "__main__":
    main()
