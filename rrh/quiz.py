"""Данные для игры «Угадай группу по гармонии».

Берём самые известные группы карты и их самые известные песни (просмотры разбора на AmDm
и попадание в хит-парады «Саундтрека»), из каждой — узнаваемый фрагмент: первый припев
(если его нет — первый куплет), повторы склеены, 4–8 аккордов. На аккорд отдаём
бас и звуки (pitch classes), чтобы страница могла сыграть его синтезатором.

    RRH_MODE=real python3 -m rrh.quiz   → viz/real/quiz.js
"""
import json
import re
from pathlib import Path

import pandas as pd

from . import chords as C

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data_real"
VIZ = ROOT / "viz" / "real"
N_GROUPS = 40       # самые известные группы (Last.fm)
SONGS_PER_GROUP = 5  # их самые просматриваемые разборы
MIN_CH, MAX_CH = 4, 8


def norm(x):
    x = re.sub(r"\(.*?\)|\[.*?\]", " ", str(x).lower().replace("ё", "е"))
    return re.sub(r"[^a-zа-я0-9]+", " ", x).strip()


SUF = {"maj": "", "min": "m", "min7": "m7", "hdim7": "m7b5", "minmaj7": "m(maj7)", "min6": "m6"}


def label(r):
    """Подпись аккорда для читателя: Am7, Bm7b5, D/F#."""
    lab = C.PC_NAME[r.root_pc] + SUF.get(r.quality, r.quality)
    return lab + (f"/{C.PC_NAME[r.bass_pc]}" if r.bass_pc != r.root_pc else "")


def fragment(d):
    """Первый припев (иначе первый куплет): склеенные повторы, 4–8 аккордов, хотя бы 3 разных."""
    for sec in ("chorus", "verse", "intro"):
        idx = d.index[d.section == sec]
        if not len(idx):
            continue
        run = []
        start = d.index.get_loc(idx[0])
        for _, r in d.iloc[start:].iterrows():  # первый непрерывный кусок этой секции
            if r.section != sec:
                break
            if not run or run[-1][0] != r.canonical:
                run.append((r.canonical, r))
        if len(run) >= MIN_CH and len({c for c, _ in run}) >= 3:
            return sec, [x for _, x in run[:MAX_CH]]
    return None, None


def main():
    t = (VIZ / "data.js").read_text()
    D = json.loads(t[t.index("=") + 1:].rstrip().rstrip(";"))
    on = [a for a in D["artists"] if a["eligibility"] == "ok" and a.get("eff_vocab_chords_mean") is not None
          and "non_ru" not in a["flags"] and "origin_unverified" not in a["flags"]]
    top = sorted(on, key=lambda a: -a["pop"])[:N_GROUPS]
    ids = {a["id"] for a in top}

    songs = pd.read_csv(DATA / "songs.csv", usecols=["song_id", "artist_id", "title"], dtype=str)
    songs = songs[songs.artist_id.isin(ids)].copy()
    songs["tkey"] = songs.title.map(norm)

    # известность песни: просмотры разбора на AmDm (по названию группы и песни)
    am = pd.read_csv(ROOT / "data" / "real" / "amdm_chords.csv", usecols=["amdm_artist", "title", "views"], dtype=str)
    am["views"] = pd.to_numeric(am.views, errors="coerce").fillna(0)
    am["akey"] = am.amdm_artist.map(norm)
    am["tkey"] = am.title.map(norm)
    views = am.groupby(["akey", "tkey"]).views.max()
    name = {a["id"]: norm(a["name"]) for a in top}
    songs["views"] = [views.get((name[a], tk), 0) for a, tk in zip(songs.artist_id, songs.tkey)]

    # плюс хиты из чартов
    hits = set()
    cj = VIZ / "charts.js"
    if cj.exists():
        t = cj.read_text()
        for x in json.loads(t[t.index("=") + 1:].rstrip().rstrip(";"))["hits"]:
            hits.add((x["id"], norm(x["t"])))
    songs["hit"] = [(a, tk) in hits for a, tk in zip(songs.artist_id, songs.tkey)]

    songs = songs.sort_values(["hit", "views"], ascending=False).drop_duplicates(["artist_id", "tkey"])
    pick = pd.concat([g.head(SONGS_PER_GROUP) for _, g in songs.groupby("artist_id")])
    pick = pick[(pick.views > 0) | pick.hit]

    ch = pd.read_csv(DATA / "chords.csv", usecols=["song_id", "event_index", "canonical", "section", "root_pc", "bass_pc", "quality"],
                     dtype={"song_id": str})
    ch = ch[ch.song_id.isin(pick.song_id)].sort_values(["song_id", "event_index"])
    by = dict(tuple(ch.groupby("song_id")))
    rounds = []
    for r in pick.itertuples():
        d = by.get(r.song_id)
        if d is None:
            continue
        d = d.reset_index(drop=True)
        sec, frag = fragment(d)
        if not frag:
            continue
        play = []
        for x in frag:
            pcs = sorted({(int(x.root_pc) + i) % 12 for i in C.QUALITY_INTERVALS[x.quality]})
            play.append([label(x), int(x.bass_pc), pcs])
        rounds.append({"id": r.artist_id, "t": r.title, "sec": sec, "ch": play, "hit": bool(r.hit), "views": int(r.views)})
    groups = sorted({x["id"] for x in rounds})
    out = {"rounds": rounds, "groups": groups}
    (VIZ / "quiz.js").write_text("window.RRH_QUIZ = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"quiz: {len(rounds)} песен, {len(groups)} групп")


if __name__ == "__main__":
    main()
