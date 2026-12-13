"""CSV со списком групп, для которых собраны настоящие аккорды: python -m rrh.export_groups -> exports/groups_collected.csv"""
import pandas as pd

from rrh.real import build_real, ROOT

SRC = ("amdm", "akkords", "guitarprofy", "chordonomicon")


def main():
    reg, songs, sources, _ = build_real(log=lambda *a: None)
    s = pd.DataFrame(sources)
    s["artist_id"] = s.song_id.str.rsplit("-R", n=1).str[0]
    c = s.groupby(["artist_id", "type"]).size().unstack(fill_value=0)
    for col in SRC:
        if col not in c:
            c[col] = 0
    c["всего"] = c[list(SRC)].sum(axis=1)
    a = reg.set_index("artist_id")
    out = c.join(a[["canonical_name", "origin_city", "begin_year", "end_year", "flags"]], how="left")
    sp = ROOT / "data_real" / "scores_artists.csv"
    if sp.exists():
        sc = pd.read_csv(sp).set_index("artist_id")[["eff_vocab_chords_mean", "surprise_mean"]]
        out = out.join(sc, how="left")
    f = out["flags"].fillna("")
    out["на_карте"] = (out["всего"] >= 10) & ~f.str.contains("non_ru|origin_unverified")
    out = out.reset_index().rename(columns={
        "canonical_name": "группа", "origin_city": "город", "begin_year": "с", "end_year": "по", "flags": "пометки",
        "amdm": "песен_amdm", "akkords": "песен_akkords", "guitarprofy": "песен_guitarprofy", "chordonomicon": "песен_chordonomicon",
        "eff_vocab_chords_mean": "разнообразие_аккордов", "surprise_mean": "неожиданность_бит"})
    cols = ["группа", "город", "с", "по", "песен_amdm", "песен_akkords", "песен_guitarprofy", "песен_chordonomicon", "всего",
            "на_карте", "разнообразие_аккордов", "неожиданность_бит", "пометки", "artist_id"]
    out = out[[c for c in cols if c in out]].sort_values(["всего", "группа"], ascending=[False, True])
    dst = ROOT / "exports" / "groups_collected.csv"
    dst.parent.mkdir(exist_ok=True)
    out.round(2).to_csv(dst, index=False, encoding="utf-8-sig")
    print(f"{dst.relative_to(ROOT)}: {len(out)} групп, ≥10 песен: {(out['всего'] >= 10).sum()}, на карте: {out['на_карте'].sum()}")
    return out


if __name__ == "__main__":
    o = main()
    print(o.head(20)[["группа", "всего", "на_карте"]].to_string(index=False))
