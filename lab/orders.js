"use strict";
// This reads a narrow, values-only Excel template. No ZIP entries are written to disk.
const orderLab = (() => {
  const max = 1024 * 1024;
  const fail = (msg) => { throw new Error(msg); };
  const broken = () => fail("Проверь формат книги. Нужен один лист XLSX без защиты, ссылок и формул.");
  const iso = (ms) => new Date(ms).toISOString().slice(0, 10);
  const day = 86400000;
  const crcTable = Array.from({length: 256}, (_, n) => {
    for (let j = 0; j < 8; j++) n = (n >>> 1) ^ ((n & 1) ? 0xedb88320 : 0);
    return n;
  });

  async function unpack(buffer) {
    if (buffer.byteLength > max || buffer.byteLength < 22) broken();
    const u = new DataView(buffer);
    const word = i => u.getUint16(i, true), long = i => u.getUint32(i, true);
    const end = buffer.byteLength - 22;
    if (long(end) !== 0x06054b50 || word(end + 10) > 100 || word(end + 20)) broken();
    const decoder = new TextDecoder("utf-8", {fatal:true});
    const names = new Set(), data = new Map();
    let at = long(end + 16);
    for (let i = 0; i < word(end + 10); i++) {
      if (at + 46 > end || long(at) !== 0x02014b50 || (word(at + 8) & 1)) broken();
      const name = decoder.decode(buffer.slice(at + 46, at + 46 + word(at + 28)));
      if (names.has(name) || /vbaProject|externalLinks|embeddings|xl\/worksheets\/(?!sheet1\.xml$).+\.xml$/i.test(name)) broken();
      names.add(name);
      const entry = long(at + 42), compressed = long(at + 20), size = long(at + 24);
      const crc = long(at + 16), method = word(at + 10);
      at += 46 + word(at + 28) + word(at + 30) + word(at + 32);
      if (!["xl/worksheets/sheet1.xml", "xl/sharedStrings.xml", "xl/workbook.xml"].includes(name)) continue;
      if (entry + 30 > end || long(entry) !== 0x04034b50 || size > 2 * max) broken();
      const pos = entry + 30 + word(entry + 26) + word(entry + 28);
      if (pos + compressed > long(end + 16) || ![0,8].includes(method)) broken();
      const blob = new Blob([buffer.slice(pos, pos + compressed)]);
      const stream = method === 0 ? blob.stream() : blob.stream().pipeThrough(new DecompressionStream("deflate-raw"));
      const reader = stream.getReader(), out = new Uint8Array(size);
      let offset = 0;
      for (;;) {
        const {value, done} = await reader.read();
        if (done) break;
        if (offset + value.length > size) {
          await reader.cancel();
          broken();
        }
        out.set(value, offset);
        offset += value.length;
      }
      const checksum = out.reduce((v, b) => crcTable[(v ^ b) & 255] ^ (v >>> 8), -1);
      if (offset !== size || (~checksum >>> 0) !== crc) broken();
      const xml = decoder.decode(out);
      if (/<!DOCTYPE|<!ENTITY|<\?xml-stylesheet/i.test(xml)) broken();
      data.set(name, xml);
    }
    if (!data.has("xl/worksheets/sheet1.xml") || !data.has("xl/workbook.xml")) broken();
    return data;
  }

  async function read(buffer) {
    let files;
    try { files = await unpack(buffer); } catch { broken(); }
    const xml = name => {
      const doc = new DOMParser().parseFromString(files.get(name), "application/xml");
      if (doc.querySelector("parsererror")) broken();
      return doc;
    };
    const book = xml("xl/workbook.xml");
    if (book.querySelectorAll("sheet").length !== 1 ||
        /^(1|true)$/i.test(book.querySelector("workbookPr")?.getAttribute("date1904"))) broken();
    const sheet = xml("xl/worksheets/sheet1.xml");
    if (sheet.querySelector("f, mergeCell, hyperlink")) broken();
    const strings = files.has("xl/sharedStrings.xml") ?
      Array.from(xml("xl/sharedStrings.xml").querySelectorAll("si"), item => item.textContent.trim()) : [];
    const rows = Array.from(sheet.querySelectorAll("sheetData > row"), (row, i) => {
      const cells = Array.from(row.querySelectorAll("c")).filter(c => c.querySelector("v, is"));
      if (!cells.length) return null;
      if (cells.length !== 2) fail("Нужны две заполненные ячейки A и B в строке " + (i + 1) + ".");
      return cells.map((c, col) => {
        if (c.getAttribute("r") !== "AB"[col] + row.getAttribute("r")) broken();
        const kind = c.getAttribute("t"), v = c.textContent.trim();
        if (kind === "s" && /^\d+$/.test(v) && strings[+v] !== undefined) return strings[+v];
        if (["inlineStr", "str"].includes(kind)) return v;
        if ((kind === "n" || !kind) && /^\d+(\.0+)?$/.test(v)) return +v;
        fail("Проверь значение в ячейке " + c.getAttribute("r") + ".");
      });
    }).filter(Boolean);
    return validate(rows);
  }

  function validate(rows) {
    if (!rows.length || rows[0][0] !== "Дата" || rows[0][1] !== "Заказы")
      fail("В первой строке нужны заголовки «Дата» и «Заказы».");
    if (rows.length < 43 || rows.length > 2001) fail("Нужно от 42 до 2 000 дней истории.");
    let previous;
    return rows.slice(1).map(([v, n], i) => {
      const line = "Запись " + (i + 1) + ". ";
      const ms = typeof v === "number" ? (v - 25569) * day : Date.parse(v + "T00:00:00Z");
      if (!Number.isFinite(ms) || ms < Date.UTC(2000,0,1) || ms >= Date.UTC(2100,0,1) ||
          (typeof v === "number" ? !Number.isInteger(v) : iso(ms) !== v))
        fail(line + "Проверь дату. Нужен день с 2000 по 2099 год.");
      if (i && previous + day !== ms) fail(line + "Даты должны идти подряд, без повторов и пропусков.");
      if (!/^\d+$/.test(String(n)) || +n > 99999999) fail(line + "Укажи целое число заказанных единиц от 0 до 99 999 999.");
      previous = ms;
      return {day:iso(ms), actual:+n};
    });
  }

  const names = ["Прошлая неделя", "Среднее за 4 недели", "Сглаживание"];
  function forecast(rows) {
    const start = Date.parse(rows.at(-1).day);
    return Array.from({length:14}, (_, i) => {
      const xs = [];
      for (let j = rows.length - 7 + i % 7; j >= 0; j -= 7) xs.unshift(rows[j].actual);
      const values = [xs.at(-1), xs.slice(-4).reduce((a,b) => a+b)/4,
        xs.reduce((a,b) => 0.7*a + 0.3*b)];
      return {day:iso(start + day*(i+1)), values:values.map(x=>Math.round(x*10)/10)};
    });
  }
  function analyze(rows, horizon = 14) {
    if (![14,56].includes(horizon) || rows.length < 28 + horizon)
      fail("Для проверки за " + horizon + " дней нужны ещё 28 дней истории до неё.");
    if (!rows.every(d => Number.isSafeInteger(d.actual) && d.actual >= 0))
      fail("Для каждого дня нужен подтверждённый объём заказов.");
    const fact = rows.slice(-horizon);
    const backtest = [];
    for (let remaining = horizon; remaining > 0; remaining -= 14)
      backtest.push(...forecast(rows.slice(0, -remaining)));
    const total = fact.reduce((s,d) => s+d.actual,0);
    const scores = names.map((name, k) => {
      const diffs = backtest.map((d,i) => d.values[k] - fact[i].actual);
      const absolute = diffs.reduce((s,v) => s + Math.abs(v),0);
      const error = diffs.reduce((s,v) => s+v,0);
      return {name, k, mae:absolute/horizon, fa:total ? Math.max(0,1-absolute/total) : null,
        bias:total ? error/total : null, error};
    }).sort((a,b) => a.mae-b.mae);
    const best = scores[0];
    const next = forecast(rows);
    const rec = !total ? "На проверке нет заказов. Уточни листинг и наличие до планирования." :
      Math.abs(best.bias)>0.05 ? "Смещение выше 5% по модулю. Проверь акции и изменения ассортимента перед применением." :
      "Смещение в пределах 5%. Повтори проверку на другом периоде перед применением.";
    return {next, scores, rec, total, best, backtest};
  }
  return {unpack, read, validate, analyze};
})();
if (typeof module !== "undefined") module.exports = orderLab;
