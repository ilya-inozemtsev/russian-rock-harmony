"""Метрики ТЗ §7: словарь, разнообразие, контекстная неожиданность,
историческая новизна, самоповтор. Все агрегаты по группам — равный вес песен."""
from __future__ import annotations

import math
import random
from collections import Counter, defaultdict

BOS = "<s>"


# --- 1–2. Словарь и разнообразие ---------------------------------------------
def ngrams(seq, n):
    return [tuple(seq[i:i + n]) for i in range(len(seq) - n + 1)]


def entropy(counter: Counter) -> float:
    tot = sum(counter.values())
    return -sum(c / tot * math.log2(c / tot) for c in counter.values() if c) if tot else 0.0


def simpson(counter: Counter) -> float:
    tot = sum(counter.values())
    return 1 - sum((c / tot) ** 2 for c in counter.values()) if tot else 0.0


def diversity(seqs: list[list[str]]) -> dict:
    chords = Counter(t for s in seqs for t in s)
    trans = Counter(g for s in seqs for g in ngrams(s, 2))
    h_c, h_t = entropy(chords), entropy(trans)
    out = {
        "events": sum(chords.values()),
        "chord_types": len(chords),
        "entropy_chords": h_c, "eff_vocab_chords": 2 ** h_c, "simpson_chords": simpson(chords),
        "entropy_trans": h_t, "eff_vocab_trans": 2 ** h_t, "simpson_trans": simpson(trans),
    }
    for n in (2, 3, 4, 5):
        out[f"uniq_{n}gram"] = len({g for s in seqs for g in ngrams(s, n)})
    return out


def song_profile(seq):
    return (Counter(seq), Counter(ngrams(seq, 2)), set(ngrams(seq, 3)), set(ngrams(seq, 4)))


def rarefied(seqs: list[list[str]], n_songs: int, reps: int = 200, seed: int = 0, profiles=None) -> dict:
    """Редукция к общему числу песен (ТЗ §7.1): среднее и 95% интервал по повторным выборкам."""
    rng = random.Random(seed)
    prof = profiles or [song_profile(s) for s in seqs]
    acc = defaultdict(list)
    idx = list(range(len(prof)))
    for _ in range(reps if len(prof) > n_songs else 1):
        sample = rng.sample(idx, n_songs) if len(prof) > n_songs else idx
        ch, tr, g3, g4 = Counter(), Counter(), set(), set()
        for i in sample:
            p = prof[i]
            ch.update(p[0]); tr.update(p[1]); g3 |= p[2]; g4 |= p[3]
        acc["chord_types"].append(len(ch))
        acc["eff_vocab_chords"].append(2 ** entropy(ch))
        acc["eff_vocab_trans"].append(2 ** entropy(tr))
        acc["uniq_3gram"].append(len(g3))
        acc["uniq_4gram"].append(len(g4))
    return {k: _summ(v) for k, v in acc.items()}


def _summ(v):
    v = sorted(v)
    return {"mean": sum(v) / len(v), "lo": v[int(0.025 * (len(v) - 1))], "hi": v[int(0.975 * (len(v) - 1))]}


def bootstrap_mean(values: list[float], reps: int = 500, seed: int = 0) -> dict:
    vals = [v for v in values if v is not None]
    if not vals:
        return {"mean": None, "lo": None, "hi": None, "n": 0}
    rng = random.Random(seed)
    means = sorted(sum(rng.choices(vals, k=len(vals))) / len(vals) for _ in range(reps))
    return {"mean": sum(vals) / len(vals), "lo": means[int(0.025 * reps)],
            "hi": means[int(0.975 * reps) - 1], "n": len(vals)}


# --- 3. Контекстная неожиданность: n-граммная модель Witten–Bell -------------
class NGramCounts:
    """Счётчики, которые можно складывать и вычитать — для leave-artist-out
    и скользящих исторических окон без повторного прохода по корпусу."""

    def __init__(self, order: int = 4):
        self.order = order
        self.c = [Counter() for _ in range(order + 1)]  # c[k][(ctx..., tok)], len(ctx)=k-1

    def add_seq(self, seq, sign=1):
        padded = [BOS] * (self.order - 1) + list(seq)
        for i in range(self.order - 1, len(padded)):
            for k in range(1, self.order + 1):
                g = tuple(padded[i - k + 1:i + 1])
                self.c[k][g] += sign
        return self

    def add(self, other: "NGramCounts", sign=1):
        for k in range(1, self.order + 1):
            for g, v in other.c[k].items():
                self.c[k][g] += sign * v
        return self

    def copy(self):
        n = NGramCounts(self.order)
        n.c = [Counter(x) for x in self.c]
        return n


class Stats:
    """Производные счётчики для Witten–Bell: n-граммы, сумма и число типов продолжений."""

    def __init__(self, counts: NGramCounts):
        self.order = counts.order
        self.ng = [{g: v for g, v in c.items() if v > 0} for c in counts.c]
        self.ctx_tot = [Counter() for _ in range(self.order + 1)]
        self.ctx_types = [Counter() for _ in range(self.order + 1)]
        for k in range(1, self.order + 1):
            for g, v in self.ng[k].items():
                self.ctx_tot[k][g[:-1]] += v
                self.ctx_types[k][g[:-1]] += 1
        self.total = sum(self.ng[1].values())
        self.vocab = len(self.ng[1])


class WittenBellModel:
    """Модель = base минус excl (excl ⊆ base). Вычитание вместо пересборки делает
    leave-artist-out и исторические окна без утечек дешёвыми."""

    def __init__(self, base, excl: NGramCounts | None = None):
        self.b = base if isinstance(base, Stats) else Stats(base)
        self.order = self.b.order
        self.ex = [Counter() for _ in range(self.order + 1)]
        self.ex_tot = [Counter() for _ in range(self.order + 1)]
        self.ex_lost = [Counter() for _ in range(self.order + 1)]
        if excl is not None:
            for k in range(1, self.order + 1):
                for g, v in excl.c[k].items():
                    if v <= 0:
                        continue
                    self.ex[k][g] = v
                    self.ex_tot[k][g[:-1]] += v
                    if self.b.ng[k].get(g, 0) <= v:
                        self.ex_lost[k][g[:-1]] += 1
        self.total = self.b.total - sum(self.ex[1].values())
        self.vocab = self.b.vocab - self.ex_lost[1][()]

    def prob(self, ctx: tuple, tok: str) -> float:
        g1 = (tok,)
        p = (self.b.ng[1].get(g1, 0) - self.ex[1].get(g1, 0) + 1) / (self.total + self.vocab + 1)
        for k in range(2, self.order + 1):
            h = ctx[-(k - 1):]
            tot = self.b.ctx_tot[k].get(h, 0) - self.ex_tot[k].get(h, 0)
            if tot <= 0:
                continue
            t = self.b.ctx_types[k][h] - self.ex_lost[k].get(h, 0)
            g = h + (tok,)
            c = self.b.ng[k].get(g, 0) - self.ex[k].get(g, 0)
            p = (c + t * p) / (tot + t)
        return p

    def surprise(self, seq) -> list[float]:
        padded = [BOS] * (self.order - 1) + list(seq)
        return [-math.log2(self.prob(tuple(padded[i - self.order + 1:i]), padded[i]))
                for i in range(self.order - 1, len(padded))]


def counts_by(songs, key, order=4):
    out = defaultdict(lambda: NGramCounts(order))
    for s in songs:
        out[s[key]].add_seq(s["seq"])
    return out


def leave_artist_out_surprise(songs, order=4) -> dict:
    """song_id -> средняя неожиданность (бит/аккорд) под моделью, обученной без этой группы."""
    by_artist = counts_by(songs, "artist_id", order)
    total = NGramCounts(order)
    for c in by_artist.values():
        total.add(c)
    base = Stats(total)
    res = {}
    by_a = defaultdict(list)
    for s in songs:
        by_a[s["artist_id"]].append(s)
    for aid, c in by_artist.items():
        model = WittenBellModel(base, c)
        for s in by_a[aid]:
            sp = model.surprise(s["seq"])
            res[s["song_id"]] = sum(sp) / len(sp)
    return res


# --- 4. Историческая новизна --------------------------------------------------
def historical_novelty(songs, window=10, min_events=1500, max_window=20, order=4) -> dict:
    """Модель на песнях предыдущих `window` лет без целевой группы и без будущего.
    При нехватке данных окно расширяется до max_window с флагом widened;
    иначе балл не выставляется."""
    import bisect
    dated = [s for s in songs if s.get("year")]
    year_counts = defaultdict(lambda: NGramCounts(order))
    ya_counts = defaultdict(lambda: NGramCounts(order))
    ev_year, ev_ya = Counter(), Counter()
    for s in dated:
        year_counts[s["year"]].add_seq(s["seq"])
        ya_counts[(s["year"], s["artist_id"])].add_seq(s["seq"])
        ev_year[s["year"]] += len(s["seq"])
        ev_ya[(s["year"], s["artist_id"])] += len(s["seq"])
    a_years = defaultdict(set)
    for (y, a) in ya_counts:
        a_years[a].add(y)
    base_cache, model_cache, res = {}, {}, {}
    for s in dated:
        y, aid = s["year"], s["artist_id"]
        chosen = None
        for w in range(window, max_window + 1, 5):
            ev = sum(ev_year[yy] for yy in range(y - w, y)) - sum(ev_ya[(yy, aid)] for yy in range(y - w, y))
            if ev >= min_events:
                chosen = w
                break
        if chosen is None:
            res[s["song_id"]] = {"novelty": None, "window": None, "widened": False, "baseline_events": ev}
            continue
        w = chosen
        if (y, w) not in base_cache:
            c = NGramCounts(order)
            for yy in range(y - w, y):
                if yy in year_counts:
                    c.add(year_counts[yy])
            base_cache[(y, w)] = Stats(c)
        mkey = (y, w, aid)
        if mkey not in model_cache:
            ex = NGramCounts(order)
            for yy in a_years[aid]:
                if y - w <= yy < y:
                    ex.add(ya_counts[(yy, aid)])
            model_cache[mkey] = WittenBellModel(base_cache[(y, w)], ex)
        sp = model_cache[mkey].surprise(s["seq"])
        res[s["song_id"]] = {"novelty": sum(sp) / len(sp), "window": w,
                             "widened": w > window, "baseline_events": ev}
    # процентиль относительно современников (±2 года), только песни с баллом
    by_year = defaultdict(list)
    for s in dated:
        v = res[s["song_id"]]["novelty"]
        if v is not None:
            by_year[s["year"]].append(v)
    for s in dated:
        r = res[s["song_id"]]
        r["percentile"] = None
        if r["novelty"] is None:
            continue
        peers = sorted(v for yy in range(s["year"] - 2, s["year"] + 3) for v in by_year.get(yy, []))
        n = len(peers) - 1  # без самой песни
        if n >= 10:
            below = bisect.bisect_left(peers, r["novelty"])
            r["percentile"] = 100 * below / n
    return res


# --- 5. Самоповтор ------------------------------------------------------------
def _cos(a: Counter, b: Counter) -> float:
    num = sum(v * b.get(k, 0) for k, v in a.items())
    da = math.sqrt(sum(v * v for v in a.values()))
    db = math.sqrt(sum(v * v for v in b.values()))
    return num / (da * db) if da and db else 0.0


def self_repetition(seqs: list[list[str]], n=3) -> dict:
    grams = [Counter(ngrams(s, n)) for s in seqs]
    sims = [_cos(grams[i], grams[j]) for i in range(len(seqs)) for j in range(i + 1, len(seqs))]
    four = [set(ngrams(s, 4)) for s in seqs]
    shared = 0
    for i, g in enumerate(four):
        others = set().union(*(four[j] for j in range(len(four)) if j != i))
        shared += bool(g & others)
    return {"mean_pair_sim": sum(sims) / len(sims) if sims else None,
            "share_songs_reusing_4gram": shared / len(seqs) if seqs else None}


def spearman(a: list[float], b: list[float]) -> float:
    def ranks(x):
        order = sorted(range(len(x)), key=lambda i: x[i])
        r = [0] * len(x)
        for rank, i in enumerate(order):
            r[i] = rank
        return r
    ra, rb = ranks(a), ranks(b)
    n = len(a)
    return 1 - 6 * sum((x - y) ** 2 for x, y in zip(ra, rb)) / (n * (n * n - 1))
