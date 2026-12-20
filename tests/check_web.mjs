import assert from "node:assert/strict";
import { Script } from "node:vm";

const origin = `http://127.0.0.1:${Number(process.env.DEMO_PORT || 8765)}`;
const page = await fetch(origin);
assert.equal(page.status, 200);
const html = await page.text();
for (const [file, mime] of [
  ["dashboard.css", "text/css"],
  ["dashboard.js", "text/javascript"],
  ["orders.js", "text/javascript"],
]) {
  assert.ok(html.includes("./" + file));
  const asset = await fetch(origin + "/" + file);
  assert.equal(asset.status, 200);
  assert.ok(asset.headers.get("content-type").startsWith(mime));
  const source = await asset.text();
  if (file.endsWith(".js")) new Script(source);
}

const workbook = await fetch(origin + "/orders.xlsx");
assert.equal(workbook.status, 200);
assert.ok(workbook.headers.get("content-type").endsWith("spreadsheetml.sheet"));
for (const key of ["A", "B", "C"]) {
  const response = await fetch(origin + "/api/" + key);
  assert.equal(response.status, 200);
  const rows = await response.json();
  assert.equal(rows.length, 14);
  assert.equal(new Set(rows.map((row) => row.day)).size, 14);
  assert.ok(
    rows.every(
      (row) => Number.isFinite(row.actual) && Number.isFinite(row.forecast),
    ),
  );
  const report = await (
    await fetch(origin + "/review/" + key + ".json")
  ).json();
  assert.equal(report.length, 4);
  assert.deepEqual(
    report[0].rows.map(({ day, actual, forecast, promo }) => ({
      day,
      actual,
      forecast,
      promo,
    })),
    rows,
  );
  assert.equal(
    new Set(report.flatMap((w) => w.rows.map((d) => d.day))).size,
    56,
  );
  for (const period of report) {
    assert.equal(period.profile.length, 7);
    assert.equal(period.rows.length, 14);
    for (const d of period.rows) {
      for (const field of [
        "actual",
        "forecast",
        "last",
        "ewma",
        "average",
        "without",
        "shifted",
      ]) {
        assert.ok(Number.isFinite(d[field]) && d[field] >= 0);
      }
    }
  }
}
assert.equal((await fetch(origin + "/review/X.json")).status, 404);
assert.equal((await fetch(origin + "/api/X")).status, 404);
console.log("Dashboard scripts and API OK");
