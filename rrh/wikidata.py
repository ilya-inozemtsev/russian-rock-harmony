"""Discovery через Wikidata (ТЗ §3.1, п.3): группы и артисты с жанром из дерева
rock music (Q11399) и страной Россия / РСФСР / СССР. Плюс sitelinks (прокси
известности), английское имя, страны (для флага «не РФ»)."""
from __future__ import annotations

import json
import ssl
import urllib.parse
import urllib.request
from pathlib import Path

EP = "https://query.wikidata.org/sparql"
UA = "rrh-prototype/0.1 (research)"
CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem") if Path("/etc/ssl/cert.pem").exists() else None

MAIN = """
SELECT ?a ?aLabel ?ruLabel (MIN(YEAR(?inc)) AS ?y) (SAMPLE(?isHuman) AS ?human)
       (GROUP_CONCAT(DISTINCT ?gLabel; separator="|") AS ?genres) (SAMPLE(?mb) AS ?mbid) WHERE {
  ?a wdt:P136 ?g . ?g wdt:P279* wd:Q11399 .
  { ?a wdt:P495 ?c } UNION { ?a wdt:P27 ?c } UNION { ?a wdt:P740 ?loc . ?loc wdt:P17 ?c }
  VALUES ?c { wd:Q159 wd:Q15180 wd:Q2184 }
  { ?a wdt:P31/wdt:P279* wd:Q2088357 } UNION { ?a wdt:P31 wd:Q5 . BIND(1 AS ?isHuman) }
  OPTIONAL { ?a wdt:P571 ?inc }
  OPTIONAL { ?a wdt:P434 ?mb }
  OPTIONAL { ?a rdfs:label ?ruLabel FILTER(LANG(?ruLabel)="ru") }
  ?g rdfs:label ?gLabel FILTER(LANG(?gLabel)="en")
  SERVICE wikibase:label { bd:serviceParam wikibase:language "ru,en". }
} GROUP BY ?a ?aLabel ?ruLabel
"""


def _q(query):
    url = EP + "?" + urllib.parse.urlencode({"query": query, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180, context=CTX) as r:
        return json.load(r)["results"]["bindings"]


def discover(out: Path, log):
    rows = [{k: v["value"] for k, v in b.items()} for b in _q(MAIN)]
    for x in rows:
        x["qid"] = x["a"].rsplit("/", 1)[1]
    ids = [x["qid"] for x in rows]
    extra = {}
    for i in range(0, len(ids), 200):
        vals = " ".join("wd:" + q for q in ids[i:i + 200])
        for b in _q(f"""SELECT ?a ?sl ?en (GROUP_CONCAT(DISTINCT ?cc; separator='|') AS ?cs) WHERE {{
              VALUES ?a {{ {vals} }} ?a wikibase:sitelinks ?sl .
              OPTIONAL {{ ?a rdfs:label ?en FILTER(LANG(?en)='en') }}
              OPTIONAL {{ {{ ?a wdt:P495 ?c }} UNION {{ ?a wdt:P27 ?c }} UNION {{ ?a wdt:P740/wdt:P17 ?c }}
                          BIND(STRAFTER(STR(?c),'entity/') AS ?cc) }} }} GROUP BY ?a ?sl ?en"""):
            extra[b["a"]["value"].rsplit("/", 1)[1]] = {
                "sl": int(b["sl"]["value"]), "en": b.get("en", {}).get("value", ""),
                "countries": b.get("cs", {}).get("value", "")}
    for x in rows:
        x.update(extra.get(x["qid"], {}))
    out.write_text(json.dumps(rows, ensure_ascii=False))
    log(f"wikidata: {len(rows)} кандидатов, групп {sum('human' not in x for x in rows)}")
