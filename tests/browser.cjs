// Run against the local demo in an isolated browser context.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const origin = `http://127.0.0.1:${Number(process.env.DEMO_PORT || 8765)}/`;
(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const p = await browser.newPage({ viewport: { width: 1440, height: 990 } });
    p.setDefaultTimeout(5000);
    const errors = [];
    p.on("pageerror", (e) => {
      errors.push(e.message);
      console.log(e.message);
    });
    const click = async (s) => p.locator(s).first().click(),
      nav = async (s) => {
        await click('nav a[href="#' + s + '"]');
        await p.waitForSelector('body[data-view="' + s + '"]');
      },
      sel = (s, v) => p.selectOption("#" + s, String(v)),
      wait = (s) => p.waitForSelector(s),
      size = async (w) => {
        await p.setViewportSize({ width: w, height: w > 900 ? 990 : 844 });
        await p.waitForTimeout(70);
      };
    await p.goto(origin);
    await wait("#chart");
    let runs = 0;
    for (const k of "BCA") {
      const ws = await (
        await p.request.get(origin + "review/" + k + ".json")
      ).json();
      if (k !== "B") {
        await sel("sku", k);
        await p.waitForFunction(
          () => !document.getElementById("period").disabled,
        );
      }
      const results = await p.evaluate(() => {
        const out = [];
        for (const a of [0, 1, 2, 3])
          for (const b of ["forecast", "last", "average", "ewma"])
            for (const m of ["all", "promo", "regular"]) {
              const set = (id, v) => {
                const s = document.getElementById(id);
                s.value = v;
                s.dispatchEvent(new Event("change"));
              };
              set("period", String(a));
              set("model", b);
              document.querySelector('[data-filter="' + m + '"]').click();
              out.push([
                a,
                b,
                m,
                Array.from(
                  document.querySelectorAll("#stats b"),
                  (n) => n.textContent,
                ),
                document.querySelectorAll("tbody tr").length,
                Array.from(document.querySelectorAll("#chart g[data-day]"),el => el.dataset.day),
              ]);
            }
        return out;
      });
      for (const [a, b, m, metrics, n, dates] of results) {
        const rows = ws[a].rows.filter(
          (row) => m === "all" || (m === "promo") === row.promo,
        );
        const sum = (f) => rows.reduce((s, d) => s + f(d), 0);
        const fact = sum((d) => d.actual),
          pred = sum((d) => Math.round(d[b] * 10)) / 10,
          loss = sum((d) => Math.round(Math.abs(d.actual - d[b]) * 10)) / 10;
        const need = [
          fact,
          pred,
          100 * Math.max(0, 1 - loss / fact),
          (pred / fact - 1) * 100,
        ];
        assert.equal(n, rows.length);
        assert.deepEqual(dates,rows.map(r=>r.day));
        metrics.forEach((v, i) =>
          assert.ok(
            Math.abs(parseFloat(v.replace(",", ".")) - need[i]) <= 0.050001,
            JSON.stringify([k, a, b, m, metrics, need]),
          ),
        );
        runs++;
      }
    }
    console.log(runs, "independent metrics checks");
    await sel("sku", "B");
    await p.waitForFunction(() => !document.getElementById("period").disabled);
    await sel("period", 0);
    await sel("model", "forecast");
    await click('[data-filter="all"]');
    await click('#chart g[data-day="2024-07-16"]');
    await wait(".sheet");
    assert.match(await p.innerText(".sheet"), /1,6/);
    await click("#worst");
    assert.equal(await p.getAttribute(".chosen", "data-day"), "2024-07-20");
    await click('[data-step="1"]');
    assert.equal(await p.getAttribute(".chosen", "data-day"), "2024-07-21");
    await nav("models");
    await click('[data-pool="1"]');
    assert.equal(await p.locator("#chart g[data-day]").count(),56);
    assert.equal(await p.innerText("#counter"),"56 из 56 дней");
    await sel("compare", "average");
    assert.equal(await p.locator("#chart polyline").count(), 3);
    await click('[data-filter="promo"]');
    const dPromise = p.waitForEvent("download");
    await click("#export");
    const download = await dPromise;
    const csv = require("node:fs")
      .readFileSync(await download.path(), "utf8")
      .trim()
      .split(/\r?\n/);
    assert.equal(csv.length, 13);
    assert.ok(csv.every((row) => row.split(";").length === 15));
    const lines = csv.slice(1).map(row => row.split(";"));
    assert.deepEqual(lines.map(row=>row[1]),await p.locator("#chart g[data-day]").evaluateAll(nodes=>nodes.map(n=>n.dataset.day)));
    const actual = lines.reduce((s,row)=>s+Number(row[3]),0);
    const predicted = lines.reduce((s,row)=>s+Number(row[5].replace(",",".")),0);
    const abs = lines.reduce((s,row)=>s+Math.abs(Number(row[6].replace(",","."))),0);
    const metrics = await p.locator("#stats b").allTextContents();
    [actual,predicted,100*(1-abs/actual),100*(predicted/actual-1)].forEach((value,i)=>{
      assert.ok(Math.abs(value-parseFloat(metrics[i].replace(",",".")))<0.050001);
    });
    await click("#chart g[data-day]");
    await wait(".sheet");
    assert.equal(await p.inputValue("#period"),"3");
    assert.equal(await p.getAttribute(".chosen","data-day"),lines[0][1]);
    await sel("period",0);
    await nav("promo");
    assert.equal(await p.locator("#chart polyline").count(), 3);
    await sel("scenario","shifted");
    assert.match(await p.innerText(".sheet"), /Акция на день позже/);
    await sel("model", "last");
    assert.equal(await p.locator("#chart polyline").count(), 2);
    await click('button[data-model="forecast"]');
    assert.equal(await p.inputValue("#model"), "forecast");
    await nav("season");
    assert.equal(await p.locator("tbody tr").count(), 7);
    await click("#prefs");
    await click("#dense");
    await click('input[value="dark"]');
    await click('input[value="B"]');
    await click("#done");
    await p.reload();
    await wait(".daybars");
    assert.equal(await p.getAttribute("body", "data-theme"), "dark");
    assert.ok(await p.locator("body.text.compact").count());
    assert.deepEqual(errors, []);
    console.log(
      "Day selection, model pairs, pooled CSV, promo scenarios, weekday profile and profile reload OK",
    );
    await nav("overview");
    const data = await (await p.request.get(origin + "review/B.json")).json();
    await p.route("**/review/A.json", async (r) => {
      await p.waitForTimeout(500);
      await r.fulfill({ status: 503, body: "" });
    });
    await sel("sku", "A");
    await sel("sku", "C");
    await wait("#stats b");
    await p.waitForTimeout(650);
    assert.match(await p.innerText("#stats"), /630/);
    let test = structuredClone(data);
    await p.route("**/review/B.json", (r) => r.fulfill({ json: test }));
    test[0].rows[2].day = test[0].rows[1].day;
    await sel("sku", "B");
    await wait("#retry");
    assert.ok(await p.isDisabled("#export"));
    test = structuredClone(data);
    test[0].rows[2].actual = -1;
    await click("#retry");
    await wait("#retry");
    test = structuredClone(data);
    test[0].rows[0].ewma = null;
    await click("#retry");
    await wait("#retry");
    test = structuredClone(data);
    for (const d of test[0].rows) {
      d.actual = 0;
      d.promo = false;
    }
    await click("#retry");
    await wait("#stats b");
    assert.deepEqual((await p.locator("#stats b").allTextContents()).slice(2), [
      "—",
      "—",
    ]);
    await click("[data-filter=promo]");
    assert.ok(await p.isDisabled("#export"));
    await click("[data-filter=all]");
    await nav("models");
    await wait("table");
    assert.doesNotMatch(await p.innerText("#work"), /NaN|Infinity/);
    await nav("promo");
    assert.doesNotMatch(await p.innerText("#work"), /NaN|Infinity/);
    assert.deepEqual(errors, []);
    console.log(
      "Race, retry with duplicate/negative/null, zero fact, empty promo OK",
    );
    await p.unrouteAll({ behavior: "wait" });
    await p.reload();
    await wait("#stats b");
    await nav("import");
    await p.locator("#book").setInputFiles("lab/orders.xlsx");
    await wait("#save-orders");
    await sel("excel-days",56);
    const check = p.waitForEvent("download");
    await click("#save-check");
    const checked = require("node:fs").readFileSync(await (await check).path(),"utf8").trim().split(/\r?\n/);
    assert.equal(checked.length,57);
    assert.equal(new Set(checked.slice(1).map(row=>row.split(";")[1])).size,4);
    await sel("excel-days",14);
    assert.equal(await p.locator("#analysis table").last().locator("tbody tr").count(), 14);
    await p.locator("#book").setInputFiles({name:"error.xlsx", mimeType:"application/octet-stream", buffer:Buffer.from("not a workbook")});
    await p.waitForFunction(() => document.getElementById("file-note").textContent.includes("формат"));
    assert.equal(await p.locator("#save-orders").count(),0);
    const inspect = async () => {
      const info = await p.evaluate(() => [
        innerWidth,
        document.documentElement.scrollWidth,
        document.body.dataset.view,
        ...[...document.querySelectorAll("nav,aside,.title,.toolbar")]
          .filter((el) => el.clientWidth < el.scrollWidth - 2)
          .map((el) => el.tagName),
      ]);
      assert.ok(info[1] <= info[0] && info.length === 3, JSON.stringify(info));
    };
    for (const w of [
      1440, 1221, 1121, 1101, 1040, 940, 800, 540, 390, 360, 320,
    ]) {
      await size(w);
      for (const theme of ["light", "dark"]) {
        if ((await p.getAttribute("body", "data-theme")) !== theme)
          await click("#theme");
        for (const k of ["overview", "models", "promo", "season", "detail", "import"]) {
          await p.evaluate((k) => {
            document.querySelector('nav [href="#' + k + '"]').click();
          }, k);
          await p.waitForFunction((k) => document.body.dataset.view === k, k);
          await inspect();
        }
      }
    }
    assert.deepEqual(errors, []);
    console.log("Viewports OK");
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
