# Demand Lab

[Русский](README.md) · [Open dashboard](https://morty00933.github.io/demand-lab/) · [Watch the 24-second tour](https://morty00933.github.io/Morty00933/demand-tour.mp4)

Compare four forecasting methods on three synthetic products across four consecutive 14-day periods. [Rank models](https://morty00933.github.io/demand-lab/#models), inspect individual errors, export daily results and compare LightGBM with a scenario that removes future promotions. Weekday profiles exclude promotional days and use only pre-forecast history. The scenarios illustrate model sensitivity and do not establish causal uplift.

The CLI also covers annual forecasting, allocation, inventory coverage, weather features and event grouping. Run `python pages.py` to build the static dashboard. With the local server running, `node tests/check_web.mjs` checks both API formats and dashboard assets. The optional `node tests/browser.cjs` suite requires Playwright and Google Chrome.

Build with `docker compose build demo`. Run `docker compose run --rm demo annual` or replace annual with all to execute every example. For a local dashboard run `docker compose up --build -d --wait web` and open [localhost](http://127.0.0.1:8765/). Stop with `docker compose down`.

[Import an Excel workbook](https://morty00933.github.io/demand-lab/#import) using the [single-sheet template](lab/orders.xlsx). Enter 42–2,000 consecutive daily observations of one product, with whole non-negative order quantities. The browser reads the XLSX locally. The dashboard compares three weekday baselines on the last 14 days, ranks them by MAE and uses all available history for a new 14-day forecast. No promotion or availability fields are inferred. Run `node --test tests/orders.test.cjs` with Node.js 24.

With at least 84 days of orders, select 56 evaluation days to pool four rolling 14-day forecasts. Download evaluation rows with each training cutoff separately from the forward forecast. The last 14 predictions of each method are identical across evaluation modes. In the demo, pooled charts, totals, rankings and CSV use the same filtered dates. The promotion tab also re-runs LightGBM with future promotions delayed by one day within each window. Use `DEMO_PORT` for the local server and web tests if port 8765 is busy.

The annual example produces 104 item-weeks and FA of 0.7931. No-history fallback is reported separately. See [methods](docs/methods.md) and [tests](tests/test_lab.py).
