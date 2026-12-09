# Demand Lab

[Русский](README.md) · [Open dashboard](https://morty00933.github.io/demand-lab/)

Reproducible examples of short and long horizon forecasts, promotion effects, inventory coverage, allocation, weather features and event grouping. The interactive dashboard compares predicted and observed daily orders for three synthetic products. Filter promotional days to see the metrics change.

Build with `docker compose build demo`. Run `docker compose run --rm demo annual` or replace annual with all to execute every example. For a local dashboard run `docker compose up --build -d --wait web` and open [localhost](http://127.0.0.1:8765/). Stop with `docker compose down`.

The annual example produces 104 item-weeks and FA of 0.7931. No-history fallback is reported separately. See [methods](docs/methods.md) and [tests](tests/test_lab.py).
