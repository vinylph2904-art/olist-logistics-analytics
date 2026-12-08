"""Local, read-only Olist dashboard backed by the reconciled Gold marts."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import duckdb

from src.api.db_queries import dashboard_data, logistics_orders, options, parse_filters, prediction_data
from src.api.logistics_slicers import orders_for_range, overview_for_range, overview_trends, parse_slicers, slicer_options
from src.api.operations import DETAIL_FIELDS, choice, operations_page, order_details, risk_period
from src.api.order_inspection import order_inspection
from src.utils.paths import DASHBOARD_DB, DEMO_PREDICTION_METADATA, PREDICTION_METADATA, WAREHOUSE_DB


DEFAULT_DATABASE = DASHBOARD_DB if DASHBOARD_DB.exists() else WAREHOUSE_DB
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/css/styles.css": ("css/styles.css", "text/css; charset=utf-8"),
    "/styles.css": ("css/styles.css", "text/css; charset=utf-8"),
    "/js/api.js": ("js/api.js", "application/javascript; charset=utf-8"),
    "/js/charts.js": ("js/charts.js", "application/javascript; charset=utf-8"),
    "/js/main.js": ("js/main.js", "application/javascript; charset=utf-8"),
    "/js/operations.js": ("js/operations.js", "application/javascript; charset=utf-8"),
    "/js/order-inspection.js": ("js/order-inspection.js", "application/javascript; charset=utf-8"),
    "/js/filters.js": ("js/filters.js", "application/javascript; charset=utf-8"),
}


class DashboardHandler(BaseHTTPRequestHandler):
    database = DEFAULT_DATABASE

    def send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=float).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        request = urlsplit(self.path)
        if request.path in ASSETS:
            filename, content_type = ASSETS[request.path]
            body = files("web_dashboard").joinpath(*filename.split("/")).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if request.path not in ("/api/options", "/api/dashboard", "/api/predictions", "/api/logistics-orders",
                                "/api/logistics-options", "/api/logistics-overview", "/api/operations",
                                "/api/order-details", "/api/order-inspection"):
            self.send_error(404)
            return
        try:
            if request.path == "/api/order-inspection":
                order_id = parse_qs(request.query).get("order_id", [""])[0]
                with duckdb.connect(str(self.database), read_only=True) as connection:
                    metadata = DEMO_PREDICTION_METADATA if self.database.resolve() == DASHBOARD_DB else PREDICTION_METADATA
                    payload = order_inspection(connection, order_id, metadata)
                if payload is None:
                    self.send_json(404, {"error": "Order not found."})
                    return
            elif request.path == "/api/predictions":
                with duckdb.connect(str(self.database), read_only=True) as connection:
                    metadata = (DEMO_PREDICTION_METADATA if self.database.resolve() == DASHBOARD_DB
                                else PREDICTION_METADATA)
                    payload = prediction_data(connection, parse_qs(request.query), metadata)
            else:
                with duckdb.connect(str(self.database), read_only=True) as connection:
                    valid = options(connection)
                    if request.path == "/api/options":
                        payload = {**valid, "database_updated_at": datetime.fromtimestamp(
                            self.database.stat().st_mtime
                        ).isoformat(timespec="minutes")}
                    elif request.path == "/api/logistics-options":
                        payload = slicer_options(connection, valid)
                        payload["risk_period"] = risk_period(connection)
                    else:
                        query = parse_qs(request.query)
                        outcome = query.get("outcome", ["all"])[0]
                        if request.path == "/api/logistics-overview":
                            filters = parse_slicers(query, valid, connection)
                            grain = query.get("grain", ["month"])[0]
                            scope = choice(query, "scope", ("page", "trends"), "page")
                            payload = (overview_trends(connection, filters, grain) if scope == "trends"
                                       else overview_for_range(connection, filters, valid, grain))
                        elif request.path in ("/api/operations", "/api/order-details"):
                            filters = parse_slicers(query, valid, connection)
                            view = choice(query, "view", DETAIL_FIELDS, "delivery")
                            metadata = (DEMO_PREDICTION_METADATA if self.database.resolve() == DASHBOARD_DB
                                        else PREDICTION_METADATA)
                            payload = (operations_page(connection, filters, query, view, metadata)
                                       if request.path == "/api/operations" else
                                       order_details(connection, filters, query, view))
                        elif request.path == "/api/logistics-orders":
                            if "start" in query or "end" in query:
                                payload = orders_for_range(connection, parse_slicers(query, valid, connection), outcome)
                            else:
                                payload = logistics_orders(connection, parse_filters(query, valid), outcome)
                        else:
                            payload = dashboard_data(connection, parse_filters(query, valid), valid)
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
            return
        except (duckdb.Error, OSError) as error:
            self.send_json(503, {"error": "Gold dashboard data is unavailable", "detail": str(error)})
            return
        self.send_json(200, payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8501)))
    args = parser.parse_args()
    if not args.database.exists():
        parser.error(f"DuckDB database not found: {args.database}")
    DashboardHandler.database = args.database
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    display_host = "localhost" if args.host in ("0.0.0.0", "127.0.0.1") else args.host
    print(f"Olist dashboard: http://{display_host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
