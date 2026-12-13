"""Гармонический профиль каждой группы для сравнения на карте.

    RRH_MODE=real python3 -m rrh.profiles   → viz/real/profiles.js

На группу: доля минорных песен, из чего состоят аккорды (мажор, минор, септаккорды…),
самые частые ступени, самые частые ходы из 4 аккордов (повороты одного круга склеены),
сколько разных аккордов в типичной песне.
"""
import json
from collections import Counter

import pandas as pd

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data_real"
VIZ = ROOT / "viz" / "real"

QGROUP = {"maj": "мажор", "min": "минор", "7": "септ", "min7": "септ", "maj7": "септ", "hdim7": "септ",
          "dim7": "септ", "minmaj7": "септ", "5": "квинта", "sus4": "задерж.", "sus2": "задерж.",
          "dim": "уменьш./увелич.", "aug": "уменьш./увелич."}


def canon_loop(t):
    """Один круг — один ход: из поворотов берём тот, что начинается с тоники (или первый по алфавиту)."""
    rots = [t[i:] + t[:i] for i in range(len(t))]
    tonic = [r for r in rots if r[0] in ("I", "i")]
    return min(tonic or rots)


def main():
    sc = pd.read_csv(DATA / "scores_artists.csv")
    ok = set(sc[sc.eligibility == "ok"].artist_id)
    c = pd.read_csv(DATA / "chords.csv", usecols=["song_id", "roman_label", "quality", "mode"], dtype=str)
    c["aid"] = c.song_id.str[:5]
    c = c[c.aid.isin(ok)]
    out = {}
    for aid, d in c.groupby("aid"):
        songs = d.groupby("song_id")
        minor = (songs["mode"].first() == "minor").mean()
        q = d.quality.map(lambda x: QGROUP.get(x, "другие")).value_counts(normalize=True)
        deg = d.roman_label.value_counts(normalize=True).head(8)
        loops, per_song = Counter(), []
        for _, x in songs:
            seq = [t for i, t in enumerate(x.roman_label) if i == 0 or x.roman_label.iloc[i - 1] != t]
            per_song.append(len(set(seq)))
            loops.update({canon_loop(tuple(seq[i:i + 4])) for i in range(len(seq) - 3) if len(set(seq[i:i + 4])) >= 3})
        n = songs.ngroups
        out[aid] = {
            "minor": round(minor, 3),
            "q": {k: round(v, 3) for k, v in q.items()},
            "deg": [[k, round(v, 3)] for k, v in deg.items()],
            "loops": [[" – ".join(k), round(v / n, 3)] for k, v in loops.most_common(3)],
            "per_song": float(pd.Series(per_song).median()),
        }
    js = "window.RRH_PROFILES = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (VIZ / "profiles.js").write_text(js)
    print(f"profiles: {len(out)} групп, {len(js) // 1024} KB")


if __name__ == "__main__":
    main()
