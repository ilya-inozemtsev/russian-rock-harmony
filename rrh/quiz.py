"""Данные для игры «Угадай группу по гармонии».

Только хиты: песни групп карты из хит-парадов «Саундтрека» (viz/real/charts.js), у которых есть разбор.
Из каждой — узнаваемый ход из 4 аккордов: начало первого припева (если его нет — куплета),
повторы склеены, хотя бы 3 разных аккорда. На аккорд отдаём бас и звуки (pitch classes),
чтобы страница сыграла его синтезатором. Если в кэше есть 30-секундное превью iTunes
(rrh/previews.py), прикладываем ссылку на него и на страницу песни в Apple Music.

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
N_CH = 4  # аккордов во фрагменте
PREVIEWS = ROOT / "data" / "charts" / "previews.json"


def norm(x):
    x = re.sub(r"\(.*?\)|\[.*?\]", " ", str(x).lower().replace("ё", "е"))
    return re.sub(r"[^a-zа-я0-9]+", " ", x).strip()


SUF = {"maj": "", "min": "m", "min7": "m7", "hdim7": "m7b5", "minmaj7": "m(maj7)", "min6": "m6"}


def label(r):
    """Подпись аккорда для читателя: Am7, Bm7b5, D/F#."""
    lab = C.PC_NAME[r.root_pc] + SUF.get(r.quality, r.quality)
    return lab + (f"/{C.PC_NAME[r.bass_pc]}" if r.bass_pc != r.root_pc else "")


def fragment(d):
    """Начало первого припева (иначе куплета): склеенные повторы, 4 аккорда, хотя бы 3 разных."""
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
        if len(run) >= N_CH and len({c for c, _ in run[:N_CH]}) >= 3:
            return sec, [x for _, x in run[:N_CH]]
    return None, None


def main():
    t = (VIZ / "charts.js").read_text()
    hits = json.loads(t[t.index("=") + 1:].rstrip().rstrip(";"))["hits"]
    prev = json.loads(PREVIEWS.read_text()) if PREVIEWS.exists() else {}

    songs = pd.read_csv(DATA / "songs.csv", usecols=["song_id", "artist_id", "title"], dtype=str)
    songs["tkey"] = songs.title.map(norm)
    sid = songs.drop_duplicates(["artist_id", "tkey"]).set_index(["artist_id", "tkey"]).song_id
    rows, seen = [], set()
    for x in hits:
        key = (x["id"], norm(x["t"]))
        if key in seen or key not in sid.index:
            continue
        seen.add(key)
        rows.append({"song_id": sid[key], "artist_id": x["id"], "title": x["t"], "y": x["y"], "pv": prev.get(f'{x["id"]}|{x["t"]}')})
    pick = pd.DataFrame(rows)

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
        rd = {"id": r.artist_id, "t": re.sub(r"\s*[\(\[].*?[\)\]]", "", r.title).strip() or r.title, "y": int(r.y), "sec": sec, "ch": play}
        if r.pv:
            rd["pv"], rd["am"] = r.pv["p"], r.pv["u"]
        rounds.append(rd)
    groups = sorted({x["id"] for x in rounds})
    out = {"rounds": rounds, "groups": groups}
    (VIZ / "quiz.js").write_text("window.RRH_QUIZ = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"quiz: {len(rounds)} хитов, {len(groups)} групп, с превью {sum('pv' in r for r in rounds)}")


if __name__ == "__main__":
    main()
