// Общие помощники для трёх вариантов визуализации. Без зависимостей.
const D = window.RRH;
const NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs = {}, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}
function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v != null) e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}
const lin = (d0, d1, r0, r1) => v => r0 + (v - d0) / (d1 - d0) * (r1 - r0);
const fmt = (v, d = 1) => v == null ? "—" : Number(v).toFixed(d);
const ticks = (a, b, n = 5) => {
  const step = Math.pow(10, Math.floor(Math.log10((b - a) / n)));
  const m = [1, 2, 5, 10].find(m => (b - a) / (step * m) <= n) * step;
  const out = [];
  for (let v = Math.ceil(a / m) * m; v <= b + 1e-9; v += m) out.push(+v.toFixed(6));
  return out;
};

// Три группы жанров -> три категориальных слота (лимит для scatter, all-pairs)
const GENRE_GROUP = {
  "рок": 0, "арт-рок": 0, "поп-рок": 0, "фолк-рок": 0,
  "панк": 1, "метал": 1, "постпанк": 1,
  "альтернатива": 2, "инди": 2, "рэп-рок": 2,
};
const GROUP_NAMES = ["рок и арт-рок", "панк, метал, постпанк", "альтернатива и инди"];

function tooltip() {
  const t = h("div", { class: "tip" });
  document.body.append(t);
  return {
    show(ev, html) {
      t.innerHTML = html; t.style.opacity = 1;
      const x = Math.min(ev.clientX + 14, innerWidth - t.offsetWidth - 8);
      const y = Math.min(ev.clientY + 14, innerHeight - t.offsetHeight - 8);
      t.style.left = x + "px"; t.style.top = y + "px";
    },
    hide() { t.style.opacity = 0; },
  };
}

function demoBanner() {
  return h("div", { class: "demo-banner" },
    h("b", {}, "ДЕМО-ДАННЫЕ. "), D.notice,
    " Реестр групп реальный (Wikidata + пилот ТЗ); гармония, названия песен и каталоги сгенерированы.");
}

function nav(active) {
  const links = [["v1-map.html", "Изобретательность"], ["v2-timeline.html", "Хронология новизны"]];
  return h("nav", { class: "nav" }, ...links.map(([href, t]) =>
    h("a", { href, class: href === active ? "on" : "" }, t)));
}

const artistById = Object.fromEntries(D.artists.map(a => [a.id, a]));

// --- минималистичный сайт ------------------------------------------------------
function header(active) {
  const links = [["v1-map.html", "Карта"], ["quiz.html", "Угадай группу"], ["v1-map.html#how", "Как считаем"]];
  return h("header", { class: "top" },
    h("a", { class: "brand", href: "v1-map.html" }, "Гармония русского рока"),
    h("nav", { class: "menu" }, ...links.map(([href, t]) => h("a", { href, class: href === active ? "on" : "" }, t))));
}
const demoPill = () => D.mode === "real"
  ? h("div", { class: "demo" }, "Настоящие аккорды: 22 тысячи разборов AmDm и других сайтов")
  : h("div", { class: "demo" }, "Демо: список групп настоящий, аккорды пока сгенерированы · ", h("a", { href: "real/" + location.pathname.split("/").pop() }, "пилот на настоящих аккордах →"));
const MIN_SONGS = D.min_songs || 20;

function howSection() {
  const item = (t, d) => [h("dt", {}, t), h("dd", {}, d)];
  return h("div", {}, h("section", { class: "how", id: "how" },
    h("h2", {}, "Как считаем"),
    h("dl", {},
      ...item("Разнообразие аккордов", "Сколько разных аккордов группа реально использует, а не сколько знает. Если почти всё сыграно на четырёх аккордах, а остальные мелькают пару раз — разнообразие около четырёх. Всех сравниваем на одинаковом числе песен, чтобы у плодовитых не было форы."),
      ...item("Неожиданность", "Игра «угадай следующий аккорд». Компьютер выучил песни всех остальных групп и пытается угадать, что сыграет эта. Чем чаще он ошибается, тем неожиданнее группа."),
      ...item("Самая простая и самая сложная песня", "Песни группы сравниваются между собой по тем же двум признакам: сколько разных аккордов звучит и насколько трудно угадать следующий. Аккорды показаны в удобной тональности (от ля минора или до мажора), чтобы ходы легко сравнивать."))),
  h("p", { class: "foot" }, `Список групп — Wikidata, Last.fm и MusicBrainz (страна и город основания). На карте только группы из России, у которых набирается не меньше ${MIN_SONGS} песен с аккордами. `, (D.mode === "real"
    ? h("span", {}, "Аккорды — из разборов ", h("a", { href: "https://amdm.ru/" }, "AmDm.ru"), " (выгрузка с разрешения сайта), ",
        h("a", { href: "https://akkords.pro/" }, "akkords.pro"), " и ",
        h("a", { href: "https://www.guitarprofy.ru/" }, "guitarprofy.ru"),
        " (только последовательности аккордов, без текстов) и из открытого датасета Chordonomicon (Kantarelis et al., 2024, CC BY-NC 4.0). Кино и Наутилус Помпилиус на AmDm сняты по требованию правообладателей — их песни взяты с akkords.pro.")
    : "Аккорды, названия песен и все оценки на этой странице пока демонстрационные — механика настоящая, данные нет.")));
}

// «bVI – I – IV – V» -> «F – C – G – A» в удобной тональности (минор -> от A, мажор -> от C)
const _NOTES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
const _DEG = { I: 0, II: 2, III: 4, IV: 5, V: 7, VI: 9, VII: 11 };
function romanToChords(loop) {
  const toks = loop.split(/\s*–\s*/);
  const parsed = toks.map(t => {
    const m = t.match(/^(b|#)?(VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)(.*)$/);
    if (!m) return null;
    const up = m[2] === m[2].toUpperCase();
    return { off: _DEG[m[2].toUpperCase()] + (m[1] === "b" ? -1 : m[1] === "#" ? 1 : 0), minor: !up, suf: m[3], tonic: m[2] === "i" || m[2] === "I" };
  });
  if (parsed.some(p => !p)) return loop;
  const minorKey = parsed.some(p => p.tonic && p.minor);
  const base = minorKey ? 9 : 0;
  return parsed.map(p => {
    const n = _NOTES[((base + p.off) % 12 + 12) % 12];
    const suf = p.suf;
    if (/^(o|dim)/.test(suf)) return n + "dim" + suf.replace(/^(o|dim)/, "");
    if (/^(ø|hdim)/.test(suf)) return n + "m7b5";
    if (/^(\+|aug)/.test(suf)) return n + "aug" + suf.replace(/^(\+|aug)/, "");
    return n + (p.minor ? "m" : "") + (p.minor && suf.startsWith("m") ? suf.slice(1) : suf);
  }).join(" – ");
}
