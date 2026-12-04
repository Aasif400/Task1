"""A tiny, dependency-free service usage dashboard API and web server."""
from __future__ import annotations

import json
import math
import os
from collections import defaultdict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).parent
DATA_PATH = Path(os.environ.get("USAGE_DATA", ROOT / "data" / "service-usage.json"))


def load_records(path: Path = DATA_PATH) -> tuple[list[dict], dict]:
    """Load, validate and clean daily usage rows without mutating the source."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Dataset must be a JSON array")
    clean, seen, stats = [], set(), {"input_rows": len(raw), "duplicates_removed": 0,
                                    "service_names_normalized": 0, "invalid_rows_removed": 0,
                                    "missing_latency": 0, "negative_cost_rows": 0}
    for row in raw:
        try:
            r = dict(row)
            service = str(r["service"]).strip()
            if not service:
                raise ValueError("empty service")
            canonical = service.lower()
            r["service"] = canonical
            r["date"] = date.fromisoformat(str(r["date"])).isoformat()
            for key in ("requests", "errors"):
                value = r[key]
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                    raise ValueError(f"invalid {key}")
            for key in ("p95_ms", "cost_usd"):
                value = r.get(key)
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
                    raise ValueError(f"invalid {key}")
            if r.get("p95_ms") is not None and r["p95_ms"] < 0:
                raise ValueError("negative latency")
            if service != canonical:
                stats["service_names_normalized"] += 1
            if r.get("p95_ms") is None:
                stats["missing_latency"] += 1
            r["cost_anomaly"] = r.get("cost_usd") is not None and r["cost_usd"] < 0
            if r["cost_anomaly"]:
                stats["negative_cost_rows"] += 1
            # Exact full-row duplicates are safe to remove; legitimate same-day rows remain additive.
            signature = json.dumps({k: v for k, v in r.items() if k != "cost_anomaly"}, sort_keys=True)
            if signature in seen:
                stats["duplicates_removed"] += 1
                continue
            seen.add(signature)
            clean.append(r)
        except (KeyError, TypeError, ValueError):
            stats["invalid_rows_removed"] += 1
    stats["output_rows"] = len(clean)
    return clean, stats


def filtered_records(records: list[dict], params: dict) -> list[dict]:
    service = params.get("service", [""])[0].strip().lower()
    query = params.get("q", [""])[0].strip().lower()
    start = params.get("start", [""])[0]
    end = params.get("end", [""])[0]
    if start:
        date.fromisoformat(start)
    if end:
        date.fromisoformat(end)
    if start and end and start > end:
        raise ValueError("start must be on or before end")
    return [r for r in records if (not service or r["service"] == service)
            and (not query or query in r["service"] or query in str(r.get("region", "")).lower())
            and (not start or r["date"] >= start) and (not end or r["date"] <= end)]


def summarize(records: list[dict]) -> dict:
    requests = sum(r["requests"] for r in records)
    errors = sum(r["errors"] for r in records)
    spend = sum(max(0, r.get("cost_usd") or 0) for r in records)
    latencies = [r["p95_ms"] for r in records if r.get("p95_ms") is not None]
    daily = defaultdict(lambda: {"requests": 0, "errors": 0, "spend": 0.0})
    by_service = defaultdict(lambda: {"requests": 0, "errors": 0, "spend": 0.0, "latencies": [], "days": set()})
    for r in records:
        d, s = daily[r["date"]], by_service[r["service"]]
        for target in (d, s):
            target["requests"] += r["requests"]
            target["errors"] += r["errors"]
            target["spend"] += max(0, r.get("cost_usd") or 0)
        if r.get("p95_ms") is not None:
            s["latencies"].append(r["p95_ms"])
        s["days"].add(r["date"])
    daily_rows = [{"date": k, **v, "error_rate": v["errors"] / v["requests"] if v["requests"] else 0}
                  for k, v in sorted(daily.items())]
    services = []
    for name, s in sorted(by_service.items()):
        dates = sorted(s["days"])
        recent = [r for r in records if r["service"] == name and r["date"] in dates[-7:]]
        prior_dates = set(dates[-14:-7])
        prior = [r for r in records if r["service"] == name and r["date"] in prior_dates]
        rr = sum(r["requests"] for r in recent); re = sum(r["errors"] for r in recent)
        pr = sum(r["requests"] for r in prior); pe = sum(r["errors"] for r in prior)
        recent_rate = re / rr if rr else 0
        prior_rate = pe / pr if pr else 0
        services.append({"service": name, "requests": s["requests"], "errors": s["errors"],
                         "error_rate": s["errors"] / s["requests"] if s["requests"] else 0,
                         "p95_ms": round(sum(s["latencies"]) / len(s["latencies"])) if s["latencies"] else None,
                         "spend": round(s["spend"], 2), "days": len(dates),
                         "recent_error_rate": recent_rate, "prior_error_rate": prior_rate,
                         "delta_error_rate": recent_rate - prior_rate})
    alert = max(services, key=lambda s: s["delta_error_rate"], default=None)
    if alert and (alert["delta_error_rate"] <= 0.0005 or alert["days"] < 14):
        alert = None
    return {"records": len(records), "requests": requests, "errors": errors,
            "error_rate": errors / requests if requests else 0, "spend": round(spend, 2),
            "p95_ms": round(sum(latencies) / len(latencies)) if latencies else None,
            "latency_samples": len(latencies), "days": len(daily_rows), "daily": daily_rows,
            "services": services, "alert": alert}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            return self.send_json({"ok": True})
        if parsed.path == "/api/data":
            try:
                records, quality = load_records()
                selected = filtered_records(records, parse_qs(parsed.query))
                dates = [r["date"] for r in selected]
                return self.send_json({"summary": summarize(selected), "quality": quality,
                                       "services": sorted({r["service"] for r in records}),
                                       "min_date": min(dates) if dates else None,
                                       "max_date": max(dates) if dates else None})
            except (ValueError, OSError, json.JSONDecodeError) as exc:
                return self.send_json({"error": str(exc)}, 400)
        if parsed.path == "/" or parsed.path == "/index.html":
            return self.send_file(ROOT / "index.html", "text/html; charset=utf-8")
        if parsed.path == "/app.js":
            return self.send_file(ROOT / "app.js", "text/javascript; charset=utf-8")
        if parsed.path == "/styles.css":
            return self.send_file(ROOT / "styles.css", "text/css; charset=utf-8")
        self.send_error(404)

    def send_json(self, obj, status=200):
        body = json.dumps(obj, allow_nan=False).encode()
        self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(body)

    def send_file(self, path, content_type):
        try:
            body = path.read_bytes()
        except OSError:
            return self.send_error(404)
        self.send_response(200); self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8000"))), Handler)
    print(f"Service usage dashboard: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
