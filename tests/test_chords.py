"""Тесты парсера и метрик на синтетических последовательностях (ТЗ §9: fixtures)."""
import math
from rrh import chords as C, metrics as M


def test_parse_basic():
    c = C.parse_chord("Am7")
    assert (c.root_pc, c.quality) == (9, "min7")
    assert C.parse_chord("C5").quality == "5"          # power chord не мажор
    assert C.parse_chord("C/G").bass_pc == 7
    assert C.parse_chord("Bb").root_pc == 10
    assert C.parse_chord("F#m").root_pc == 6


def test_h_notation():
    assert C.parse_chord("H7", h_notation=True).root_pc == 11
    assert C.parse_chord("B", h_notation=True).root_pc == 10
    assert C.parse_chord("B").root_pc == 11


def test_not_mixed():
    labels = {C.parse_chord(x).canonical for x in ["C/G", "Cmaj7", "C5", "Cm", "C"]}
    assert len(labels) == 5


def test_roman_transposition_invariant():
    a = [C.parse_chord(x) for x in "C G Am F".split()]
    b = [C.parse_chord(x) for x in "G D Em C".split()]
    ta, ma, _ = C.estimate_key(a)
    tb, mb, _ = C.estimate_key(b)
    ra = [C.roman(x, ta) for x in a]
    rb = [C.roman(x, tb) for x in b]
    assert ra == rb == ["I", "V", "vi", "IV"]


def test_minor_key():
    seq = [C.parse_chord(x) for x in "Am F C G Am".split()]
    t, m, _ = C.estimate_key(seq)
    assert (t, m) == (9, "minor")
    assert [C.roman(x, t) for x in seq] == ["i", "bVI", "bIII", "bVII", "i"]


def test_entropy():
    from collections import Counter
    assert math.isclose(M.entropy(Counter("abcd")), 2.0)
    assert math.isclose(M.simpson(Counter("aaaa")), 0.0)


def test_surprise_no_leakage():
    songs = [{"song_id": f"x{i}", "artist_id": "X", "seq": ["I", "IV", "V", "I"] * 4} for i in range(5)]
    songs += [{"song_id": f"y{i}", "artist_id": "Y", "seq": ["i", "bVI", "bIII", "bVII"] * 4} for i in range(5)]
    s = M.leave_artist_out_surprise(songs)
    # модель для X не видела X -> неожиданность высокая
    assert s["x0"] > 3


def test_history_excludes_future_and_self():
    songs = [{"song_id": f"b{i}", "artist_id": "B", "year": 1980 + i, "seq": ["I", "V"] * 10} for i in range(5)]
    songs += [{"song_id": f"a{i}", "artist_id": "A", "year": 1990 + i, "seq": ["I", "V"] * 10} for i in range(5)]
    h = M.historical_novelty(songs, min_events=1)
    assert h["b0"]["novelty"] is None           # нет прошлого -> нет балла
    assert h["a0"]["novelty"] is not None       # прошлое B доступно
    assert h["a0"]["novelty"] < 1               # повторяет прошлое -> мало новизны


if __name__ == "__main__":
    import sys
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn(); print("ok  ", name)
            except Exception as e:
                fails += 1; print("FAIL", name, repr(e))
    sys.exit(fails)
