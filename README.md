# Service usage dashboard

A small operations dashboard backed by a dependency-free Python API. It summarizes the supplied 30-day service usage dataset and lets you filter by service, date range, and a service or region search.

## Run it

Requires Python 3.10 or newer. From this directory:

```sh
python app.py
```

Open <http://127.0.0.1:8000>. To use a different dataset file, set `USAGE_DATA=/path/to/service-usage.json`; the file should be a JSON array with `date`, `service`, `region`, `requests`, `errors`, `p95_ms`, and `cost_usd` fields. `PORT` can override the listen port.

The JSON API is available at `/api/data`. Optional query parameters are `service`, `start`, `end`, and `q`. `/api/health` is a simple health check.

## What the dashboard shows

- Requests and error rate across the selected period
- Mean of daily p95 latency samples and tracked spend
- Daily error-rate trend and service breakdown
- A prompt when one service's last 7-day error rate rises against its prior 7 days

Spend excludes negative cost entries until they can be reconciled. The latency metric is the arithmetic mean of daily p95 observations, not a percentile recomputed from raw request timings. The deterioration hint uses percentage-point change and needs a full prior comparison window to appear.

## Data checks

The provided file has 241 rows for 30 dates and eight services. The loader:

- Normalizes service names to lowercase, so `Payments-API` joins `payments-api`.
- Removes one exact duplicate daily row.
- Leaves missing p95 values out of latency averages and reports their count.
- Flags and excludes one negative cost from spend totals; it does not silently treat it as a credit.
- Skips rows with invalid required fields and validates date/filter input.

The original supplied file is kept in `data/service-usage.json`; the loader cleans rows in memory and does not rewrite it.

## Tests

```sh
python -m unittest -v
```

## With more time

I would validate the negative search cost against the billing source and show whether it is a legitimate credit or a malformed record before presenting a net spend figure.

