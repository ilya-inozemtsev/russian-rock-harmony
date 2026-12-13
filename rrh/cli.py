"""Командный интерфейс пайплайна (ТЗ §9).

python -m rrh.cli all          # demo -> normalize -> score -> export
python -m rrh.cli discover     # обогатить реестр через MusicBrainz (сеть)
Команды reconcile / catalog / acquire / fit пока заглушки: в прототипе их роль
выполняет генератор demo.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from . import chords as C
from . import metrics as M
from .demo import build_demo

ROOT = Path(__file__).resolve().parent.parent
# RRH_MODE=real — настоящие аккорды (rrh.real) вместо генератора; отдельные data_real/ и viz/real/
REAL = __import__("os").environ.get("RRH_MODE") == "real"
DATA = ROOT / ("data_real" if REAL else "data")
VIZ = ROOT / "viz" / "real" if REAL else ROOT / "viz"
MIN_SONGS = 20   # порог MVP (ТЗ §7)
RAREFY_N = 20    # редукция к общему числу песен
MIN_EVENTS = 4

TREND_LOOPS = {
    "I–V–vi–IV": ["I", "V", "VI", "IV"],
    "vi–IV–I–V": ["VI", "IV", "I", "V"],
    "I–IV–V–IV": ["I", "IV", "V", "IV"],
    "i–iv–v–i": ["I", "IV", "V", "I"],
    "i–bVI–bIII–bVII": ["BVI", "BIII", "BVII", "I"],
    "i–bVII–bVI–bVII": ["I", "BVII", "BVI", "BVII"],
    "i–bIII–bVII–iv": ["I", "BIII", "BVII", "IV"],
}


def log(msg):
    print(msg, file=sys.stderr)


def save(df: pd.DataFrame, name: str):
    DATA.mkdir(exist_ok=True)
    try:
        df.to_parquet(DATA / f"{name}.parquet", index=False)
    except Exception:  # pyarrow не установлен -> CSV
        df.to_csv(DATA / f"{name}.csv", index=False)


def load(name: str) -> pd.DataFrame:
    p = DATA / f"{name}.parquet"
    return pd.read_parquet(p) if p.exists() else pd.read_csv(DATA / f"{name}.csv")


# --- real ----------------------------------------------------------------------
def cmd_real(_):
    from .real import build_real
    reg, songs, sources, raw = build_real(log)
    DATA.mkdir(exist_ok=True)
    reg.to_csv(DATA / "artists.csv", index=False)
    save(pd.DataFrame(songs), "songs")
    save(pd.DataFrame(sources), "sources")
    save(pd.DataFrame(raw), "chords_raw")


# --- demo --------------------------------------------------------------------
def cmd_demo(_):
    artists, songs, sources, raw = build_demo(registry_path=DATA / "registry_wikidata.json")
    pd.DataFrame(artists).to_csv(DATA / "artists.csv", index=False)
    save(pd.DataFrame(songs), "songs")
    save(pd.DataFrame(sources), "sources")
    save(pd.DataFrame(raw), "chords_raw")
    log(f"demo: {len(artists)} artists, {len(songs)} catalog songs, "
        f"{len(sources)} harmony sources, {len(raw)} raw events")


def cmd_discover_wd(_):
    from .wikidata import discover
    discover(DATA / "registry_wikidata.json", log)


def cmd_discover(_):
    from .discover import enrich
    a = pd.read_csv(DATA / "artists.csv").fillna("").to_dict("records")
    a = enrich(a, DATA / "cache_mb", log)
    pd.DataFrame(a).to_csv(DATA / "artists.csv", index=False)
    log("discover: done")


# --- normalize ---------------------------------------------------------------
def cmd_normalize(_):
    raw = load("chords_raw")
    sources = load("sources").set_index("source_id")
    rows, errors, keyacc, labacc = [], [], [], []
    for src_id, g in raw.sort_values(["source_id", "event_index"]).groupby("source_id", sort=False):
        s = sources.loc[src_id]
        parsed = []
        for r in g.itertuples():
            try:
                ch = C.parse_chord(r.raw_label, h_notation=bool(s.h_notation))
            except C.ChordParseError:
                errors.append({"source_id": src_id, "stage": "parse", "detail": r.raw_label})
                continue
            ch = C.transpose(ch, int(s.capo))
            parsed.append((r, ch))
            if s.type == "audio":
                tru = C.parse_chord(r.truth_label)
                labacc.append((ch.root_pc == tru.root_pc, ch.quality == tru.quality))
        if not parsed:
            continue
        # схлопывание повторов внутри секции
        coll = []
        for r, ch in parsed:
            if coll and coll[-1][1].canonical == ch.canonical and coll[-1][0].section == r.section:
                continue
            coll.append((r, ch))
        tonic, mode, conf = C.estimate_key([c for _, c in coll])
        t0 = coll[0][0]
        keyacc.append((tonic == t0.true_tonic and mode == t0.true_mode,
                       (tonic == t0.true_tonic and mode == t0.true_mode) or
                       (mode != t0.true_mode and (tonic - t0.true_tonic) % 12 in (3, 9))))
        for i, (r, ch) in enumerate(coll):
            rows.append({
                "song_id": r.song_id, "source_id": src_id, "segment_id": r.segment_id,
                "event_index": i, "start_sec": r.start_sec, "end_sec": r.end_sec,
                "raw_label": r.raw_label, "canonical": ch.canonical, "root_pc": ch.root_pc,
                "bass_pc": ch.bass_pc, "quality": ch.quality,
                "extensions": ",".join(ch.extensions), "key": C.PC_NAME[tonic], "mode": mode,
                "key_confidence": conf, "roman_label": C.roman(ch, tonic),
                "rootless": C.rootless_token(coll[i - 1][1], ch) if i else "START",
                "section": r.section, "confidence": r.confidence, "flags": "",
            })
    save(pd.DataFrame(rows), "chords")
    pd.DataFrame(errors).to_csv(DATA / "errors.csv", index=False)
    val = {
        "key_exact": sum(a for a, _ in keyacc) / len(keyacc),
        "key_exact_or_relative": sum(b for _, b in keyacc) / len(keyacc),
        "n_sources": len(keyacc),
        "audio_root_acc": sum(a for a, _ in labacc) / max(1, len(labacc)),
        "audio_quality_acc": sum(b for _, b in labacc) / max(1, len(labacc)),
        "audio_events": len(labacc),
        "parse_errors": len(errors),
    }
    (DATA / "validation.json").write_text(json.dumps(val, ensure_ascii=False, indent=2))
    log(f"normalize: {len(rows)} events, parse errors {len(errors)}, validation {val}")


# --- score -------------------------------------------------------------------
def _song_table():
    songs = load("songs")
    ch = load("chords")
    seqs = ch.groupby("song_id")["roman_label"].apply(list)
    src = ch.groupby("song_id")["source_id"].first()
    songs = songs[songs.song_id.isin(seqs.index)].copy()
    songs["seq"] = songs.song_id.map(seqs)
    songs["source_type"] = songs.song_id.map(src).str.rsplit("-", n=1).str[-1]
    songs = songs[songs.eligible & (songs.seq.str.len() >= MIN_EVENTS)]
    songs["year"] = songs["year"].apply(lambda y: int(y) if pd.notna(y) else None)
    return songs


def degree_only(tok):
    return "".join(ch for ch in tok if ch.upper() in "BIV#").upper()


def contains_loop(seq, loop):
    d = [degree_only(t) for t in seq]
    n = len(loop)
    rots = [tuple(loop[i:] + loop[:i]) for i in range(n)]
    return any(tuple(d[i:i + n]) in rots for i in range(len(d) - n + 1))


def cmd_score(_):
    songs = _song_table()
    recs = songs.to_dict("records")
    for r in recs:
        r["year"] = int(r["year"]) if r["year"] is not None and r["year"] == r["year"] else None
    log(f"score: {len(recs)} eligible songs with harmony")
    surpr = M.leave_artist_out_surprise(recs)
    hist = M.historical_novelty(recs)
    songs["surprise"] = songs.song_id.map(surpr)
    songs["novelty"] = songs.song_id.map(lambda s: hist.get(s, {}).get("novelty"))
    songs["novelty_pct"] = songs.song_id.map(lambda s: hist.get(s, {}).get("percentile"))
    songs["baseline_widened"] = songs.song_id.map(lambda s: hist.get(s, {}).get("widened"))
    songs["baseline_years"] = songs.song_id.map(lambda s: hist.get(s, {}).get("window"))
    save(songs.drop(columns=["seq"]).assign(seq=songs.seq.str.join(" ")), "scores_songs")

    artists = pd.read_csv(DATA / "artists.csv").fillna("")
    catalog = load("songs")
    rows = []
    _empty = songs.iloc[0:0]
    _by = dict(tuple(songs.groupby("artist_id")))
    for a in artists.itertuples():
        sub = _by.get(a.artist_id, _empty)
        cat = catalog[(catalog.artist_id == a.artist_id) & catalog.eligible]
        seqs = list(sub.seq)
        n = len(seqs)
        row = {"artist_id": a.artist_id, "name": a.canonical_name, "n_songs": n,
               "n_catalog": len(cat), "coverage": n / max(1, len(cat)),
               "n_albums": sub.album.nunique(), "n_events": int(sub.seq.str.len().sum()),
               "eligibility": "ok" if n >= MIN_SONGS else "insufficient"}
        if n >= 5:
            rar = M.rarefied(seqs, min(RAREFY_N, n), reps=100)
            for k, v in rar.items():
                for kk, vv in v.items():
                    row[f"{k}_{kk}"] = vv
            for k, v in M.bootstrap_mean(list(sub.surprise)).items():
                row[f"surprise_{k}"] = v
            for k, v in M.bootstrap_mean([x for x in sub.novelty_pct if pd.notna(x)]).items():
                row[f"novelty_pct_{k}"] = v
            row.update(M.self_repetition(seqs))
        rows.append(row)
    sa = pd.DataFrame(rows)
    sa["model_version"] = "wb4-demo-0.1"
    sa.to_csv(DATA / "scores_artists.csv", index=False)

    # устойчивость рангов при 15/20/30 песнях против полного набора
    pool = {a: list(songs[songs.artist_id == a].seq) for a in songs.artist_id.unique()}
    pool = {a: s for a, s in pool.items() if len(s) >= 30}
    full = {a: M.diversity(s)["eff_vocab_chords"] for a, s in pool.items()}
    stab = {}
    for k in (15, 20, 30):
        sub = {a: M.rarefied(s, k, reps=100)["eff_vocab_chords"]["mean"] for a, s in pool.items()}
        ids = list(pool)
        stab[k] = M.spearman([sub[i] for i in ids], [full[i] for i in ids])
    (DATA / "stability.json").write_text(json.dumps({"n_artists": len(pool), "spearman_vs_full": stab}))

    # покрытие по эпохам/жанрам
    cat = catalog[catalog.eligible].merge(artists[["artist_id", "genres"]], on="artist_id")
    cat["decade"] = (cat.year // 10 * 10).astype("Int64")
    cat["harmonized"] = cat.song_id.isin(songs.song_id)
    cov = pd.concat([
        cat.groupby("decade").harmonized.agg(["sum", "count"]).reset_index().assign(dim="decade").rename(columns={"decade": "value"}),
        cat.groupby("genres").harmonized.agg(["sum", "count"]).reset_index().assign(dim="genre").rename(columns={"genres": "value"}),
    ])
    cov["coverage"] = cov["sum"] / cov["count"]
    cov.to_csv(DATA / "coverage.csv", index=False)
    log(f"score: artists ok={int((sa.eligibility == 'ok').sum())}, stability={stab}")


# --- export ------------------------------------------------------------------
CITY_RU = {"Moscow": "Москва", "Sankt-Peterburg": "Санкт-Петербург", "Saint Petersburg": "Санкт-Петербург", "Nizhny Novgorod": "Нижний Новгород",
           "Yekaterinburg": "Екатеринбург", "Novosibirsk": "Новосибирск", "Tver": "Тверь", "Samara": "Самара", "Omsk": "Омск",
           "Voronezh": "Воронеж", "Ufa": "Уфа", "Tomsk": "Томск", "Saratov": "Саратов", "Kazan": "Казань", "Yaroslavl": "Ярославль",
           "Tula": "Тула", "Petrozavodsk": "Петрозаводск", "Perm": "Пермь", "Kirov": "Киров", "Kaliningrad": "Калининград",
           "Chelyabinsk": "Челябинск", "Volgograd": "Волгоград", "Vladivostok": "Владивосток", "Stavropol": "Ставрополь",
           "Murmansk": "Мурманск", "Izhevsk": "Ижевск", "Rostov-on-Don": "Ростов-на-Дону", "Podolsk": "Подольск",
           "Krasnoyarsk": "Красноярск", "Cherepovets": "Череповец", "Tyumen": "Тюмень", "Tolyatti": "Тольятти",
           "Sergiyev Posad": "Сергиев Посад", "Lipetsk": "Липецк", "Leningradskaya oblast'": "Ленинградская обл.",
           "Ivanovo": "Иваново", "Bryansk": "Брянск", "Barnaul": "Барнаул", "Irkutsk": "Иркутск", "Krasnodar": "Краснодар",
           "Khabarovsk": "Хабаровск", "Kaluga": "Калуга", "Ryazan": "Рязань", "Vologda": "Вологда", "Arkhangelsk": "Архангельск",
           "Penza": "Пенза", "Orenburg": "Оренбург", "Kursk": "Курск", "Smolensk": "Смоленск", "Vladimir": "Владимир",
           "Kostroma": "Кострома", "Pskov": "Псков", "Novokuznetsk": "Новокузнецк", "Kemerovo": "Кемерово", "Surgut": "Сургут",
           "Sochi": "Сочи", "Belgorod": "Белгород", "Ulyanovsk": "Ульяновск", "Cheboksary": "Чебоксары", "Syktyvkar": "Сыктывкар"}


def _city(c):
    if not c or c in ("Russia", "Soviet Union", "Russian Federation", "Russian Soviet Federative Socialist Republic"):
        return ""
    return CITY_RU.get(c, c)


EXTREME_MIN_LEN = 16   # короче — обрывок, в «самую простую» не берём
EXTREME_MIN_SONGS = 4


def song_extremes(sub):
    """Самая простая и самая сложная песня группы.

    Сложность = среднее двух рангов внутри группы:
      1) разнообразие аккордов в песне (2^H по аккордам песни — «сколько реально звучит»);
      2) неожиданность (средний −log2 P следующего аккорда, модель без этой группы).
    """
    import math
    rows = []
    for r in sub.itertuples():
        q = r.seq
        if len(q) < EXTREME_MIN_LEN or r.surprise != r.surprise or len(set(q)) < 3:
            continue  # короткие и «одноаккордные» разборы в крайние песни не берём
        c = Counter(q)
        n = len(q)
        H = -sum(v / n * math.log2(v / n) for v in c.values())
        rows.append((r, 2 ** H, len(c), float(r.surprise)))
    if len(rows) < EXTREME_MIN_SONGS:
        return None
    df = pd.DataFrame({"i": range(len(rows)), "v": [x[1] for x in rows], "s": [x[3] for x in rows],
                       "pop": [float(x[0].popularity or 0) for x in rows]})
    df["score"] = (df.v.rank(pct=True) + df.s.rank(pct=True)) / 2
    lo = df.sort_values(["score", "pop"], ascending=[True, False]).iloc[0]
    hi = df.sort_values(["score", "pop"], ascending=[False, False]).iloc[0]

    def card(row):
        r, v, d, sp = rows[int(row.i)]
        seq = [x for i, x in enumerate(r.seq) if i == 0 or x != r.seq[i - 1]]  # склеиваем повторы: C C G -> C G
        loops = Counter(g for g in M.ngrams(seq, 4))
        loop = max(loops.items(), key=lambda kv: (len(set(kv[0])) >= 3, kv[1]))[0] if loops else seq[:4]
        return {"id": r.song_id, "t": r.title, "y": int(r.year) if r.year == r.year else None,
                "v": round(v, 1), "d": d, "n": round(sp, 2), "len": len(r.seq),
                "score": round(float(row.score) * 100), "loop": " – ".join(loop)}
    return {"simple": card(lo), "complex": card(hi), "n": len(rows)}


def cmd_export(_):
    songs = load("scores_songs")
    songs["seq"] = songs.seq.str.split(" ")
    artists = pd.read_csv(DATA / "artists.csv").fillna("")
    sa = pd.read_csv(DATA / "scores_artists.csv")
    ch = load("chords")
    val = json.loads((DATA / "validation.json").read_text())
    stab = json.loads((DATA / "stability.json").read_text())
    cov = pd.read_csv(DATA / "coverage.csv")
    catalog = load("songs")

    tok_counts = Counter(t for s in songs.seq for t in s)
    top_tokens = [t for t, _ in tok_counts.most_common(14)]

    def clean(v):
        if isinstance(v, float) and v != v:
            return None
        if hasattr(v, "item"):
            return v.item()
        return v

    out_artists = []
    _empty = songs.iloc[0:0]
    _by = dict(tuple(songs.groupby("artist_id")))
    _sa = sa.set_index("artist_id")
    ch["artist_id"] = ch.song_id.str.split("-").str[0]
    _qual = ch.groupby("artist_id").quality.value_counts()
    _qa = set(_qual.index.get_level_values(0))
    _ev = {sid: g for sid, g in ch.groupby("song_id")}
    for a in artists.itertuples():
        s = _sa.loc[a.artist_id].to_dict()
        s["artist_id"] = a.artist_id
        sub = _by.get(a.artist_id, _empty)
        seqs = list(sub.seq)
        trans = Counter()
        for q in seqs:
            for x, y in zip(q, q[1:]):
                trans[(x if x in top_tokens else "…", y if y in top_tokens else "…")] += 1
        qual = Counter(_qual.loc[a.artist_id].to_dict()) if a.artist_id in _qa else Counter()
        loops = Counter()
        for q in seqs:
            for g in set(M.ngrams(q, 4)):
                if len(set(g)) >= 3:
                    loops[g] += 1
        sample = None
        if len(sub) and s.get("eligibility") == "ok":
            pick = sub.sort_values("popularity", ascending=False).iloc[0]
            ev = _ev[pick.song_id].sort_values("event_index")
            sample = {"song_id": pick.song_id, "title": pick.title, "year": clean(pick.year),
                      "key": ev.key.iloc[0] + (" minor" if ev["mode"].iloc[0] == "minor" else " major"),
                      "events": [{"r": r.roman_label, "c": r.canonical, "s": r.section} for r in ev.itertuples()]}
        extremes = song_extremes(sub)
        out_artists.append({
            "extremes": extremes,
            "id": a.artist_id, "name": a.canonical_name, "en": a.aliases, "genre": a.genres,
            "pop": int(a.popularity), "pilot": bool(a.pilot), "qid": a.wikidata_id,
            "mbid": clean(a.mbid) or "", "city": _city(clean(a.origin_city)),
            "begin": int(a.begin_year), "end": int(a.end_year), "flags": a.flags,
            "status": a.status,
            **{k: clean(v) for k, v in s.items() if k not in ("artist_id", "name")},
            "transitions": [[x, y, c] for (x, y), c in trans.items()] if s.get("eligibility") == "ok" else [],
            "qualities": dict(qual.most_common()),
            "top_loops": [[" – ".join(g), c] for g, c in loops.most_common(5)],
            "sources": dict(Counter(sub.source_type)),
            "sample": sample,
        })

    out_songs = [{"id": r.song_id, "a": r.artist_id, "y": clean(r.year), "s": round(r.surprise, 3),
                  "n": clean(round(r.novelty, 3)) if pd.notna(r.novelty) else None,
                  "p": clean(round(r.novelty_pct, 1)) if pd.notna(r.novelty_pct) else None,
                  "w": bool(r.baseline_widened) if pd.notna(r.baseline_widened) else False,
                  "src": r.source_type, "len": len(r.seq), "pop": clean(r.popularity)}
                 for r in songs.itertuples()]

    bins = list(range(1965, 2030, 5))
    trends = []
    for b in bins:
        sub = songs[(songs.year >= b) & (songs.year < b + 5)]
        if len(sub) < 8:
            continue
        row = {"bin": b, "n": len(sub)}
        for name, loop in TREND_LOOPS.items():
            row[name] = sum(contains_loop(q, loop) for q in sub.seq) / len(sub)
        trends.append(row)

    payload = {
        "demo": True,
        "generated": "2026-12-12",
        "notice": ("Пилот на настоящих аккордах: akkords.pro и Chordonomicon (CC BY-NC 4.0). Песен пока мало — выводы предварительные." if REAL else
                   "Демо-данные: гармония синтетическая, стили групп заданы случайно. Не являются выводами о реальных исполнителях."),
        "mode": "real" if REAL else "demo", "min_songs": MIN_SONGS,
        "params": {"min_songs": MIN_SONGS, "rarefy_n": RAREFY_N, "model": "Witten–Bell n-gram, k≤3 контекста, leave-artist-out",
                   "history": "окно 10 лет (до 20 при нехватке), без целевой группы и будущих песен"},
        "top_tokens": top_tokens + ["…"],
        "artists": out_artists, "songs": out_songs, "trends": trends,
        "trend_names": list(TREND_LOOPS),
        "validation": val, "stability": stab,
        "coverage": cov.to_dict("records"),
        "totals": {"artists": len(artists), "catalog": int(catalog.eligible.sum()),
                   "harmonized": len(songs), "events": int(songs.seq.str.len().sum())},
    }
    VIZ.mkdir(parents=True, exist_ok=True)
    # раздельные файлы: карта грузит только лёгкий data.js
    details = {a["id"]: {"transitions": a.pop("transitions"), "sample": a.pop("sample"), "qualities": a.pop("qualities")}
               for a in payload["artists"]}
    _songs = payload.pop("songs")
    songs_cols = {k: [s[k] for s in _songs] for k in ("id", "a", "y", "s", "n", "p", "w", "src", "len")}
    keep = {"id", "name", "en", "genre", "pop", "pilot", "qid", "mbid", "city", "begin", "end", "flags", "status", "n_songs", "n_catalog",
            "coverage", "n_albums", "extremes", "eligibility", "top_loops", "sources", "mean_pair_sim", "share_songs_reusing_4gram"}
    for a in payload["artists"]:
        for k in list(a):
            if k not in keep and not any(k.startswith(p) for p in ("eff_vocab", "chord_types", "surprise_", "novelty_pct_", "uniq_")):
                del a[k]
            elif isinstance(a[k], float):
                a[k] = round(a[k], 3)
    out = {"data.js": ("RRH", payload), "songs.js": ("RRH_SONGS", songs_cols), "details.js": ("RRH_DETAILS", details)}
    for fn, (var, obj) in out.items():
        js = f"window.{var} = " + json.dumps(obj, ensure_ascii=False, default=clean, separators=(",", ":")) + ";\n"
        (VIZ / fn).write_text(js)
        log(f"export: {VIZ.relative_to(ROOT)}/{fn} {len(js) // 1024} KB")
    if REAL:  # страницы пилота = те же страницы, общие css/js из папки выше
        for page in ("v1-map.html", "quiz.html"):  # хронология отложена (viz/_later/)
            t = (ROOT / "viz" / page).read_text()
            t = t.replace('href="site.css', 'href="../site.css').replace('src="common.js', 'src="../common.js')
            (VIZ / page).write_text(t)
        (VIZ / "index.html").write_text('<!DOCTYPE html><meta http-equiv="refresh" content="0; url=v1-map.html">')
        from . import profiles  # профили для блока «Сравнить группы»
        profiles.main()
        from . import charts  # хит-парад сложных хитов
        if (ROOT / "data" / "charts").exists():
            charts.main()
        from . import quiz  # «Угадай группу по гармонии» (после charts: берёт хиты оттуда; превью — python3 -m rrh.previews)
        quiz.main()


COMMANDS = {
    "demo": cmd_demo, "real": cmd_real, "discover": cmd_discover, "discover-wd": cmd_discover_wd, "normalize": cmd_normalize,
    "score": cmd_score, "export": cmd_export,
}
STUBS = ("reconcile", "catalog", "acquire", "parse", "validate", "fit")


def main(argv=None):
    p = argparse.ArgumentParser(prog="rrh")
    p.add_argument("command", choices=list(COMMANDS) + list(STUBS) + ["all"])
    args = p.parse_args(argv)
    DATA.mkdir(exist_ok=True)
    if args.command == "all":
        for c in ("real" if REAL else "demo", "normalize", "score", "export"):
            COMMANDS[c](args)
    elif args.command in STUBS:
        log(f"{args.command}: не реализовано в прототипе (см. README, раздел «Что дальше»)")
    else:
        COMMANDS[args.command](args)


if __name__ == "__main__":
    main()
