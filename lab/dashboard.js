"use strict";
const $ = (id) => document.getElementById(id);
const all = (selector) => [...document.querySelectorAll(selector)];
const views = {
  overview: [
    "Обзор",
    "Проверка прогноза заказов",
    "M3 19V5m0 14h18M6 14l5-6 4 3 6-7",
  ],
  detail: [
    "Данные по дням",
    "Разбор по дням",
    "M3 4h18v16H3zM3 9h18M3 14h18M10 9v11",
  ],
  models: [
    "Модели",
    "Сравнение моделей",
    "M4 20V9h3v11zm7 0V4h3v16zm7 0v-7h3v7z",
  ],
  promo: ["Промо", "Заказы в дни акции", "M3 4h10l9 9-9 9-10-10zM8 8h1v1H8z"],
  season: [
    "Сезонность",
    "Ритм заказов по дням недели",
    "M3 5h18v16H3zM3 10h18M8 3v4M16 3v4M8 14h2m4 0h2M8 17h2",
  ],
  import: ["Мой Excel", "Прогноз по своим заказам", "M4 16v4h16v-4M12 16V4M6 10l6-6 6 6"],
};
const models = {
  forecast: [
    "LightGBM",
    "Учитывает календарь промо, день недели, недавние заказы и среднее за 14 дней. Для будущих дат использует собственные прогнозы.",
  ],
  ewma: [
    "Сглаживание",
    "Для каждого дня недели рассчитывается свой уровень. Последнее наблюдение получает вес 30%, предыдущая оценка — 70%.",
  ],
  last: [
    "Прошлая неделя",
    "Повторяет последнюю известную неделю дважды. Обе недели построены до начала проверочного периода.",
  ],
  average: [
    "Среднее за 4 недели",
    "Для каждого дня недели берётся среднее четырёх последних таких дней до начала периода.",
  ],
};
const keys = Object.keys(models);
const weekday = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
const fmt = (x) =>
  x == null ? "—" : x.toLocaleString("ru-RU", { maximumFractionDigits: 1 });
const signed = (x) =>
  x == null ? "—" : (x >= 0.05 ? "+" : "") + fmt(Math.abs(x) < 0.05 ? 0 : x);
const pct = (x, sign = false) =>
  x == null ? "—" : (sign ? signed : fmt)(100 * x) + "%";
const date = (iso) => new Date(iso + "T00:00:00Z");
const label = (iso) =>
  date(iso)
    .toLocaleDateString("ru-RU", {
      day: "numeric",
      month: "short",
      timeZone: "UTC",
    })
    .replace(".", "");
const dow = (iso) => (date(iso).getUTCDay() + 6) % 7;
const num = (x) => Number.isFinite(x) && x >= 0 && x <= Number.MAX_SAFE_INTEGER;
const isoDay = (s) =>
  typeof s === "string" &&
  /^\d{4}-\d{2}-\d{2}$/.test(s) &&
  Number.isFinite(date(s).getTime()) &&
  date(s).toISOString().slice(0, 10) === s;
const icon = (d) =>
  `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
const sum = (rows, fn) => rows.reduce((a, d) => a + fn(d), 0);
const diff = (d, k) => Math.round((d[k] - d.actual) * 10) / 10;
const mean = (rows, fn) => (rows.length ? sum(rows, fn) / rows.length : null);

function metrics(rows, k) {
  const fact = sum(rows, (d) => d.actual);
  const pred = sum(rows, (d) => d[k]);
  const abs = sum(rows, (d) => Math.abs(diff(d, k)));
  return {
    fact,
    pred,
    mae: rows.length ? abs / rows.length : null,
    fa: fact ? Math.max(0, 1 - abs / fact) : null,
    wape: fact ? abs / fact : null,
    bias: fact ? (pred - fact) / fact : null,
  };
}
function validPeriods(periods) {
  return (
    Array.isArray(periods) &&
    periods.length === 4 &&
    periods.every((w, index) => {
      const start = date(w.cutoff).getTime();
      return (
        isoDay(w.cutoff) &&
        Number.isInteger(w.history) &&
        w.history >= 56 &&
        w.history === periods[0].history - index * 14 &&
        start === date(periods[0].cutoff).getTime() - index * 14 * 86400000 &&
        w.profile.length === 7 &&
        w.profile.every(
          (v) =>
            Number.isInteger(v.count) &&
            v.count >= 0 &&
            v.count <= Math.ceil(w.history / 7) &&
            (v.count === 0 ? v.mean === null : num(v.mean)),
        ) &&
        w.rows.length === 14 &&
        w.rows.every(
          (d, i) =>
            isoDay(d.day) &&
            Number.isInteger(d.actual) &&
            date(d.day).getTime() === start + (i + 1) * 86400000 &&
            typeof d.promo === "boolean" &&
            [d.actual, d.without, d.shifted, ...keys.map((k) => d[k])].every(num),
        )
      );
    })
  );
}
let periods = [],
  request = 0,
  mode = "all",
  model = "forecast",
  selected = null,
  view = "overview";
const current = () => periods[Number($("period").value)];
const match = (d) => mode === "all" || d.promo === (mode === "promo");
const pooled = () => view === "models" && pool;
const windows = () => pooled() ? periods.slice().reverse() : [current()];
const selectedRows = () => windows().flatMap(w => w.rows.filter(match));
const nav = document.querySelector("nav");
nav.innerHTML = Object.entries(views)
  .map(([id, [name, , path]]) => `<a href="#${id}">${icon(path)}${name}</a>`)
  .join("");
$("model").innerHTML = keys
  .map((k) => `<option value="${k}">${models[k][0]}</option>`)
  .join("");
$("export").insertAdjacentHTML(
  "afterbegin",
  icon("M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"),
);
$("prefs").insertAdjacentHTML(
  "afterbegin",
  icon("M3 21a9 8 0 0 1 18 0M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0"),
);
function setView() {
  const hash = location.hash.slice(1);
  view = Object.hasOwn(views, hash) ? hash : "overview";
  document.body.dataset.view = view;
  $("local-orders").hidden = view !== "import";
  $("source").textContent = view === "import" ? "Локальный расчёт" : "Учебные данные";
  document.querySelector("h1").textContent = views[view][1];
  $("where").textContent = views[view][0];
  for (const a of all("nav a")) {
    const on = a.hash === "#" + view;
    a.classList.toggle("on", on);
    if (on) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  draw();
  window.scrollTo(0, 0);
}
async function load() {
  const id = ++request,
    sku = $("sku").value,
    previous = $("period").value;
  periods = [];
  $("stats").hidden =
    $("export").disabled =
    $("period").disabled =
    document.querySelector("footer").hidden =
      true;
  $("counter").textContent = $("work").textContent = "";
  $("message").hidden = false;
  $("message").textContent = "Загружаем прогноз…";
  all("[data-key]").forEach((b) =>
    b.setAttribute("aria-pressed", b.dataset.key === sku),
  );
  try {
    const response = await fetch("./review/" + sku + ".json");
    if (!response.ok) throw Error(response.status);
    const data = await response.json();
    if (id !== request) return;
    if (!validPeriods(data)) throw Error("Неверная сетка дат или значений");
    periods = data;
  } catch (error) {
    if (id !== request) return;
    console.error(error);
    $("message").innerHTML =
      'Не удалось получить полные данные. <button id="retry">Повторить</button>';
    $("retry").onclick = load;
    return;
  }
  $("period").innerHTML = periods
    .map(
      ({ rows }, i) =>
        `<option value="${i}">${label(rows[0].day)} – ${label(rows.at(-1).day)} ${rows[0].day.slice(0, 4)}</option>`,
    )
    .join("");
  $("period").value = periods[previous] ? previous : "0";
  $("stats").hidden =
    $("export").disabled =
    $("period").disabled =
    document.querySelector("footer").hidden =
      false;
  $("message").hidden = true;
  draw();
}
function table(columns, body) {
  return `<div class="scroll"><table><thead><tr>${columns.map((x) => `<th scope="col">${x}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table></div>`;
}
function dayTable(rows) {
  const max = Math.max(0.1, ...rows.map((d) => Math.abs(diff(d, model))));
  return table(
    ["Дата", "Факт", "Прогноз", "Ошибка", "FA"],
    rows
      .map((d) => {
        const v = diff(d, model),
          on = view === "detail" && d.day === selected;
        return `<tr data-day="${d.day}" class="${d.promo ? "promo" : ""} ${on ? "chosen" : ""}">
      <td><button ${on ? 'aria-current="date"' : ""}>${label(d.day)}</button>${d.promo ? "<small>Промо</small>" : ""}</td>
      <td>${fmt(d.actual)}</td><td>${fmt(d[model])}</td><td>${signed(v)}<span aria-hidden="true" class="errorbar"><i class="${v < 0 ? "neg" : "pos"}" style="width:${(Math.abs(v) / max) * 50}%"></i></span></td>
      <td>${pct(metrics([d], model).fa)}</td></tr>`;
      })
      .join(""),
  );
}
function plot(title, extra) {
  return `<div class="line"><h2>${title}</h2><div class="legend">
    <span><i></i>Факт</span><span><i class="forecast"></i>${models[model][0]}</span>
    ${extra ? `<span><i class="third"></i>${extra}</span>` : ""}
    <span><i class="promo"></i>Промо</span></div></div>
    <div class="plot"><svg id="chart" role="group" aria-label="Заказы по дням, шт. Выберите день для разбора"></svg><div id="tip" hidden></div></div>`;
}
function chart() {
  const svg = $("chart");
  if (!svg) return;
  const rows = selectedRows(),
    w = svg.clientWidth;
  const h = w < 550 ? 198 : view === "detail" ? 208 : 242;
  const step = (w - 36) / rows.length,
    x = (i) => 30 + (i + 0.5) * step;
  const series = [
    ["actual", "Факт", "actual", ""],
    [model, models[model][0], "forecast", "7 5"],
  ];
  if (view === "models")
    series.push([
      $("compare").value,
      models[$("compare").value][0],
      "extra",
      "2 4",
    ]);
  if (view === "promo" && model === "forecast")
    series.push([scenario, alternatives[scenario], "extra", "2 4"]);
  const values = rows.flatMap((d) => series.map(([k]) => d[k]));
  const unit = Math.max(
    1,
    Math.ceil((Math.max(...values) - Math.min(...values)) / 5),
  );
  const low = Math.max(0, Math.floor(Math.min(...values) / unit) * unit - unit);
  const high = Math.ceil(Math.max(...values) / unit) * unit + unit;
  const y = (v) => h - ((v - low) / (high - low)) * (h - 14);
  svg.setAttribute("viewBox", `0 0 ${w} ${h + 26}`);
  let html = "";
  rows.forEach((d, i) => {
    const left = x(i) - step / 2;
    if (d.promo)
      html += `<rect x="${left}" y="12" width="${step + 0.2}" height="${h - 12}" fill="var(--promo)"/>`;
    if (view === "detail" && d.day === selected)
      html += `<path stroke="var(--accent)" d="M${x(i)} 10V${h}" stroke-dasharray="4 3"/>`;
    const showMonth = mode !== "all" || pooled();
    if (i % Math.max(1, Math.ceil((showMonth ? 50 : 22) / step)) === 0)
      html += `<text x="${Math.min(w-18,x(i))}" y="${h + 19}" text-anchor="middle">${showMonth ? d.day.slice(5).split("-").reverse().join(".") : d.day.slice(-2)}</text>`;
  });
  for (let n = low; n <= high; n += unit) {
    html += `<path d="M30 ${y(n)}H${w}" stroke="var(--line)"/><text x="21" y="${y(n) + 4}" text-anchor="end">${n}</text>`;
  }
  for (const [k, , color, dash] of series) {
    html += `<polyline points="${rows.map((d, i) => x(i) + "," + y(d[k])).join(" ")}" fill="none" stroke="var(--${color})" stroke-width="2.4" stroke-linejoin="round" stroke-dasharray="${dash || "none"}"/>`;
    rows.forEach((d, i) => {
      html += `<circle cx="${x(i)}" cy="${y(d[k])}" r="${match(d) ? 3.9 : 1.9}" fill="var(--${color})" stroke="var(--bg)" stroke-width="1.3"/>`;
    });
  }
  rows.forEach((d, i) => {
    const a = series.map(([k, name]) => `${name} ${fmt(d[k])}`).join(", ");
    if (!match(d))
      html += `<rect x="${x(i) - step / 2}" y="9" width="${step}" height="${h}" fill="var(--bg)" opacity=".60"/>`;
    else
      html += `<g class="mark" data-day="${d.day}" role="button" tabindex="0" aria-label="${label(d.day)}, ${a}"><rect fill="transparent" x="${x(i) - step / 2}" y="9" width="${step}" height="${h + 15}"/></g>`;
  });
  svg.innerHTML = html;
  const tip = $("tip");
  tip.hidden = true;
  for (const g of all(".mark")) {
    const i = rows.findIndex((d) => d.day === g.dataset.day),
      d = rows[i];
    g.onmouseenter = g.onfocus = () => {
      tip.innerHTML =
        `<strong>${label(d.day)} · ${weekday[dow(d.day)]}${d.promo ? " · Промо" : ""}</strong>` +
        series
          .map(([k, name]) => `<div>${name}<b>${fmt(d[k])}</b></div>`)
          .join("");
      tip.hidden = false;
      tip.style.top = "10px";
      tip.style.left =
        Math.max(
          0,
          Math.min(
            w - tip.offsetWidth,
            x(i) + (i < rows.length/2 ? 12 : -12 - tip.offsetWidth),
          ),
        ) + "px";
    };
    g.onmouseleave = g.onblur = () => {
      tip.hidden = true;
    };
    g.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        chooseDay(d.day);
      }
    };
  }
}
let compare = "ewma",
  pool = false;
function comparison(rows) {
  const sample = rows;
  const ranking = keys
    .map((k) => [k, metrics(sample, k)])
    .sort((a, b) => a[1].mae - b[1].mae);
  if (compare === model) compare = keys.find((k) => k !== model);
  const items = ranking
    .map(
      ([k, m]) => `<tr data-model="${k}" class="${k === model ? "chosen" : ""}">
    <td><button>${models[k][0]}</button></td><td>${fmt(m.pred)}</td><td>${pct(m.fa)}</td>
    <td>${pct(m.wape)}</td><td>${pct(m.bias, true)}</td><td>${fmt(m.mae)}</td></tr>`,
    )
    .join("");
  return `<div class="line"><h2>По средней ошибке · ${sample.length} дн.</h2>
    <div class="switch"><button data-pool="0" aria-pressed="${!pool}">Выбранный период</button><button data-pool="1" aria-pressed="${pool}">Все 4 периода</button></div></div>
    ${table(["Модель", "Прогноз, шт.", "FA", "WAPE", "Смещение", "MAE, шт."], items)}
    <p class="note">${pool ? "Четыре последовательных прогноза по 14 дней. После каждого периода обновляется история. " : ""}Нажмите на модель, чтобы разобрать её прогноз.</p>
    <div class="line"><h3>Сравнить ${models[model][0]} с другой моделью</h3>
    <select id="compare" aria-label="Вторая модель">${keys
      .filter((k) => k !== model)
      .map(
        (k) =>
          `<option value="${k}" ${compare === k ? "selected" : ""}>${models[k][0]}</option>`,
      )
      .join("")}</select></div>
    ${plot("Заказы, шт.", models[compare][0])}
    <div class="sheet"><p><b>${models[model][0]}.</b> ${models[model][1]}</p><p><b>${models[compare][0]}.</b> ${models[compare][1]}</p></div>`;
}
function detail(rows) {
  const d = rows.find((d) => d.day === selected),
    delta = diff(d, model);
  const bars = ["actual", model]
    .map(
      (k, i) =>
        `<div class="barlabel"><span>${i ? "Прогноз" : "Факт"}</span><i><em style="background:var(--${i ? "forecast" : "actual"});width:${(100 * d[k]) / Math.max(1, d.actual, d[model])}%"></em></i><b>${fmt(d[k])} шт.</b></div>`,
    )
    .join("");
  return `<div class="split"><section><div class="line"><h2>По дням, шт.</h2><button class="textAction" id="worst">К наибольшей ошибке</button></div>${dayTable(rows)}</section>
  <section>${plot("Заказы, шт.")}<div class="sheet">
  <h2>${label(d.day)} · ${weekday[dow(d.day)]}${d.promo ? " · Промо" : ""}</h2>${bars}
  <p>${delta === 0 ? "Прогноз совпал с фактом." : `Прогноз ${delta > 0 ? "выше" : "ниже"} факта на <b>${fmt(Math.abs(delta))} шт.</b>`} Точность за день — ${pct(metrics([d], model).fa)}.</p>
  <div class="line"><button data-step="-1" ${d === rows[0] ? "disabled" : ""}>← Назад</button><button data-step="1" ${d === rows.at(-1) ? "disabled" : ""}>Далее →</button></div></div>
  <p class="note">${models[model][1]}</p></section></div>`;
}
const alternatives = {without: "Без акции", shifted: "Акция на день позже"};
let scenario = "without";
function promo() {
  const data = current().rows;
  const groups = [data.filter((d) => d.promo), data.filter((d) => !d.promo)];
  const lines = groups
    .map((group, i) => {
      const m = metrics(group, model);
      return `<tr class="${mode === (i ? "regular" : "promo") ? "chosen" : ""}"><td>${i ? "Без промо" : "Промо"}</td><td>${group.length}</td><td>${fmt(mean(group, (d) => d.actual))}</td><td>${fmt(mean(group, (d) => d[model]))}</td><td>${pct(m.fa)}</td><td>${pct(m.bias, true)}</td><td>${fmt(m.mae)}</td></tr>`;
    })
    .join("");
  const campaign = groups[0];
  const twins = campaign.map((d) =>
    groups[1].find((r) => dow(r.day) === dow(d.day)),
  );
  const observed =
    twins.length && twins.every(Boolean)
      ? mean(campaign, (d) => d.actual) - mean(twins, (d) => d.actual)
      : null;
  const filtered = selectedRows();
  const effect = sum(filtered, (d) => d[scenario] - d.forecast);
  return `<div class="line"><h2>Сравнение за весь период</h2><span class="meta">В среднем за день</span></div>
    ${table(["Дни", "Кол-во", "Факт, шт.", "Прогноз, шт.", "FA", "Смещение", "MAE, шт."], lines)}
    ${model === "forecast" ? `<div class="line"><h3>Сценарий LightGBM</h3><select id="scenario" aria-label="Сценарий промо">${Object.entries(alternatives).map(([k,v])=>`<option value="${k}" ${scenario===k ? "selected" : ""}>${v}</option>`).join("")}</select></div>` : ""}
    ${plot("Заказы, шт.", model === "forecast" ? alternatives[scenario] : "")}
    <div class="sheet"><h2>Что меняется в дни акции</h2>
    <p>${observed == null ? "Нет сопоставимых дней для сравнения." : `Разница в факте — <b>${signed(observed)} шт. в день</b> по сравнению с теми же днями недели без акции. Это наблюдение по ${campaign.length} парам дней, само по себе оно не доказывает эффект акции.`}</p>
    ${
      model === "forecast"
        ? `<p>${alternatives[scenario]} · ${filtered.length} дн. по фильтру. Прогноз <b>${fmt(sum(filtered, (d) => d[scenario]))} шт.</b> Изменение к плану <b>${signed(effect)} шт.</b> Факт и выделение промодней соответствуют исходному календарю. ${scenario === "shifted" ? "Переносим только будущие дни акции. Последний день при переносе выходит за границу расчёта." : ""}</p>`
        : `<p>У выбранной модели нет признака акции. <button data-model="forecast" class="textAction">Показать сценарий LightGBM без акции</button></p>`
    }</div>`;
}
function season(rows) {
  const { profile, history } = current(),
    base = profile.every((v) => v.mean != null)
      ? mean(profile, (v) => v.mean)
      : null;
  const max = Math.max(1, ...profile.map((v) => v.mean));
  const bars = profile
    .map(
      (v, i) =>
        `<div class="${i >= 5 ? "weekend" : ""}"><b>${fmt(v.mean)}</b><i><em style="height:${(100 * v.mean) / max}%"></em></i>${weekday[i]}</div>`,
    )
    .join("");
  const data = profile
    .map((v, i) => {
      const sample = rows.filter((d) => dow(d.day) === i),
        m = metrics(sample, model);
      return `<tr><td>${weekday[i]}</td><td>${v.count}</td><td>${fmt(v.mean)}</td><td>${v.mean === null || !base ? "—" : (v.mean / base).toFixed(2).replace(".", ",")}</td><td>${sample.length}</td><td>${fmt(mean(sample, (d) => d.actual))}</td><td>${fmt(mean(sample, (d) => d[model]))}</td><td>${pct(m.fa)}</td></tr>`;
    })
    .join("");
  return `<div class="line"><h2>Средние заказы без промо, шт.</h2><span class="meta">История до начала прогноза · ${history / 7} нед.</span></div>
    <div class="daybars">${bars}</div><p class="note">Индекс 1,00 соответствует среднему по семи дням недели. Он описывает историю и не умножается повторно на прогноз.</p>
    <div class="line"><h2>Профиль недели и проверка прогноза</h2></div>
    ${table(["День", "Дней в истории", "Среднее, шт.", "Индекс", "Дней проверки", "Факт / день", "Прогноз / день", "FA"], data)}
    <p class="note">Фильтр применяется к проверочным дням. История всегда исключает акции. Данных для оценки годовой сезонности недостаточно.</p>`;
}
function draw() {
  if (view === "import") return;
  all("[data-filter]").forEach((b) =>
    b.setAttribute("aria-pressed", b.dataset.filter === mode),
  );
  if (!periods.length) return;
  const rows = selectedRows(),
    w = current(),
    m = metrics(rows, model);
  if (!rows.some((d) => d.day === selected)) selected = rows[0]?.day;
  $("counter").textContent = `${rows.length} из ${pooled() ? 56 : w.rows.length} дней`;
  $("period").disabled = pooled();
  $("export").title =
    view === "models" && pool
      ? "Все четыре периода по фильтру"
      : "Выбранный период по фильтру";
  $("method").textContent = pooled() ?
    `${label(windows()[0].rows[0].day)} – ${label(periods[0].rows.at(-1).day)} · 4 прогноза по 14 дней` :
    `Данные по ${label(w.cutoff)} · ${w.history} дней истории · 14 дней прогноза`;
  $("stats").innerHTML = [
    ["Факт, шт.", fmt(m.fact)],
    ["Прогноз, шт.", fmt(m.pred)],
    ["Точность FA", pct(m.fa)],
    ["Смещение", pct(m.bias, true)],
  ]
    .map(([label, v]) => `<article>${label}<b>${v}</b></article>`)
    .join("");
  $("export").disabled = !rows.length;
  if (!rows.length) {
    $("stats").textContent = "Нет дней по фильтру";
    $("work").innerHTML = 'Выберите другой фильтр.' + (view === 'models' ? '<button data-pool="0">Выбранный период</button><button data-pool="1">Все 4 периода</button>' : '');
    return;
  }
  switch (view) {
    case "overview":
      $("work").innerHTML =
        plot("Заказы по дням, шт.") +
        `<div class="line"><h2>По дням</h2><a class="textAction" href="#detail">Разобрать день →</a></div>` +
        dayTable(rows);
      break;
    case "detail":
      $("work").innerHTML = detail(rows);
      break;
    case "models":
      $("work").innerHTML = comparison(rows);
      break;
    case "promo":
      $("work").innerHTML = promo();
      break;
    case "season":
      $("work").innerHTML = season(rows);
      break;
  }
  chart();
}
function chooseDay(day) {
  if (pooled()) $("period").value = String(periods.findIndex(w => w.rows.some(r => r.day === day)));
  selected = day;
  if (view !== "detail") location.hash = "detail";
  else {
    draw();
    if (innerWidth <= 1100)
      document.querySelector(".plot").scrollIntoView({ block: "start" });
  }
}
$("work").onclick = (e) => {
  const item = e.target.closest(
    "[data-day],[data-step],[data-model],[data-pool],#worst",
  );
  if (!item) return;
  const d = item.dataset,
    rows = selectedRows();
  if (d.day) return chooseDay(d.day);
  if (d.step)
    return chooseDay(
      rows[rows.findIndex((r) => r.day === selected) + Number(d.step)].day,
    );
  if (item.id === "worst")
    return chooseDay(
      rows.reduce((a, b) =>
        Math.abs(diff(a, model)) >= Math.abs(diff(b, model)) ? a : b,
      ).day,
    );
  if (d.model) model = $("model").value = d.model;
  if (d.pool) pool = d.pool === "1";
  draw();
};
$("work").onchange = (e) => {
  if (e.target.id === "scenario") {
    scenario = e.target.value;
    draw();
    $("scenario").focus({preventScroll:true});
  }
  if (e.target.id === "compare") {
    compare = e.target.value;
    draw();
    $("compare").focus({ preventScroll: true });
  }
};
$("filters").onclick = (e) => {
  if (e.target.dataset.filter) {
    mode = e.target.dataset.filter;
    draw();
  }
};
$("model").onchange = (e) => {
  model = e.target.value;
  draw();
};
$("period").onchange = draw;
$("sku").onchange = load;
all("[data-key]").forEach(
  (b) =>
    (b.onclick = () => {
      $("sku").value = b.dataset.key;
      load();
    }),
);
$("help").onclick = () => $("explain").showModal();

$("export").onclick = () => {
  const header = [
    "Товар",
    "Дата",
    "Промо",
    "Факт",
    "Модель",
    "Прогноз",
    "Ошибка",
    "FA, %",
    ...keys.map((k) => models[k][0]),
    "LightGBM без акции",
    "Срез",
    "LightGBM при переносе акции на день",
  ];
  const list = windows();
  const rows = list.flatMap((w) =>
    w.rows.filter(match).map((d) => {
      const a = metrics([d], model).fa;
      return [
        $("sku").value,
        d.day,
        d.promo ? "Да" : "Нет",
        d.actual,
        models[model][0],
        d[model],
        diff(d, model),
        a == null ? "" : Number((a * 100).toFixed(1)),
        ...keys.map((k) => d[k]),
        d.without,
        w.cutoff,
        d.shifted,
      ];
    }),
  );
  downloadCsv(header, rows, `demand-${$("sku").value}-${model}-${mode}-${rows[0][1]}-${rows.at(-1)[1]}.csv`);
};

function downloadCsv(header, rows, filename) {
  const csv = [header, ...rows]
    .map((row) =>
      row
        .map((v) => (typeof v === "number" ? String(v).replace(".", ",") : v))
        .join(";"),
    )
    .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }),
  );
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}

$("book").onchange = async (e) => {
  const input = e.target, file = input.files[0];
  if (!file) return;
  input.disabled = true;
  const out = $("analysis"), note = $("file-note");
  out.replaceChildren();
  $("excel-period").hidden = true;
  $("excel-days").onchange = null;
  note.textContent = "Проверяю даты и объёмы…";
  try {
    if (!/\.xlsx$/i.test(file.name) || file.size > 1048576) throw Error("Выбери книгу XLSX до 1 МБ.");
    const rows = await orderLab.read(await file.arrayBuffer());
    const picker = $("excel-days");
    picker.value = "14";
    picker.options[1].disabled = rows.length < 84;
    picker.onchange = () => showOrders(rows, Number(picker.value));
    showOrders(rows, 14);
    $("excel-period").hidden = false;
    note.textContent = rows.length < 84 ? "Для четырёх периодов нужно минимум 84 дня истории." : "";
  } catch (error) {
    note.textContent = error.message;
  } finally {
    input.disabled = false;
    input.value = "";
  }
};

function showOrders(rows, horizon) {
    const out = $("analysis");
    const { best, next, scores, rec, total, backtest } = orderLab.analyze(rows, horizon);
    const volume = sum(next,d => d.values[best.k]);
    const columns = ["Дата", ...scores.map(s => s.name)];
    const result = next.map(d => [d.day, ...scores.map(s => d.values[s.k])]);
    const tr = cells => "<tr>" + cells.map(v => "<td>" + v + "</td>").join("") + "</tr>";
    out.innerHTML = `<div class="line"><h2>Проверка с ${rows.at(-horizon).day} по ${rows.at(-1).day}</h2><button id="save-check">Скачать проверку CSV</button></div>
      <p>История до первого прогноза — ${rows.length-horizon} дн. ${horizon === 56 ? "Четыре прогноза по 14 дней с обновлением истории перед каждым." : "Один прогноз на 14 дней."} Факт на проверке — ${fmt(total)} шт. Сравнение по средней абсолютной ошибке.</p>` +
      table(["Метод", "MAE, шт.", "FA", "Смещение", "Ошибка объёма, шт."],
        scores.map(s => tr([s.name, fmt(s.mae), pct(s.fa), pct(s.bias,true), signed(s.error)])).join("")) +
      `<p>${rec} Причину отклонения по двум столбцам установить нельзя.</p>
      <div class="line"><h2>Следующие 14 дней · ${fmt(volume)} шт.</h2><button id="save-orders">Скачать прогноз CSV</button></div>
      <p>Метод с минимальной MAE — ${best.name}. Будущий прогноз использует всю историю. Заказы считаются отдельно по каждому дню недели. Промо и остатки в расчёт не входят.</p>` +
      table(columns, result.map(([d,...vs]) => tr([d,...vs.map(fmt)])).join(""));
    $("save-orders").onclick = () => downloadCsv(columns, result, "orders-" + next[0].day + ".csv");
    $("save-check").onclick = () => downloadCsv(
      ["Дата", "Срез", "Факт", ...columns.slice(1)],
      backtest.map((d,i)=>[d.day,rows.at(-horizon-1+14*Math.floor(i/14)).day,rows.at(i-horizon).actual,...scores.map(s=>d.values[s.k])]),
      "check-" + backtest[0].day + ".csv"
    );
}

function read(key) {
  try {
    return localStorage.getItem("lab." + key);
  } catch {
    return null;
  }
}
function save(key, v) {
  try {
    localStorage.setItem("lab." + key, v);
  } catch {
    $("notice").textContent = "Браузер не разрешает сохранить настройки";
    $("notice").hidden = false;
    setTimeout(() => ($("notice").hidden = true), 3200);
  }
}
function appearance(theme, style, dense) {
  document.body.dataset.theme = theme;
  document.body.classList.toggle("text", style === "B");
  document.body.classList.toggle("compact", dense);
  $("theme").innerHTML = icon(
    theme === "dark"
      ? "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1"
      : "M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12z",
  );
  $("theme").title = theme === "dark" ? "Светлая тема" : "Тёмная тема";
  chart();
}
const prefs = $("settings").querySelector("form");
$("prefs").onclick = () => {
  prefs.elements.theme.value = document.body.dataset.theme;
  prefs.elements.style.value = document.body.classList.contains("text")
    ? "B"
    : "A";
  $("dense").checked = document.body.classList.contains("compact");
  $("settings").showModal();
};
$("cancel").onclick = () => $("settings").close();
prefs.onsubmit = () => {
  const { theme, style } = prefs.elements;
  save("theme", theme.value);
  save("menu", style.value);
  save("dense", Number($("dense").checked));
  appearance(theme.value, style.value, $("dense").checked);
};
$("theme").onclick = () => {
  const next = document.body.dataset.theme === "dark" ? "light" : "dark";
  save("theme", next);
  appearance(
    next,
    document.body.classList.contains("text") ? "B" : "A",
    document.body.classList.contains("compact"),
  );
};
appearance(
  read("theme") === "dark" ? "dark" : "light",
  read("menu"),
  read("dense") === "1",
);
window.onhashchange = setView;
window.onresize = chart;
setView();
load();
