const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { unpack, validate, analyze } = require("../lab/orders.js");
const rows = () => [["Дата","Заказы"], ...Array.from({ length: 42 }, (_,j) => [45351+j,20+j%7])];

test("Real Excel template inflates and passes CRC, tampered archives are rejected", async () => {
  const file = fs.readFileSync(path.join(__dirname, "../lab/orders.xlsx"));
  const bytes = file.buffer.slice(file.byteOffset, file.byteOffset+file.length);
  const files = await unpack(bytes);
  assert.match(files.get("xl/worksheets/sheet1.xml"), /A1:B85/);
  const data = new DataView(bytes);
  let p = data.getUint32(data.byteLength - 6, true);
  while (p < bytes.byteLength - 22) {
    data.setUint32(p + 16, 0, true);
    p += 46 + data.getUint16(p+28,true) + data.getUint16(p+30,true) + data.getUint16(p+32,true);
  }
  await assert.rejects(unpack(bytes));
  await assert.rejects(unpack(bytes.slice(0,200)));
  await assert.rejects(unpack(new ArrayBuffer(1048577)));
});

test("Strict daily grid and non-negative integer orders", () => {
  assert.equal(validate(rows())[0].day,"2024-02-29");
  for (const cell of ["", null, -1, 0.3, "умножить", "1e2", true, "=2+3"]) {
    const data = rows();
    data[2][1] = cell;
    assert.throws(() => validate(data));
  }
  for (const date of ["2024-02-30",45351,45353,"",45352.1]) {
    const data = rows();
    data[2][0] = date;
    assert.throws(() => validate(data));
  }
  assert.throws(() => validate(rows().slice(0,42)));
});

test("Training cannot see the last 14 days. They affect scores and the future", () => {
  const data = validate(rows()), initial = analyze(data);
  assert.equal(initial.best.fa,1);
  assert.equal(initial.next.length,14);
  assert.equal(initial.next[0].day,"2024-04-11");
  data.slice(-14).forEach(d => d.actual=0);
  const changed = analyze(data);
  assert.deepEqual(initial.backtest, changed.backtest);
  assert.notDeepEqual(initial.next, changed.next);
  for (const score of changed.scores) {
    assert.equal(score.fa,null);
    assert.equal(score.bias,null);
    assert.ok(score.mae>0);
  }
});
