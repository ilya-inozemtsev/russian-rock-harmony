"""Проба: аккорды по 30-секундным фрагментам iTunes против человеческих разборов akkords.pro.

Распознавание — базовое, без внешних библиотек: STFT -> хрома (12 нот) -> шаблоны 24 мажорных/минорных
трезвучий -> сглаживание Витерби. Фрагменты скачиваются во временную папку и удаляются сразу после разбора.

python -m rrh.audio_probe 50
"""
from __future__ import annotations

import json
import random
import re
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import wave
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import chords as C
from .real import _norm, ALIASES

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "real" / "audio_probe.jsonl"
_CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
NOTE = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


# --- iTunes ------------------------------------------------------------------------
def _get(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": "rrh-research/0.1"})
    with urllib.request.urlopen(req, timeout=30, context=_CTX) as r:
        data = r.read()
    return data if binary else json.loads(data.decode("utf-8"))


def find_preview(artist, title):
    q = urllib.parse.urlencode({"term": f"{artist} {title}", "entity": "song", "limit": 15, "country": "ru"})
    res = _get(f"https://itunes.apple.com/search?{q}").get("results", [])
    na, nt = _norm(artist), _norm(title)
    best = None
    for r in res:
        ra, rt = _norm(r.get("artistName", "")), _norm(r.get("trackName", ""))
        if not r.get("previewUrl"):
            continue
        a_ok = na and (na in ra or ra in na)
        t_ok = nt and (rt.startswith(nt) or nt.startswith(rt) or nt in rt)
        if a_ok and t_ok:
            # оригинал важнее кавера/живой версии
            score = ("live" in rt or "концерт" in rt or "remix" in rt) * -1
            if best is None or score > best[0]:
                best = (score, r)
    return best[1] if best else None


# --- распознавание -------------------------------------------------------------------
def load_wav(m4a: Path, sr=22050):
    wav = m4a.with_suffix(".wav")
    subprocess.run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{sr}", "-c", "1", str(m4a), str(wav)],
                   check=True, capture_output=True)
    with wave.open(str(wav)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    wav.unlink()
    return x, sr


def chroma(x, sr, n=8192, hop=2048):
    win = np.hanning(n).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::hop] * win
    mag = np.abs(np.fft.rfft(frames, axis=1))
    freqs = np.fft.rfftfreq(n, 1 / sr)
    sel = (freqs >= 65) & (freqs <= 2000)
    midi = 69 + 12 * np.log2(freqs[sel] / 440.0)
    pc = np.round(midi).astype(int) % 12
    # подавляем «ширину» пика: берём только бины близко к темперированным нотам
    near = np.abs(midi - np.round(midi)) < 0.3
    m = np.log1p(100 * mag[:, sel][:, near])
    ch = np.zeros((len(frames), 12), np.float32)
    for k in range(12):
        ch[:, k] = m[:, pc[near] == k].sum(1)
    ch -= ch.min(1, keepdims=True)
    ch /= np.linalg.norm(ch, axis=1, keepdims=True) + 1e-9
    return ch, hop / sr


def templates():
    T, labels = [], []
    for r in range(12):
        for q, iv in (("", (0, 4, 7)), ("m", (0, 3, 7))):
            t = np.zeros(12, np.float32)
            t[[(r + i) % 12 for i in iv]] = 1.0
            t[r] += 0.5   # основной тон обычно громче (бас)
            T.append(t / np.linalg.norm(t))
            labels.append(NOTE[r] + q)
    return np.array(T), labels


def viterbi(scores, stay=0.97):
    n, k = scores.shape
    lp_stay, lp_move = np.log(stay), np.log((1 - stay) / (k - 1))
    emit = scores * 12  # «температура» эмиссий
    dp, back = emit[0].copy(), np.zeros((n, k), int)
    for t in range(1, n):
        best_prev = dp.max()
        arg_prev = dp.argmax()
        stay_v = dp + lp_stay
        move_v = best_prev + lp_move
        take_stay = stay_v >= move_v
        back[t] = np.where(take_stay, np.arange(k), arg_prev)
        dp = np.where(take_stay, stay_v, move_v) + emit[t]
    path = [int(dp.argmax())]
    for t in range(n - 1, 0, -1):
        path.append(int(back[t][path[-1]]))
    return path[::-1]


def recognize(m4a: Path):
    x, sr = load_wav(m4a)
    ch, dt = chroma(x, sr)
    T, labels = templates()
    path = viterbi(ch @ T.T)
    segs = []
    for i, p in enumerate(path):
        if segs and segs[-1][0] == labels[p]:
            segs[-1][1] += dt
        else:
            segs.append([labels[p], dt])
    return [(l, round(d, 2)) for l, d in segs if d >= 0.3]


# --- сравнение -----------------------------------------------------------------------
def human_chords(rec):
    out = []
    h_not = any(e[0].startswith("H") for e in rec["events"])
    for lab, _ in rec["events"]:
        try:
            ch = C.transpose(C.parse_chord(lab, h_notation=h_not), int(rec.get("capo") or 0))
        except Exception:  # noqa: BLE001
            continue
        out.append(ch)
    return out


def triad(ch):
    """Корень + мажор/минор; квинтаккорды (power) -> только корень."""
    iv = set(C.QUALITY_INTERVALS[ch.quality])
    if 3 not in iv and 4 not in iv:
        return (ch.root_pc, None)
    return (ch.root_pc, "m" if 3 in iv and 4 not in iv else "")


def _compare_at(hum, aud, t):
    """Сравнение при сдвиге разбора на t полутонов (разборы часто в «удобной» тональности)."""
    hroots = Counter((c.root_pc + t) % 12 for c in hum)
    htri = Counter(((r + t) % 12, q) for r, q in (triad(c) for c in hum))
    tot = sum(d for _, d in aud) or 1
    root_prec = tri_prec = 0.0
    aroots = Counter()
    for l, d in aud:
        c = C.parse_chord(l)
        aroots[c.root_pc] += d
        if c.root_pc in hroots:
            root_prec += d
        if (c.root_pc, "m" if l.endswith("m") else "") in htri or (c.root_pc, None) in htri:
            tri_prec += d
    top_h = [r for r, _ in hroots.most_common(3)]
    top_recall = sum(aroots[r] / tot >= 0.05 for r in top_h) / max(1, len(top_h))
    return {"root_prec": root_prec / tot, "triad_prec": tri_prec / tot, "top3_root_recall": top_recall}


def compare(hum, aud):
    best = max(((t, _compare_at(hum, aud, t)) for t in range(12)), key=lambda kv: (kv[1]["triad_prec"], kv[1]["root_prec"]))
    t, res = best
    res = dict(res, shift=t if t <= 6 else t - 12, **{"as_is_" + k: v for k, v in _compare_at(hum, aud, 0).items()})
    return res


def pick_songs(n, seed=1):
    reg = __import__("pandas").read_csv(DATA / "artists.csv", dtype=str).fillna("")
    ok = reg[~reg["flags"].str.contains("non_ru|origin_unverified")]
    names = {_norm(x) for x in ok.canonical_name}
    by_art = defaultdict(list)
    for line in (DATA / "real" / "akkords_songs.jsonl").read_text().splitlines():
        s = json.loads(line)
        k = ALIASES.get(_norm(s["artist"]), _norm(s["artist"]))
        if k in names and len(s["events"]) >= 8:
            s["_artist_clean"] = re.sub(r"\s*\(.*?\)", "", s["artist"]).strip()
            by_art[k].append(s)
    rnd = random.Random(seed)
    pool = []
    for k, v in by_art.items():
        rnd.shuffle(v)
        pool.extend(v[:4])   # не больше 4 песен от группы — чтобы не мерить одну «Кино»
    rnd.shuffle(pool)
    return pool[: n * 2]     # запас: не у всех найдётся фрагмент


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    OUT.parent.mkdir(parents=True, exist_ok=True)
    res, tmp = [], Path(tempfile.mkdtemp(prefix="rrh_prev_"))
    rnd = random.Random(7)
    for s in pick_songs(n):
        if len(res) >= n:
            break
        try:
            hit = find_preview(s["_artist_clean"], s["title"])
        except Exception as e:  # noqa: BLE001
            print("itunes error", e, flush=True); time.sleep(10); continue
        time.sleep(3.2)        # iTunes Search: ~20 запросов в минуту
        if not hit:
            continue
        f = tmp / "p.m4a"
        f.write_bytes(_get(hit["previewUrl"], binary=True))
        try:
            aud = recognize(f)
        finally:
            f.unlink(missing_ok=True)
        hum = human_chords(s)
        if not aud or not hum:
            continue
        cmp_ = compare(hum, aud)
        res.append({"artist": s["_artist_clean"], "title": s["title"], "itunes": f'{hit["artistName"]} — {hit["trackName"]}',
                    "human": " ".join(c.canonical for c in hum[:24]), "audio": " ".join(l for l, _ in aud[:24]), **cmp_})
        print(f'{len(res):2d}. {s["_artist_clean"]} — {s["title"]}: корни {cmp_["root_prec"]:.0%}, '
              f'трезвучия {cmp_["triad_prec"]:.0%}, сдвиг {cmp_["shift"]:+d}', flush=True)
    tmp.rmdir()
    # базовая линия: сравнение с разбором СЛУЧАЙНОЙ другой песни (сколько «совпадает» само собой)
    base = []
    for i, r in enumerate(res):
        j = rnd.choice([k for k in range(len(res)) if k != i]) if len(res) > 1 else i
        hum = []
        for t in res[j]["human"].split():
            try:
                hum.append(C.parse_chord(t))
            except Exception:  # noqa: BLE001
                pass
        aud = [(t, 1.0) for t in r["audio"].split()]
        base.append(compare(hum, aud))
    with OUT.open("w") as f:
        for r in res:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    avg = lambda rows, k: sum(float(x[k]) for x in rows) / max(1, len(rows))  # noqa: E731
    print(f"\nпесен: {len(res)}")
    for k, t in (("root_prec", "время на «правильных» корнях"), ("triad_prec", "время на правильных трезвучиях"),
                 ("top3_root_recall", "найдены 3 главных корня разбора"), ("as_is_root_prec", "корни без сдвига тональности")):
        print(f"{t:34s} {avg(res, k):6.0%}   (случайная чужая песня: {avg(base, k):.0%})")
    sh = Counter(r["shift"] for r in res)
    print("сдвиг разбора относительно записи:", ", ".join(f"{k:+d}: {v}" for k, v in sh.most_common()))


if __name__ == "__main__":
    main()
