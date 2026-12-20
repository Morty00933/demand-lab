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

test("Four rolling windows share the same final 14 days and never fill missing actuals", () => {
  const rows = Array.from({length:84}, (_,i) => [45351+i,20+i%11]);
  const data = validate([["Дата","Заказы"], ...rows]);
  const pooled = analyze(data,56);
  assert.equal(pooled.backtest.length,56);
  assert.deepEqual(pooled.backtest.slice(-14), analyze(data).backtest);
  assert.deepEqual(pooled.next, analyze(data).next);
  for (const score of pooled.scores) {
    const errors = pooled.backtest.map((r,i) => r.values[score.k] - data[28+i].actual);
    const actual = data.slice(-56).reduce((s,d) => s+d.actual,0);
    const abs = errors.reduce((s,n)=>s+Math.abs(n),0);
    assert.equal(score.mae,abs/56);
    assert.equal(score.fa,1-abs/actual);
    assert.equal(score.bias,errors.reduce((s,n)=>s+n,0)/actual);
  }
  assert.throws(() => analyze(data.slice(1),56));
  assert.throws(() => analyze(data,28));
  data[28].actual=9999;
  const changed=analyze(data,56);
  assert.deepEqual(changed.backtest.slice(0,14),pooled.backtest.slice(0,14));
  assert.notDeepEqual(changed.backtest.slice(14,28),pooled.backtest.slice(14,28));
  data[28].actual=null;
  assert.throws(()=>analyze(data,56));
});
