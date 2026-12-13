"""Фото групп для графика «с лицами»: Wikidata P18 → миниатюры Викисклада + автор и лицензия.

    RRH_MODE=real python3 -m rrh.faces   → viz/real/faces/<qid>.jpg, viz/real/faces.js
"""
import html
import json
import re
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIZ = ROOT / "viz" / "real"
OUT = VIZ / "faces"
N = 80     # самые популярные группы карты
PX = 160   # ширина миниатюры
CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
UA = {"User-Agent": "rrh-prototype/0.1 (research)"}


def get(url, raw=False):
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), context=CTX, timeout=60) as r:
                b = r.read()
                return b if raw else json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(10 * (k + 1))
                continue
            raise
    raise RuntimeError(url)


# Лицо группы — портрет солиста (в Викискладе у групп чаще концертные фото издалека, на них никого не узнать).
FRONT = {
    "Кино": "Виктор Цой", "ДДТ": "Юрий Шевчук", "Аквариум": "Борис Гребенщиков", "Гражданская оборона": "Егор Летов",
    "Ленинград": "Сергей Шнуров", "Машина времени": "Андрей Макаревич", "Алиса": "Константин Кинчев",
    "Сплин": "Александр Васильев (музыкант)", "Би-2": "Лёва Би-2", "Мумий Тролль": "Илья Лагутенко",
    "Король и Шут": "Михаил Горшенёв", "Любэ": "Николай Расторгуев", "Звери": "Рома Зверь", "Пикник": "Эдмунд Шклярский",
    "Ария": "Валерий Кипелов", "АукцЫон": "Леонид Фёдоров", "Сектор Газа": "Юрий Клинских", "Наутилус Помпилиус": "Вячеслав Бутусов",
    "Чайф": "Владимир Шахрин", "Агата Кристи": "Вадим Самойлов", "Земфира": "Земфира", "Браво": "Валерий Сюткин",
    "Ночные снайперы": "Диана Арбенина", "Пилот": "Илья Чёрт", "Кукрыниксы": "Алексей Горшенёв", "Слот": "Дарья Ставрович",
    "Дискотека Авария": "Алексей Рыжов", "Tracktor Bowling": "Людмила Маханькова", "Animal ДжаZ": "Александр Красовицкий",
    "Монеточка": "Монеточка", "Порнофильмы": "Владимир Котляров", "Звуки Му": "Пётр Мамонов", "Телевизор": "Михаил Борзыкин",
    "Крематорий": "Армен Григорян", "Зоопарк": "Майк Науменко", "Калинов мост": "Дмитрий Ревякин", "Мураками": "Диана Сафиуллина",
    "Високосный год": "Михаил Бутузов",
}


def person_image(name):
    """P18 человека: поиск по Викиданным (ru), первый человек (P31=Q5) с фото."""
    r = get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "wbsearchentities", "search": re.sub(r"\s*\(.*?\)", "", name), "language": "ru", "uselang": "ru", "type": "item", "limit": 10, "format": "json"}))
    MUS = re.compile(r"музыкант|певе|певиц|рок|композитор|гитарист|вокалист|singer|musician|rapper|рэпер|поэт", re.I)
    ids = [x["id"] for x in r.get("search", []) if MUS.search(x.get("description", ""))]
    if not ids:
        return None
    ents = get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "wbgetentities", "ids": "|".join(ids), "props": "claims", "format": "json"}))["entities"]
    for i in ids:
        cl = ents[i].get("claims", {})
        if any(c["mainsnak"].get("datavalue", {}).get("value", {}).get("id") == "Q5" for c in cl.get("P31", [])) and cl.get("P18"):
            return cl["P18"][0]["mainsnak"]["datavalue"]["value"]
    return None


def strip(x):
    return html.unescape(re.sub(r"<[^>]+>", "", x or "")).strip()


def main():
    t = (VIZ / "data.js").read_text()
    D = json.loads(t[t.index("=") + 1:].rstrip().rstrip(";"))
    on = [a for a in D["artists"] if a["eligibility"] == "ok" and a.get("eff_vocab_chords_mean") is not None
          and "non_ru" not in a["flags"] and "origin_unverified" not in a["flags"] and a.get("qid")]
    top = sorted(on, key=lambda a: -a["pop"])[:N]
    vals = " ".join("wd:" + a["qid"] for a in top)
    q = f"SELECT ?i ?img WHERE {{ VALUES ?i {{ {vals} }} ?i wdt:P18 ?img }}"
    res = get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q))
    img = {}
    for b in res["results"]["bindings"]:
        img.setdefault(b["i"]["value"].rsplit("/", 1)[-1], urllib.parse.unquote(b["img"]["value"].rsplit("/", 1)[-1]))
    OUT.mkdir(exist_ok=True)
    faces, srcs = {}, {}
    for a in top:
        who = FRONT.get(a["name"])
        fn = (person_image(who) if who else None) or img.get(a["qid"])
        time.sleep(0.3)
        if not fn:
            continue
        info = get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "format": "json", "prop": "imageinfo", "iiprop": "url|extmetadata",
            "iiurlwidth": PX, "titles": "File:" + fn}))
        page = next(iter(info["query"]["pages"].values()))
        ii = page.get("imageinfo", [{}])[0]
        md = ii.get("extmetadata", {})
        lic = strip(md.get("LicenseShortName", {}).get("value"))
        if not ii.get("thumburl") or not lic:
            continue
        dst = OUT / f'{a["qid"]}.jpg'
        if not dst.exists() or (OUT / ".src").exists() and json.loads((OUT / ".src").read_text()).get(a["qid"]) != fn:
            dst.write_bytes(get(ii["thumburl"], raw=True))
            time.sleep(0.5)
        srcs[a["qid"]] = fn
        faces[a["id"]] = {"f": f'faces/{a["qid"]}.jpg', "who": who if who and fn != img.get(a["qid"]) else "", "by": strip(md.get("Artist", {}).get("value"))[:80],
                          "lic": lic, "src": ii.get("descriptionurl", "")}
    (OUT / ".src").write_text(json.dumps(srcs, ensure_ascii=False))
    (VIZ / "faces.js").write_text("window.RRH_FACES = " + json.dumps(faces, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"faces: {len(faces)} из {len(top)}")


if __name__ == "__main__":
    main()
