# Гармоническая изобретательность русского рока — прототип

Прототип по ТЗ v0.1 (12.12.2026). **Работает на демо-данных**: реестр групп реальный (7682 исполнителя: Wikidata `data/registry_wikidata.json` + Last.fm `data/lastfm_classified.csv` + пилотный список ТЗ; ключ Last.fm в `.env`), а вся гармония, каталоги и названия песен синтетические; стили групп заданы случайно. Цифры в визуализациях — не выводы о реальных исполнителях.

## Запуск
```bash
python3 -m rrh.cli all          # demo → normalize → score → export (~25 с)
python3 -m tests.test_chords    # тесты парсера и метрик
# viz/ открывать через локальный сервер: python3 -m http.server 8765 --directory viz
# главная — viz/v1-map.html (карта изобретательности: поиск, зум), вторая — v2-timeline.html
python3 -m rrh.cli discover     # опционально: MBID/город/годы из MusicBrainz (сеть, 1 req/s)
```

## Что реализовано
- `rrh/chords.py` — парсинг меток (Am7, C#m/G#, C5, Hm при H-нотации), каподастр, канонический формат, оценка тональности (Krumhansl–Kessler по аккордам) с confidence, римские ступени (i–bVI–bIII–bVII), безтональный режим, схлопывание повторов.
- `rrh/metrics.py` — словарь и n-граммы, энтропия / 2^H / Симпсон, редукция к 20 песням (200 выборок), Witten–Bell n-gram (контекст до 3) с leave-artist-out, историческая новизна (окно 10 лет → до 20 с флагом, без группы и будущего, процентиль среди современников ±2 года), самоповтор, bootstrap-интервалы, Spearman для устойчивости рангов.
- `rrh/cli.py` — команды `demo / discover / normalize / score / export / all`; заглушки `reconcile / catalog / acquire / parse / validate / fit`.
- `data/` — artists.csv, songs, sources, chords_raw, chords, scores_songs, scores_artists.csv, coverage.csv, errors.csv, validation.json, stability.json (Parquet при наличии pyarrow, иначе CSV).
- `viz/` — `v1-map.html` (дашборд), `v2-timeline.html` (visual essay), `v3-fingerprint.html` (сравнение двух групп), данные в `viz/data.js`.

## Что дальше (по этапам ТЗ)
1. Discovery: Last.fm tag.getTopArtists, MusicBrainz, Wikidata SPARQL → кандидаты + дедупликация.
2. Каталог из MusicBrainz release groups (студийные альбомы, синглы; фильтр каверов/лайвов/ремастеров).
3. Аудит источников: условия использования AmDm, запрос DadaGP, Chordino по легально доступному аудио — только ссылки и метаданные без разрешения.
4. Заменить `demo` реальными парсерами, разметить 60 песен вручную и сверить точность.
