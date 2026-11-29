"use strict";

const data = JSON.parse(document.getElementById("payload").textContent);
const $ = id => document.getElementById(id);
const format = new Intl.NumberFormat("ru", {maximumFractionDigits: 3});
const modeNames = {"А": "Автобус", "Тб": "Троллейбус", "Тм": "Трамвай", "?": "Другой вид"};
const modes = Object.entries(modeNames);
const modeOf = direction => direction.match(/^(Тб|Тм|А)/)?.[0] ?? "?";
const timeFields = new Set(["t0", "t1", "f0", "f1", "arr", "dep", "prev_dep"]);
const fields = {
  trip_id: "ID рейса", service_id: "ID сервиса", route_id: "ID маршрута",
  stop_id: "ID остановки", prev_stop_id: "ID предыдущей остановки", stop_name: "Имя в фиде",
  start_date: "Начало действия", end_date: "Конец действия", date: "Дата исключения",
  exception_type: "Тип исключения (1/2)", route_type: "Код route_type", transport_type: "Вид в фиде",
  route_short_name: "Номер", normalized: "После strip и upper", seq: "Порядок остановки",
  arr: "Прибытие", dep: "Отправление", prev_dep: "Предыдущее отправление", run_sec: "Время в пути, с",
  dwell_sec: "Стоянка, с", distance_km: "Расстояние, км", speed_kmh: "Скорость, км/ч",
  t0: "Первое отправление", t1: "Конечное прибытие", f0: "Начало окна", f1: "Конец окна",
  plan: "Интервал, с", count: "Стартов при размножении", s0: "ID начальной", s1: "ID конечной",
  n: "Число событий", chk: "Сумма отправлений, с", directions: "Направлений", end_0: "Конец 0",
  start_1: "Начало 1", stop_lat: "Широта", stop_lon: "Долгота", agency_name: "Имя перевозчика",
  file: "Файл",
};

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function numeric(value) {
  return Number.isFinite(value) ? format.format(value) : "—";
}

function clock(seconds, withSeconds = false) {
  const values = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60];
  return values.slice(0, withSeconds ? 3 : 2).map(value => String(value).padStart(2, "0")).join(":");
}

function options(select, items) {
  const selected = select.value;
  select.replaceChildren(...items.map(([value, label]) => new Option(label, value)));
  if (items.some(([value]) => String(value) === selected)) select.value = selected;
}

function table(headers, rows) {
  const wrap = node("div", undefined, "table-wrap");
  const out = node("table");
  const row = node("tr");
  for (const name of headers) {
    const head = node("th", name);
    head.scope = "col";
    row.append(head);
  }
  out.append(node("thead"));
  out.tHead.append(row);
  const body = node("tbody");
  for (const values of rows) {
    const item = node("tr");
    item.append(...values.map(value => node("td", value)));
    body.append(item);
  }
  out.append(body);
  wrap.append(out);
  return wrap;
}

function stats(entries) {
  const out = node("div", undefined, "output");
  for (const [label, value] of entries) {
    const cell = node("div", undefined, "stat");
    cell.append(node("b", value), node("span", label));
    out.append(cell);
  }
  return out;
}

function routeLabel(id) {
  const [kind, number, name] = data.routes[id];
  return [`${kind}${number}`, name, `ID ${id}`].filter(Boolean).join(" · ");
}

function routeFilter() {
  const mode = $("audit-mode").value;
  const routes = Object.keys(data.routes).filter(id => !mode || data.routes[id][0] === mode)
    .map(id => [id, routeLabel(id)]);
  routes.sort(([, left], [, right]) => left.localeCompare(right, "ru", {numeric: true}));
  options($("audit-route"), [["", "Все маршруты"], ...routes]);
}

function fieldValue(key, value) {
  if (value === null || value === undefined || value === "") return "—";
  if (timeFields.has(key)) return clock(value, true);
  if (key === "speed_kmh" && value === "∞") return value;
  return typeof value === "number" ? numeric(value) : String(value);
}

function auditBody(issue, groups, filtered) {
  const body = node("div", undefined, "issue-body");
  const dl = node("dl");
  ["Что означает", "Как получили число", "Что сделали"].forEach((label, i) =>
    dl.append(node("dt", label), node("dd", issue.notes[i + 1]))
  );
  body.append(dl, node("p", `По всему архиву: ${numeric(issue.total)} ${issue.unit}.`, "subtle"));
  if (issue.global) body.append(node("p", "Проверка относится ко всему файлу. Фильтр по маршруту к ней неприменим.", "subtle"));
  if (issue.grouped) body.append(node("p", "Сервис или остановка могут относиться к нескольким маршрутам. В выбранном фильтре каждая запись считается один раз.", "subtle"));
  const examples = [];
  for (const [ids, , rows] of groups) {
    const matching = ids.filter(id => !filtered || filtered(id));
    const labels = matching.slice(0, 3).map(id => data.routes[id]?.slice(0, 2).join("") ?? id);
    if (matching.length > 3) labels.push(`ещё ${matching.length - 3}`);
    for (const row of rows) {
      examples.push([labels.join(", ") || "—", ...issue.fields.map(key => fieldValue(key, row[key]))]);
      if (examples.length === 12) break;
    }
    if (examples.length === 12) break;
  }
  if (examples.length) {
    body.append(node("h2", `Примеры записей · ${examples.length}`),
                table(["Маршруты", ...issue.fields.map(key => fields[key] ?? key)], examples));
  } else {
    body.append(node("p", "В текущей выборке примеров нет.", "subtle"));
  }
  return body;
}

function audit() {
  const list = $("audit-list");
  const oldOpen = new Set(Array.from(list.querySelectorAll("details[open]"), el => el.dataset.code));
  const mode = $("audit-mode").value;
  const route = $("audit-route").value;
  const search = $("audit-search").value.trim().toLocaleLowerCase("ru");
  const positive = $("audit-only").checked;
  const filtered = route || mode ? id => route ? id === route : data.routes[id]?.[0] === mode : null;
  const notices = [];
  for (const check of data.audit) {
    const searchText = [check.code, check.title, ...check.notes, ...check.fields].join(" ").toLocaleLowerCase("ru");
    if (!searchText.includes(search)) continue;
    const groups = filtered && !check.global ? check.groups.filter(([ids]) => ids.some(filtered)) : check.groups;
    const sum = groups.reduce((total, group) => total + group[1], 0);
    if (positive && !sum) continue;
    const item = node("details", undefined, "panel issue");
    item.dataset.code = check.code;
    const summary = node("summary");
    const left = node("span", undefined, "issue-heading");
    left.append(node("span", check.code, "code"), node("span", check.title));
    summary.append(left, node("span", `${numeric(sum)}${check.global && filtered ? " по файлу" : ""}`, "count"));
    item.append(summary);
    const showDetails = () => {
      if (item.open && !item.querySelector(".issue-body")) item.append(auditBody(check, groups, filtered));
    };
    item.addEventListener("toggle", showDetails);
    if (oldOpen.has(check.code) || (!list.childElementCount && check.code === "P1")) {
      item.open = true;
      showDetails();
    }
    notices.push(item);
  }
  list.replaceChildren(...notices);
  if (!notices.length) list.append(node("p", "Проверки не найдены. Измените фильтр или поиск.", "panel"));
  $("audit-status").textContent = `Показано проверок: ${notices.length} из ${data.audit.length}`;
}

const metricCopy = [
  ["M1", "Среднее ожидание", "Сколько в среднем ждать следующего отправления, если время прихода неизвестно?",
    "При равномерном приходе, целых интервалах и без потолка EW = Σh² / (2Σh). В коде берём точный интеграл по выбранному окну с потолком 60 мин.",
    "При интервалах 10 и 10 мин ожидание 5 мин. При 1 и 19 мин оно 9,05 мин, хотя суммарный интервал и число рейсов те же."],
  ["M2", "Равномерность интервалов", "Идут ли рейсы ровно или приезжают парами?",
    "η = (Σh)² / (nΣh²). Берём соседние интервалы, пересекающие окно. При менее чем двух таких интервалах или нулевой их сумме расчёт не определён.",
    "Ровные 10 и 10 мин дают 1, интервалы 1 и 19 мин — около 0,55. 0,5 — ориентир для случайного экспоненциального потока, а не универсальный порог. Частоту оцениваем отдельно."],
  ["M3", "90-й процентиль ожидания", "Сколько заложить, чтобы уложиться в девяти случаях из десяти по заданной модели прихода?",
    "Ищем минимальное x, при котором доля времени с ожиданием ≤ x достигает 0,9. В коде используем точные длины участков и потолок в 60 мин.",
    "При равномерном приходе и рейсах каждые 10 мин в девяти случаях из десяти ждать не больше 9 мин. Опоздания в эту вероятность не входят."],
  ["S1", "Ожидание до прямой цели", "Сколько ждать любого рейса, который довезёт до выбранного места без пересадки?",
    "Для каждой прямой цели объединяем отправления всех подходящих рейсов и считаем M1. Затем усредняем по целям с одинаковым весом.",
    "Если к одной цели ходят маршруты 08:00, 08:10… и 08:05, 08:15…, среднее ожидание до этой цели снижается с 5 до 2,5 мин. Редкая цель влияет на S1 наравне с популярной."],
  ["S2", "Равномерность попутных рейсов", "Маршруты до одной цели чередуются или идут пачкой?",
    "Считаем M2 для объединённых отправлений к каждой цели. Усредняем по целям, где M2 определён.",
    "Два маршрута с тактом 10 мин и сдвигом 5 мин дают η = 1. Если приезжают вместе, интервалы 0 и 10 мин дают примерно 0,5."],
  ["T1", "Среднее время до цели", "Сколько проходит от прихода на остановку до прибытия в место назначения?",
    "Для каждого времени прихода берём самое раннее прибытие. В поездку входят начальное ожидание, езда, ходьба, запас и ожидание на пересадке. Ограничиваем затраты 180 мин и усредняем.",
    "Можно выехать позже и приехать раньше. Поэтому сравниваем время прибытия доступных поездок, а не время выезда само по себе."],
  ["T2", "Согласованность главной связки", "Сколько остаётся ждать после ходьбы и заложенного запаса?",
    "σ = 1 − w̄/EW₂. w̄ — среднее дополнительное ожидание на выбранном стыке. EW₂ — среднее ожидание второго маршрута в сдвинутом окне как ориентир без согласования.",
    "При EW₂ = 5 мин и дополнительном ожидании 2 мин получаем σ = 0,6. При ожидании 0 получаем 1, при 5 мин — 0, при 8 мин — −0,6."],
];

function renderMetrics() {
  for (const [code, title, question, definition, example] of metricCopy) {
    const card = node("article", undefined, "panel");
    const head = node("h2");
    head.append(node("span", code, "code"), node("span", title));
    const extra = node("details");
    extra.append(node("summary", "Расчёт и пример"), node("p", definition, "formula"), node("p", example));
    card.append(head, node("p", question), extra);
    $("metric-explanations").append(card);
  }
}

function pointOptions() {
  const points = data.results.t6_points_all.filter(row => row.district === $("point-district").value);
  points.sort((a, b) => a.name.localeCompare(b.name, "ru", {numeric: true}));
  options($("point-select"), points.map(row => [row.c, `${row.name} · точка ${row.c}`]));
  pointValues();
}

function pointValues() {
  const row = data.results.t6_points_all.find(item => String(item.c) === $("point-select").value);
  $("point-values").replaceChildren(stats([
    ["S1 · ожидание, мин", numeric(row["S1, мин"])],
    ["S2 · равномерность", numeric(row.S2)],
    ["Прямых целей", numeric(row["целей"])],
    ["Лучший отдельный маршрут, мин", numeric(row["без объед., мин"])],
    ["Отправлений в час", numeric(row["отпр./ч"])],
  ]));
}

function pairValues() {
  const pair = $("pair-select").value;
  const slack = Number($("pair-slack").value);
  const row = data.results.t5_slack_long.find(item => item["пара"] === pair && item["запас, мин"] === slack);
  const direct = data.results.t5_pairs.find(item => item["пара"] === pair);
  const link = data.results.t5_links.find(item => item["пара"] === pair);
  $("pair-values").replaceChildren(stats([
    ["T1 · с пересадкой, мин", numeric(row["EJ с пересадкой, мин"])],
    ["Прямая поездка, мин", numeric(direct["EJ прямо"])],
    ["Лучшее из двух, мин", numeric(row["EJ лучшего из двух, мин"])],
    ["T2 · индекс главной связки", numeric(row["σ главной связки"])],
  ]), node("p", direct["EJ прямо"] === null ? "В расписании нет прямого варианта для сравнения." :
      `Пересадка быстрее прямой поездки в ${numeric(row["пересадка быстрее, % времени"])}% моментов выхода.`),
      node("p", `Связка для T2 выбрана при запасе 5 мин: ${link["главная связка"]}.`, "subtle"));
}

function graphOptions() {
  const routes = $("graph-type").value === "routes";
  $("graph-mode-label").hidden = !routes;
  $("graph-radius-label").hidden = !routes;
  const mode = $("graph-mode").value;
  const choices = routes
    ? data.graph.directions.filter(name => !mode || modeOf(name) === mode).map(name => [name, name])
    : Object.entries(data.graph.points).filter(([, point]) => point[1])
        .sort(([, a], [, b]) => a[0].localeCompare(b[0], "ru"))
        .map(([id, point]) => [id, `${point[0]} · ${point[1]} · ${id}`]);
  options($("graph-vertex"), choices);
  graphNeighbors();
}

function graphNeighbors() {
  const value = $("graph-vertex").value;
  const box = $("graph-neighbors");
  if ($("graph-type").value === "stops") {
    const legs = data.graph.legs.filter(([source]) => String(source) === value);
    box.replaceChildren(node("p", `Из точки: ${legs.length} соседних остановочных точек.`));
    if (legs.length) box.append(table(["Следующая точка", "Медиана, мин", "Переездов в расписании", "Направлений"],
      legs.map(([, dest, seconds, trips, lines]) => [
        data.graph.points[dest][0], seconds === null ? "—" : numeric(seconds / 60), numeric(trips), numeric(lines),
      ])));
    return;
  }
  if (!value) {
    box.replaceChildren(node("p", "Для выбранного вида транспорта в графе нет направлений.", "subtle"));
    return;
  }
  const mode = $("graph-mode").value;
  const network = data.graph.networks[$("graph-radius").value];
  const index = data.graph.directions.indexOf(value);
  const neighbors = network[index].map(i => data.graph.directions[i]);
  const shown = neighbors.filter(name => !mode || modeOf(name) === mode);
  const links = node("div", undefined, "link-list");
  for (const direction of shown) {
    const button = node("button", direction);
    button.addEventListener("click", () => {
      $("graph-vertex").value = direction;
      graphNeighbors();
      $("graph-vertex").focus();
    });
    links.append(button);
  }
  const radius = Number($("graph-radius").value);
  const overall = data.results.t2_walk.find(row => row["пешком, м"] === radius);
  box.replaceChildren(stats([
    ["Дуг в графе трёх районов", numeric(overall["дуг (районы)"])],
    ["Недостижимых пар направлений", `${numeric(overall["несвязных пар, %"])}%`],
  ]), node("p",
    `${value}: ${neighbors.length} исходящих дуг внутри графа трёх районов.${mode ? ` По выбранному виду — ${shown.length}.` : ""}`), links);
  if (!shown.length) box.append(node("p", "При этих условиях исходящих связей нет.", "subtle"));
}

function directionOptions() {
  const mode = $("demand-mode").value;
  const directions = Object.keys(data.schedule).filter(name => !mode || modeOf(name) === mode);
  options($("demand-route"), directions.map(name => [name, name]));
  demand();
}

function gaussianCdf(z) {
  // Приближение стандартной нормальной функции распределения.
  const t = 1 / (1 + 0.2316419 * Math.abs(z));
  const poly = t * (0.319381530 + t * (-0.356563782 + t *
    (1.781477937 + t * (-1.821255978 + t * 1.330274429))));
  const tail = Math.exp(-0.5 * z ** 2) * poly / Math.sqrt(2 * Math.PI);
  return z >= 0 ? 1 - tail : tail;
}

function weights(times, a, b) {
  const share = Number($("planned-share").value) / 100;
  const lead = Number($("planned-lead").value) * 60;
  const sigma = Number($("planned-sigma").value) * 60;
  $("planned-share-value").textContent = numeric(share * 100) + "%";
  $("planned-lead-value").textContent = numeric(lead / 60) + " мин";
  $("planned-sigma-value").textContent = numeric(sigma / 60) + " мин";

  const centres = times.map(departure => departure - lead)
    .filter(centre => centre >= a - 9 * sigma && centre <= b + 9 * sigma);
  const integral = centres.reduce((sum, centre) => {
    const lo = (a - centre) / sigma;
    const hi = (b - centre) / sigma;
    const mass = lo >= 0 ? gaussianCdf(-lo) - gaussianCdf(-hi) : gaussianCdf(hi) - gaussianCdf(lo);
    return sum + mass;
  }, 0);
  const norm = integral * sigma * Math.sqrt(2 * Math.PI);
  const uniform = 1 / (b - a);
  if (integral < 1e-12) return {planned: null, mixed: () => uniform};
  const planned = t => centres.reduce((sum, centre) => {
    const z = (t - centre) / sigma;
    return Math.abs(z) <= 9 ? sum + Math.exp(-0.5 * z ** 2) : sum;
  }, 0) / norm;
  return {planned, mixed: t => (1 - share) * uniform + share * planned(t)};
}

function waitingStats(times, a, b, weight) {
  const cap = 3600;
  const segments = [];
  let index = times.findIndex(t => t > a);
  if (index === -1) index = times.length;
  let start = a;
  let mass = 0;
  let integral = 0;
  while (start < b) {
    const departure = times[index] ?? Infinity;
    const end = Math.min(b, departure);
    const flatEnd = Math.min(end, Math.max(start, departure - cap));
    for (const [first, last, capped] of [[start, flatEnd, true], [flatEnd, end, false]]) {
      for (let t = first; t < last;) {
        const next = Math.min(t + 5, last);
        const w = weight((t + next) / 2);
        const length = next - t;
        const lo = capped ? cap : departure - next;
        const hi = capped ? cap : departure - t;
        mass += w * length;
        integral += w * length * (lo + hi) / 2;
        segments.push([lo, hi, w, length]);
        t = next;
      }
    }
    start = end;
    while (index < times.length && times[index] <= start) index++;
  }
  let low = 0;
  let high = cap;
  for (let i = 0; i < 32; i++) {
    const limit = (low + high) / 2;
    const covered = segments.reduce((sum, [lo, hi, w, length]) =>
      sum + w * (lo === hi ? (limit >= lo ? length : 0) : Math.max(0, Math.min(limit - lo, length))), 0);
    if (covered < 0.9 * mass) low = limit;
    else high = limit;
  }
  return {
    mean: integral / mass / 60,
    q90: high / 60,
    density: seconds => weight(seconds) * 3600 / mass,
  };
}

function efficiency(times, a, b) {
  let count = 0, sum = 0, squares = 0;
  for (let i = 1; i < times.length; i++) {
    if (times[i - 1] >= b || times[i] < a) continue;
    const gap = times[i] - times[i - 1];
    count++;
    sum += gap;
    squares += gap * gap;
  }
  return count >= 2 && sum > 0 ? sum ** 2 / (count * squares) : null;
}

function drawDemand(a, b, departures, density) {
  const canvas = $("demand-chart");
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (!width || !height) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const left = 12, right = width - 15, base = height - 34, top = 16;
  const x = sec => left + (sec - a) / (b - a) * (right - left);
  const count = Math.max(120, Math.ceil((b - a) / 20));
  const samples = Array.from({length: count + 1}, (_, i) => a + i * (b - a) / count);
  const values = samples.map(density);
  const flat = 3600 / (b - a);
  const ymax = Math.max(flat, ...values) * 1.15;
  const y = value => base - value / ymax * (base - top - 14);
  ctx.lineWidth = 1;
  ctx.strokeStyle = "#d2e1e9";
  for (const value of [0, ymax / 3, 2 * ymax / 3, ymax]) {
    ctx.beginPath();
    ctx.moveTo(left, y(value));
    ctx.lineTo(right, y(value));
    ctx.stroke();
  }
  ctx.strokeStyle = "#697586";
  ctx.setLineDash([6, 4]);
  ctx.beginPath();
  ctx.moveTo(left, y(flat));
  ctx.lineTo(right, y(flat));
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.beginPath();
  ctx.moveTo(left, base);
  for (const [i, t] of samples.entries()) ctx.lineTo(x(t), y(values[i]));
  ctx.lineTo(right, base);
  ctx.fillStyle = "#b5e4d5";
  ctx.globalAlpha = 0.55;
  ctx.fill();
  ctx.globalAlpha = 1;
  ctx.beginPath();
  for (const [i, t] of samples.entries()) {
    if (i === 0) ctx.moveTo(x(t), y(values[i]));
    else ctx.lineTo(x(t), y(values[i]));
  }
  ctx.strokeStyle = "#087963";
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.strokeStyle = "#236eae";
  ctx.lineWidth = 1;
  for (const t of departures) {
    ctx.beginPath(); ctx.moveTo(x(t), base + 2); ctx.lineTo(x(t), base + 10); ctx.stroke();
  }
  ctx.fillStyle = "#3c5565";
  ctx.font = "12px system-ui";
  ctx.textAlign = "left";
  ctx.fillText(clock(a), left, height - 5);
  ctx.textAlign = "right";
  ctx.fillText(clock(b), right, height - 5);
  ctx.textAlign = "center";
  ctx.fillText(clock((b + a) / 2), (right + left) / 2, height - 5);
  ctx.textAlign = "left";
  ctx.fillText("Плотность прихода, 1/ч", left, top);
}

function demand() {
  const name = $("demand-route").value;
  if (!name) return;
  const {times, stop, district} = data.schedule[name];
  const [a, b] = $("demand-window").value.split(",").map(value => Number(value) * 3600);
  const eta = numeric(efficiency(times, a, b));
  const base = waitingStats(times, a, b, () => 1);
  const profile = weights(times, a, b);
  const mixed = waitingStats(times, a, b, profile.mixed);
  const planned = profile.planned ? waitingStats(times, a, b, profile.planned) : null;
  const departures = times.filter(t => t >= a && t < b);
  $("demand-stop").textContent = `${stop} · ${district} · 16.11.2026 · отправлений: ${departures.length}`;
  $("demand-values").replaceChildren(table(["Показатель", "Равномерный приход", "Смешанный приход"], [
    ["M1 · среднее, мин", numeric(base.mean), numeric(mixed.mean)],
    ["M3 · 90-й процентиль, мин", numeric(base.q90), numeric(mixed.q90)],
    ["M2 · равномерность рейсов", eta, eta],
  ]));
  $("demand-profile-note").textContent = planned
    ? "Среднее ожидание у приходящих под рейс: " + numeric(planned.mean) + " мин."
    : "В выбранном окне нет заметной массы приходов под рейс. Для сравнения использован равномерный приход.";
  drawDemand(a, b, departures, mixed.density);
}

function showView(id) {
  const visible = document.getElementById(id)?.classList.contains("view") ? id : "audit";
  for (const section of document.querySelectorAll(".view")) section.hidden = section.id !== visible;
  for (const btn of $("nav").querySelectorAll("button")) {
    if (btn.dataset.view === visible) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  }
  if (visible === "demand") demand();
}

$("nav").addEventListener("click", event => {
  const button = event.target.closest("button[data-view]");
  if (!button) return;
  location.hash = button.dataset.view;
  showView(button.dataset.view);
  window.scrollTo(0, 0);
});
window.addEventListener("hashchange", () => showView(location.hash.slice(1)));
window.addEventListener("resize", () => { if (!$("demand").hidden) demand(); });

for (const id of ["audit-mode", "graph-mode", "demand-mode"]) options($(id), [["", "Все виды"], ...modes]);
$("audit-mode").addEventListener("change", () => { routeFilter(); audit(); });
$("audit-route").addEventListener("change", audit);
$("audit-search").addEventListener("input", audit);
$("audit-only").addEventListener("change", audit);
$("feed-version").textContent = `Фид ${data.version["файл"]} · ${data.version["собран (дата файлов в архиве)"]}`;
$("feed-version").title = `SHA-256: ${data.version["SHA-256"]}`;
const policies = data.results.t1_policies;
$("policy-table").append(table(["Политика", "Рейсов 02.11", "Рейсов 16.11", "M1 Тб22/0 16.11, мин"], policies.map(r => [
  r["политика"], numeric(r["рейсов 02.11"]), numeric(r["рейсов 16.11"]), numeric(r["EW Тб22/0 16.11, мин"]),
])));
routeFilter();
audit();
const sizes = data.results.t2_sizes;
$("graph-sizes").append(table(["Граф и область", "Вершин", "Дуг"], sizes.map(r => [
  r["граф"], numeric(r["вершин"]), numeric(r["дуг"]),
])));
const transfers = data.results.t2_transfers;
$("transfer-table").append(node("h2", "Среднее число пересадок по достижимым парам"),
  table(Object.keys(transfers[0]), transfers.map(r => Object.values(r).map(v => typeof v === "number" ? numeric(v) : v))));
$("graph-type").addEventListener("change", graphOptions);
$("graph-mode").addEventListener("change", graphOptions);
$("graph-vertex").addEventListener("change", graphNeighbors);
$("graph-radius").addEventListener("change", graphNeighbors);
graphOptions();
renderMetrics();
const districts = [...new Set(data.results.t6_points_all.map(r => r.district))].sort();
options($("point-district"), districts.map(name => [name, name]));
$("point-district").addEventListener("change", pointOptions);
$("point-select").addEventListener("change", pointValues);
pointOptions();
options($("pair-select"), data.results.t5_pairs.map(r => [r["пара"], r["пара"]]));
$("pair-select").addEventListener("change", pairValues);
$("pair-slack").addEventListener("change", pairValues);
pairValues();
$("demand-mode").addEventListener("change", directionOptions);
for (const input of ["demand-route", "demand-window"]) $(input).addEventListener("change", demand);
for (const input of ["planned-share", "planned-lead", "planned-sigma"]) $(input).addEventListener("input", demand);
directionOptions();
showView(location.hash.slice(1));
