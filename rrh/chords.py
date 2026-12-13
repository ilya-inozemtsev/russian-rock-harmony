"""Парсинг и нормализация аккордовых меток (ТЗ §6).

raw_label -> root_pc, bass_pc, quality, extensions; оценка тональности;
относительные ступени (roman_label). Power chords не превращаются в мажор/минор.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

NOTE_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11, "H": 11}
PC_NAME = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

# Канонические качества -> интервалы от корня
QUALITY_INTERVALS = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "5": (0, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "min7": (0, 3, 7, 10),
    "minmaj7": (0, 3, 7, 11),
    "hdim7": (0, 3, 6, 10),
    "dim7": (0, 3, 6, 9),
    "6": (0, 4, 7, 9),
    "min6": (0, 3, 7, 9),
    "7sus4": (0, 5, 7, 10),
}

# Порядок важен: сначала длинные суффиксы
_SUFFIXES = [
    ("m7b5", "hdim7", ()), ("m7-5", "hdim7", ()), ("ø", "hdim7", ()),
    # обозначения из русских разборов: +7 = большая септима, -5 = пониженная квинта
    ("m+7", "minmaj7", ()), ("+7", "maj7", ()), ("m-5", "dim", ()), ("-5", "dim", ()), ("7-5", "hdim7", ()),
    ("m5", "min", ()), ("dim11", "dim", ("11",)),
    ("mmaj7", "minmaj7", ()), ("mM7", "minmaj7", ()),
    ("maj9", "maj7", ("9",)), ("maj7", "maj7", ()), ("M7", "maj7", ()), ("Δ", "maj7", ()),
    ("dim7", "dim7", ()), ("°7", "dim7", ()),
    ("7sus4", "7sus4", ()), ("7sus", "7sus4", ()),
    ("m9", "min7", ("9",)), ("m7", "min7", ()), ("m6", "min6", ()), ("madd9", "min", ("add9",)),
    ("min", "min", ()), ("m", "min", ()),
    ("dim", "dim", ()), ("°", "dim", ()), ("aug", "aug", ()), ("+", "aug", ()),
    ("sus2", "sus2", ()), ("sus4", "sus4", ()), ("sus", "sus4", ()),
    ("add9", "maj", ("add9",)), ("add2", "maj", ("add9",)),
    ("13", "7", ("13",)), ("11", "7", ("11",)), ("9", "7", ("9",)),
    ("7", "7", ()), ("6", "6", ()), ("5", "5", ()), ("maj", "maj", ()), ("", "maj", ()),
]

_LABEL_RE = re.compile(r"^([A-H])([#b]?)(.*?)(?:/([A-H])([#b]?))?$")


@dataclass(frozen=True)
class Chord:
    raw_label: str
    root_pc: int
    bass_pc: int
    quality: str
    extensions: tuple = field(default_factory=tuple)

    @property
    def pcs(self) -> set[int]:
        return {(self.root_pc + i) % 12 for i in QUALITY_INTERVALS[self.quality]}

    @property
    def canonical(self) -> str:
        q = {"maj": "", "min": "m"}.get(self.quality, self.quality)
        ext = "".join(f"({e})" for e in self.extensions)
        bass = f"/{PC_NAME[self.bass_pc]}" if self.bass_pc != self.root_pc else ""
        return f"{PC_NAME[self.root_pc]}{q}{ext}{bass}"


class ChordParseError(ValueError):
    pass


def _pc(letter: str, acc: str) -> int:
    pc = NOTE_PC[letter]
    if letter == "B" and acc == "":
        return 11
    return (pc + (1 if acc == "#" else -1 if acc == "b" else 0)) % 12


def parse_chord(label: str, h_notation: bool = False) -> Chord:
    """Разбирает метку вида Am7, C#m/G#, H7, Bb5, Fmaj7, Dsus4.

    h_notation=True: немецкая нотация (B = Bb, H = B), встречается в русских разборах.
    """
    s = label.strip().replace("♯", "#").replace("♭", "b").replace("–", "-")
    m = _LABEL_RE.match(s)
    if not m:
        raise ChordParseError(label)
    letter, acc, rest, bass_letter, bass_acc = m.groups()
    if h_notation and letter == "B" and acc == "":
        root = 10
    else:
        root = _pc(letter, acc)
    for suf, quality, ext in _SUFFIXES:
        if rest == suf:
            break
    else:
        raise ChordParseError(label)
    if bass_letter:
        if h_notation and bass_letter == "B" and not bass_acc:
            bass = 10
        else:
            bass = _pc(bass_letter, bass_acc)
    else:
        bass = root
    return Chord(label, root, bass, quality, tuple(ext))


def transpose(ch: Chord, semitones: int) -> Chord:
    return Chord(ch.raw_label, (ch.root_pc + semitones) % 12, (ch.bass_pc + semitones) % 12,
                 ch.quality, ch.extensions)


# --- Тональность -------------------------------------------------------------
# Krumhansl–Kessler profiles
_KK_MAJ = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
_KK_MIN = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def _corr(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** 0.5
    db = sum((y - mb) ** 2 for y in b) ** 0.5
    return num / (da * db) if da and db else 0.0


def estimate_key(chords: list[Chord], weights: list[float] | None = None):
    """Возвращает (tonic_pc, mode, confidence). Корень аккорда весит вдвое; первый и
    последний аккорды получают небольшой бонус (каденционная эвристика)."""
    hist = [0.0] * 12
    weights = weights or [1.0] * len(chords)
    for i, (c, w) in enumerate(zip(chords, weights)):
        bonus = 1.5 if i in (0, len(chords) - 1) else 1.0
        for pc in c.pcs:
            hist[pc] += w * bonus
        hist[c.root_pc] += w * bonus
    scores = []
    for t in range(12):
        rot = hist[t:] + hist[:t]
        scores.append((_corr(rot, _KK_MAJ), t, "major"))
        scores.append((_corr(rot, _KK_MIN), t, "minor"))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]
    return best[1], best[2], round(best[0] - second[0], 4)


# --- Римские ступени ---------------------------------------------------------
_DEGREES = ["I", "bII", "II", "bIII", "III", "IV", "#IV", "V", "bVI", "VI", "bVII", "VII"]
_Q_SUFFIX = {"maj": "", "min": "", "5": "5", "dim": "o", "aug": "+", "sus2": "sus2",
             "sus4": "sus4", "7": "7", "maj7": "maj7", "min7": "7", "minmaj7": "maj7",
             "hdim7": "ø7", "dim7": "o7", "6": "6", "min6": "6", "7sus4": "7sus4"}
_LOWER = {"min", "min7", "min6", "minmaj7", "dim", "hdim7", "dim7"}


def roman(ch: Chord, tonic_pc: int, with_bass: bool = False) -> str:
    """Ступень относительно тоники, мажорная шкала как референс (i–bVI–bIII–bVII)."""
    deg = _DEGREES[(ch.root_pc - tonic_pc) % 12]
    acc = deg[0] if deg[0] in "b#" else ""
    num = deg[len(acc):]
    if ch.quality in _LOWER:
        num = num.lower()
    label = acc + num + _Q_SUFFIX[ch.quality]
    if with_bass and ch.bass_pc != ch.root_pc:
        label += "/" + str((ch.bass_pc - ch.root_pc) % 12)
    return label


def rootless_token(prev: Chord, cur: Chord) -> str:
    """Безтональный режим: интервал между корнями + качество."""
    return f"+{(cur.root_pc - prev.root_pc) % 12}:{cur.quality}"


def collapse_repeats(seq: list) -> list:
    out = []
    for x in seq:
        if not out or out[-1] != x:
            out.append(x)
    return out
