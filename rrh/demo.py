"""Синтетический демо-корпус для прототипа.

ВАЖНО: реестр исполнителей — реальные названия из пилотного списка ТЗ (§3.3) с
приблизительными годами начала активности; ВСЯ гармония, названия песен, каталоги и
источники — синтетика. Стилевые параметры групп выбираются случайно (seed от имени),
а не по представлениям о реальной музыке, поэтому результаты демо НЕ являются
выводами о группах. Генератор нужен, чтобы прогнать весь пайплайн (парсинг меток,
H-нотацию, каподастр, оценку тональности, метрики, утечки, покрытие) и визуализации.
"""
from __future__ import annotations

import hashlib
import random

# name, begin, end, genre, flags
SEED_ARTISTS = [
    ("Машина времени", 1969, 2026, "рок", ""),
    ("Аквариум", 1972, 2026, "арт-рок", ""),
    ("Пикник", 1978, 2026, "арт-рок", ""),
    ("АукцЫон", 1978, 2026, "арт-рок", ""),
    ("Зоопарк", 1980, 1991, "рок", ""),
    ("ДДТ", 1980, 2026, "рок", ""),
    ("Кино", 1981, 1990, "постпанк", ""),
    ("Наутилус Помпилиус", 1982, 1997, "рок", ""),
    ("Алиса", 1983, 2026, "рок", ""),
    ("Звуки Му", 1983, 1998, "арт-рок", ""),
    ("Мумий Тролль", 1983, 2026, "поп-рок", "borderline_genre"),
    ("Гражданская оборона", 1984, 2008, "панк", ""),
    ("Телевизор", 1984, 2026, "постпанк", ""),
    ("Агата Кристи", 1985, 2010, "альтернатива", ""),
    ("Ария", 1985, 2026, "метал", ""),
    ("Чайф", 1985, 2026, "рок", ""),
    ("Сектор Газа", 1987, 2000, "панк", ""),
    ("Би-2", 1988, 2026, "рок", "borderline_origin"),
    ("Король и Шут", 1988, 2014, "панк", ""),
    ("Смысловые Галлюцинации", 1989, 2026, "альтернатива", ""),
    ("Ночные снайперы", 1993, 2002, "рок", ""),
    ("Сплин", 1994, 2026, "рок", ""),
    ("Психея", 1995, 2026, "альтернатива", ""),
    ("Кирпичи", 1995, 2026, "рэп-рок", "borderline_genre"),
    ("Дельфин", 1997, 2026, "альтернатива", "solo"),
    ("Земфира", 1998, 2026, "рок", "solo"),
    ("Lumen", 1998, 2026, "альтернатива", ""),
    ("Animal ДжаZ", 2000, 2026, "альтернатива", ""),
    ("Motorama", 2005, 2026, "постпанк", ""),
    ("СБПЧ", 2005, 2026, "инди", "borderline_genre"),
    ("Порнофильмы", 2008, 2026, "панк", ""),
    ("Ploho", 2009, 2026, "постпанк", ""),
    ("Пасош", 2011, 2026, "инди", ""),
    ("Shortparis", 2012, 2026, "арт-рок", ""),
    ("Электрофорез", 2012, 2026, "постпанк", "borderline_genre"),
    ("Комсомольск", 2013, 2026, "инди", ""),
    ("Буерак", 2014, 2026, "инди", ""),
    ("Утро", 2015, 2026, "постпанк", ""),
    # добавлены вручную 13.12.2026: есть разборы, но не было в Wikidata/Last.fm-кандидатах
    ("1.5кг Отличного Пюре", 2003, 2026, "альт-рок", ""),
    ("Сметана band", 2015, 2026, "панк-рок", ""),
    ("Noize MC", 2003, 2026, "рэп-рок", "borderline_genre"),
]

POWER_BY_GENRE = {"панк": 0.55, "метал": 0.6, "рэп-рок": 0.4, "альтернатива": 0.25}

MAJOR_BASE = ["I", "IV", "V", "vi", "ii", "iii"]
MINOR_BASE = ["i", "iv", "v", "bVI", "bIII", "bVII"]
MAJOR_EXTRA = ["bVII", "II", "iv", "bVI", "bIII", "III", "VI", "bII", "#ivo", "v", "I7", "IV7"]
MINOR_EXTRA = ["V", "IV", "bII", "ii", "iio", "VII", "III", "vi", "V7", "bV", "II", "biii"]

# «Эпохальные» петли — дрейф популярности во времени (для исторической новизны)
ERA_LOOPS = [
    ("major", ["I", "IV", "V", "IV"], 1965, 1990),
    ("minor", ["i", "iv", "v", "i"], 1965, 1992),
    ("minor", ["i", "bVII", "bVI", "bVII"], 1980, 2005),
    ("minor", ["i", "bVI", "bIII", "bVII"], 1993, 2026),
    ("major", ["I", "V", "vi", "IV"], 1998, 2026),
    ("minor", ["i", "bIII", "bVII", "iv"], 2008, 2026),
    ("major", ["vi", "IV", "I", "V"], 2003, 2026),
]

DEG = {"I": 0, "II": 2, "III": 4, "IV": 5, "V": 7, "VI": 9, "VII": 11}
SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]


def _rng(*parts) -> random.Random:
    h = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return random.Random(int(h[:12], 16))


def roman_to_chord(rn: str, tonic: int, power=False, ext=False, rng=None):
    """'bVI' -> (root_pc, quality_suffix)"""
    acc = 0
    s = rn
    while s and s[0] in "b#":
        acc += -1 if s[0] == "b" else 1
        s = s[1:]
    i = 0
    while i < len(s) and s[i].upper() in "IV":
        i += 1
    num, suf = s[:i], s[i:]
    root = (tonic + DEG[num.upper()] + acc) % 12
    minor = num.islower()
    if suf == "o":
        q = "dim"
    elif suf == "7":
        q = "m7" if minor else "7"
    elif power and suf == "":
        q = "5"
    else:
        q = "m" if minor else ""
        if ext and rng and suf == "":
            q += rng.choice(["7", "sus4" if not minor else "7", "add9" if not minor else "m7"[1:]])
            q = q.replace("mm", "m")
    return root, q


def make_style(name, genre):
    r = _rng("style", name)
    return {
        "p_minor": r.uniform(0.2, 0.85),
        "richness": r.randint(1, 9),
        "chromatic": r.uniform(0.0, 0.35),
        "power": min(0.9, POWER_BY_GENRE.get(genre, 0.08) + r.uniform(-0.05, 0.15)),
        "loopiness": r.uniform(0.15, 0.75),
        "ext": r.uniform(0.0, 0.3),
        "era_follow": r.uniform(0.1, 0.6),
    }


def gen_song_romans(style, mode, year, sig_loops, rng):
    base = MAJOR_BASE if mode == "major" else MINOR_BASE
    extra = (MAJOR_EXTRA if mode == "major" else MINOR_EXTRA)[: style["richness"]]
    pool = base + extra
    weights = [3.0] * len(base) + [style["chromatic"] * 6] * len(extra)
    era = [l for m, l, a, b in ERA_LOOPS if m == mode and a <= year <= b]

    def make_loop():
        x = rng.random()
        if sig_loops[mode] and x < style["loopiness"]:
            return list(rng.choice(sig_loops[mode]))
        if era and x < style["loopiness"] + style["era_follow"] * 0.6:
            return list(rng.choice(era))
        n = rng.choice([2, 3, 4, 4, 4, 5, 6])
        tonic = base[0]
        loop = [tonic] + [rng.choices(pool, weights)[0] for _ in range(n - 1)]
        return loop

    sections = []
    form = rng.choice([["verse", "chorus", "verse", "chorus"],
                       ["intro", "verse", "chorus", "verse", "chorus", "bridge", "chorus"],
                       ["verse", "verse", "chorus", "verse", "chorus"]])
    loops = {}
    for sec in form:
        if sec not in loops:
            loops[sec] = make_loop()
        reps = rng.choice([1, 2, 2, 3]) if sec != "intro" else 1
        sections.append((sec, loops[sec] * reps))
    return sections


def render_label(root, q, rng, h_notation=False, flat=False, slash=False):
    names = FLAT if flat else SHARP
    name = names[root]
    if h_notation:
        name = {"B": "H", "Bb": "B", "A#": "B"}.get(name, name)
    label = name + q
    if slash and q in ("", "m"):
        bass = (root + rng.choice([4, 7, 10])) % 12
        bn = names[bass]
        if h_notation:
            bn = {"B": "H", "Bb": "B", "A#": "B"}.get(bn, bn)
        label += "/" + bn
    return label


GENRE_RULES = [
    ("рэп-рок", ("rap rock", "rapcore", "rap metal")),
    ("метал", ("metal",)),
    ("постпанк", ("post-punk", "new wave", "gothic rock", "coldwave", "darkwave", "cold wave")),
    ("панк", ("punk", "hardcore", "oi!", "ska")),
    ("инди", ("indie", "shoegaze", "dream pop", "britpop", "noise")),
    ("альтернатива", ("alternative", "grunge", "emo", "post-rock", "experimental", "industrial")),
    ("арт-рок", ("art rock", "progressive", "psychedelic", "avant")),
    ("фолк-рок", ("folk",)),
    ("поп-рок", ("pop",)),
]
ALIASES = {"наутилус помпилиус": "nautilus pompilius", "ночные снайперы": "ночные снайперы"}


def _norm(s):
    import re as _re
    return _re.sub(r"\s*\(.*?\)", "", (s or "")).lower().replace("ё", "е").strip()


def _genre(gs):
    g = gs.lower()
    for name, keys in GENRE_RULES:
        if any(k in g for k in keys):
            return name
    return "рок"


def load_registry(path):
    """Реестр: Wikidata-группы (не персоны) + пилотные сиды из ТЗ.
    Возвращает list of dict(name, begin, end, genre, flags, pop, qid, mbid, en, year_known)."""
    import json as _json
    from pathlib import Path as _P
    rows = _json.loads(_P(path).read_text()) if path and _P(path).exists() else []
    seeds = {_norm(ALIASES.get(n.lower(), n)): (n, b, e, g, f) for n, b, e, g, f in SEED_ARTISTS}
    out, used = [], set()
    for x in rows:
        if "human" in x:
            continue
        name = x.get("ruLabel") or x["aLabel"]
        names = {_norm(name), _norm(x.get("en")), _norm(x["aLabel"])}
        seed = next((seeds[k] for k in names if k in seeds), None)
        cs = x.get("countries", "")
        flags = []
        if not ("Q159" in cs or "Q2184" in cs):
            flags.append("non_ru")
        genre = _genre(x.get("genres", ""))
        if genre in ("поп-рок", "рэп-рок"):
            flags.append("borderline_genre")
        y = int(x["y"]) if x.get("y") and 1950 < int(x["y"]) <= 2026 else None
        rec = {"name": _clean(name), "begin": y, "end": None, "genre": genre, "flags": flags,
               "pop": x.get("sl", 1), "qid": x["qid"], "mbid": x.get("mbid", ""), "en": x.get("en", ""),
               "wd_genres": x.get("genres", ""), "pilot": False}
        if seed:
            used.add(_norm(ALIASES.get(seed[0].lower(), seed[0])))
            rec.update(name=seed[0], begin=seed[1], end=seed[2], genre=seed[3], pilot=True,
                       flags=[f for f in seed[4].split(",") if f] + [f for f in flags if f == "non_ru"])
        out.append(rec)
    for k, (n, b, e, g, f) in seeds.items():
        if k not in used:
            out.append({"name": n, "begin": b, "end": e, "genre": g, "flags": [x for x in f.split(",") if x],
                        "pop": 15, "qid": "", "mbid": "", "en": "", "wd_genres": "", "pilot": True})
    # Last.fm: кандидаты с тегом russian и рок-тегами (ТЗ §3.1, п.1) -> только то, чего нет в Wikidata
    import math as _m
    lf = _P(path).parent / "lastfm_classified.csv" if path else None
    if lf and lf.exists():
        import pandas as _pd
        df = _pd.read_csv(lf).fillna({"top_tags": ""})
        known = {}
        for r in out:
            for k in (_norm(r["name"]), _norm(r["en"])):
                if k:
                    known[k] = r
        for x in df.itertuples():
            rank = x.rank if x.rank == x.rank else None
            lpop = max(1, round(30 - 7 * _m.log10(rank))) if rank else 2
            k = _norm(x.name)
            if k in known:
                known[k]["pop"] = max(known[k]["pop"], lpop)
                known[k]["lastfm"] = True
                continue
            if x.verdict not in ("rock", "borderline"):
                continue
            flags = ["lastfm_only", "origin_unverified"]
            if x.verdict == "borderline":
                flags.append("borderline_genre")
            rec = {"name": x.name, "begin": None, "end": None, "genre": _genre(x.top_tags.replace("|", " ")),
                   "flags": flags, "pop": lpop, "qid": "", "mbid": "", "en": "", "wd_genres": "",
                   "pilot": False, "lastfm": True, "lf_tags": x.top_tags}
            out.append(rec)
            known[k] = rec
    # Сверка с MusicBrainz (rrh.mbverify): страна по месту основания, год, тип, MBID
    mbv = _P(path).parent / "mb_verified.csv" if path else None
    if mbv and mbv.exists():
        import pandas as _pd
        v = _pd.read_csv(mbv, dtype=str).fillna("").set_index("name").to_dict("index")
        for r in out:
            if "lastfm_only" not in r["flags"]:
                continue
            x = v.get(r["name"])
            hint = any(w in (r.get("lf_tags") or "") for w in ("ukrain", "belarus", "kazakh", "украин", "беларус"))
            if not x or x.get("method") in ("not_found", "error", ""):
                if hint:
                    r["flags"] = [f for f in r["flags"] if f != "origin_unverified"] + ["non_ru"]
                continue
            r["mbid"] = x["mbid"]
            if x["origin"] == "ru":
                r["flags"] = [f for f in r["flags"] if f != "origin_unverified"]
                r["origin_city"] = x.get("begin_area") or x.get("area")
            elif x["origin"] == "other":
                r["flags"] = [f for f in r["flags"] if f != "origin_unverified"] + ["non_ru"]
            if x.get("begin", "").isdigit() and 1950 < int(x["begin"]) <= 2026:
                r["begin"] = int(x["begin"])
            if x.get("end", "").isdigit():
                r["end"] = int(x["end"])
            if x.get("type") == "Person" and "solo" not in r["flags"]:
                r["flags"].append("solo")
        # дубли по MBID (Борис Гребенщиков / Boris Grebenshikov, Zемфира / Земфира)
        by_mb = {}
        for r in out:
            if r.get("mbid"):
                if r["mbid"] in by_mb:
                    keep = by_mb[r["mbid"]]
                    if r["pop"] > keep["pop"] and "lastfm_only" in keep["flags"]:
                        keep, r = r, keep
                        by_mb[keep["mbid"]] = keep
                    keep["pop"] = max(keep["pop"], r["pop"])
                    r["dup_of"] = keep["name"]
                else:
                    by_mb[r["mbid"]] = r
        out = [r for r in out if not r.get("dup_of")]
    # дубли по имени (разные QID с одинаковой подписью) -> оставляем более известный
    best = {}
    for r in out:
        k = _norm(r["name"])
        if k not in best or r["pop"] > best[k]["pop"]:
            best[k] = r
    return sorted(best.values(), key=lambda r: (-r["pop"], r["name"]))


def _clean(name):
    import re as _re
    return _re.sub(r"\s*\((группа|band|музыкальный коллектив)\)", "", name, flags=_re.I).strip()


def build_demo(seed=7, registry_path=None):
    artists, songs, sources, raw = [], [], [], []
    reg = load_registry(registry_path)
    for idx, R in enumerate(reg):
        name, genre = R["name"], R["genre"]
        r = _rng("cat", name, seed)
        flags = list(R["flags"])
        begin = R["begin"]
        if begin is None:
            begin = r.randint(1985, 2018)
            flags.append("year_imputed")
        end = R["end"] or min(2026, begin + r.randint(4, 35))
        flags = ",".join(dict.fromkeys(flags))
        aid = f"A{idx:04d}"
        style = make_style(name, genre)
        artists.append({
            "artist_id": aid, "canonical_name": name, "aliases": R["en"], "origin": "RU" if "non_ru" not in flags else "ex-USSR",
            "origin_evidence": f"https://www.wikidata.org/wiki/{R['qid']}" if R["qid"] else "ТЗ §3.3 (пилот)",
            "language": "", "genres": genre, "wd_genres": R["wd_genres"] or R.get("lf_tags", ""), "begin_year": begin, "end_year": end,
            "mbid": R["mbid"], "wikidata_id": R["qid"], "genius_id": "", "lastfm_url": "",
            "status": "review" if (flags and flags != "year_imputed") else "accepted",
            "decision_reason": flags or ("pilot seed" if R["pilot"] else "wikidata"), "flags": flags,
            "is_solo": "solo" in flags, "popularity": R["pop"], "pilot": R["pilot"],
            "origin_city": R.get("origin_city") or "",
        })
        pop = R["pop"]
        # сигнатурные петли группы -> самоповтор
        sig = {"major": [], "minor": []}
        for m in ("major", "minor"):
            for _ in range(r.randint(1, 3)):
                b = MAJOR_BASE if m == "major" else MINOR_BASE
                sig[m].append([b[0]] + [r.choice(b + (MAJOR_EXTRA if m == "major" else MINOR_EXTRA)[: style["richness"]]) for _ in range(3)])
        span = max(1, min(end, 2026) - begin)
        n_albums = max(1, min(14, span // 3 + 1, (1 + pop // 3 + r.randint(0, 2)) if pop > 4 else r.randint(1, 2)))
        song_no = 0
        for al in range(n_albums):
            year = begin + int(span * al / max(1, n_albums - 1)) if n_albums > 1 else begin
            year = min(year, 2026)
            for t in range(r.randint(8, 12)):
                song_no += 1
                sid = f"{aid}-S{song_no:03d}"
                popularity = r.paretovariate(1.3)  # хиты — длинный хвост
                is_cover = r.random() < 0.03
                is_instr = r.random() < 0.04
                songs.append({
                    "song_id": sid, "artist_id": aid, "title": f"Демо-песня {song_no}",
                    "release_date": f"{year}-01-01" if r.random() > 0.03 else "",
                    "year": year if r.random() > 0.03 else None,
                    "album": f"Демо-альбом {al + 1}", "work_id": "", "recording_id": "",
                    "version_flags": "cover" if is_cover else "",
                    "is_instrumental": is_instr, "popularity": round(popularity, 3),
                    "eligible": not is_cover,
                })
                # наличие гармонии зависит от популярности -> смещение к хитам
                p_have = min(0.95, 0.03 + 0.022 * pop + 0.08 * popularity)
                if r.random() > p_have:
                    continue
                mode = "minor" if r.random() < style["p_minor"] else "major"
                tonic = r.randrange(12)
                gyear = year or begin
                sections = gen_song_romans(style, mode, gyear, sig, r)
                st = r.random()
                stype = "amdm" if st < 0.72 else "gp" if st < 0.87 else "audio"
                src_id = f"{sid}-{stype}"
                h_not = stype == "amdm" and r.random() < 0.15
                flat = r.random() < 0.5
                capo = r.choice([0, 0, 0, 2, 3]) if stype == "amdm" else 0
                sources.append({
                    "song_id": sid, "source_id": src_id, "type": stype,
                    "url": f"demo://{stype}/{sid}", "retrieved_at": "2026-12-12",
                    "rights_status": "synthetic", "access_status": "demo",
                    "version": "demo-0.1", "quality_status": "unvalidated",
                    "capo": capo, "h_notation": h_not,
                })
                t_sec = 0.0
                ev = 0
                for sec, romans in sections:
                    for rn in romans:
                        power = r.random() < style["power"]
                        ext = r.random() < style["ext"]
                        root, q = roman_to_chord(rn, tonic, power, ext, r)
                        truth = render_label(root, q, r, flat=flat)
                        shown_root = (root - capo) % 12  # аппликатура при каподастре
                        label = render_label(shown_root, q, r, h_notation=h_not, flat=flat,
                                             slash=r.random() < 0.05)
                        dur = r.choice([2.0, 2.0, 4.0, 1.0]) if stype == "audio" else None
                        conf = None
                        if stype == "audio":
                            # имитация ошибок распознавания: дисторшн и квинты путают качество
                            conf = round(r.uniform(0.45, 0.99), 2)
                            if conf < 0.6 and r.random() < 0.5:
                                label = render_label((root + r.choice([5, 7, 9])) % 12, r.choice(["", "m"]), r, flat=flat)
                            elif q == "5" and r.random() < 0.6:
                                label = render_label(root, r.choice(["", "m"]), r, flat=flat)
                        raw.append({
                            "song_id": sid, "source_id": src_id, "segment_id": sec,
                            "event_index": ev, "start_sec": t_sec if dur else None,
                            "end_sec": t_sec + dur if dur else None, "raw_label": label,
                            "truth_label": truth, "section": sec, "confidence": conf,
                            "true_tonic": tonic, "true_mode": mode,
                        })
                        if dur:
                            t_sec += dur
                        ev += 1
    return artists, songs, sources, raw
