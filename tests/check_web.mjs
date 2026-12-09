import assert from "node:assert/strict";
import { Script } from "node:vm";

const origin = "http://127.0.0.1:8765";
const page = await fetch(origin);
assert.equal(page.status, 200);
const scripts = [...(await page.text()).matchAll(/<script>([\s\S]*?)<\/script>/g)];
assert.ok(scripts.length);
for (const [, source] of scripts) new Script(source);

for (const key of ["A", "B", "C"]) {
  const response = await fetch(origin + "/api/" + key);
  assert.equal(response.status, 200);
  const rows = await response.json();
  assert.equal(rows.length, 14);
  assert.equal(new Set(rows.map(row => row.day)).size, 14);
  assert.ok(rows.every(row => Number.isFinite(row.actual) && Number.isFinite(row.forecast)));
}
assert.equal((await fetch(origin + "/api/X")).status, 404);
console.log("Dashboard scripts and API OK");
