#!/usr/bin/env python3
"""Poll Elasticsearch for new AI-Cart errors and submit incidents to the RCA API."""
import hashlib
import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ES_HOST = os.getenv("ES_HOST", "http://elasticsearch:9200").rstrip("/")
ES_INDEX = os.getenv("ES_INDEX", "filebeat-*")
RCA_URL = os.getenv("RCA_URL", "http://rca-orchestrator:8000/api/incidents")
POLL_INTERVAL = max(5, int(os.getenv("POLL_INTERVAL", "15")))
STATE_DB = os.getenv("STATE_DB", "/var/lib/relay/state.sqlite3")
SERVICE_NAME = os.getenv("SERVICE_NAME", "ai-cart")
BATCH_SIZE = min(500, max(1, int(os.getenv("BATCH_SIZE", "100"))))

def log(message):
    print(f"[{datetime.now(timezone.utc).isoformat()}] {message}", flush=True)

def request_json(url, payload=None, timeout=20):
    body = None if payload is None else json.dumps(payload).encode()
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = Request(url, data=body, headers=headers, method="GET" if body is None else "POST")
    with urlopen(req, timeout=timeout) as response:
        raw = response.read()
        return json.loads(raw) if raw else {}

def main():
    os.makedirs(os.path.dirname(STATE_DB), exist_ok=True)
    conn = sqlite3.connect(STATE_DB, timeout=30)
    conn.execute("""CREATE TABLE IF NOT EXISTS delivered (
        document_id TEXT PRIMARY KEY, delivered_at TEXT NOT NULL)""")
    conn.commit()
    log(f"Relay started: ES={ES_HOST}/{ES_INDEX}, RCA={RCA_URL}, interval={POLL_INTERVAL}s")
    while True:
        try:
            query = {
                "size": BATCH_SIZE,
                "sort": [{"@timestamp": {"order": "asc"}}],
                "query": {"bool": {"filter": [
                    {"term": {"level.keyword": "ERROR"}},
                    {"term": {"service_name.keyword": SERVICE_NAME}},
                    {"range": {"@timestamp": {"gte": "now-24h"}}}
                ]}}
            }
            result = request_json(f"{ES_HOST}/{ES_INDEX}/_search", query)
            hits = result.get("hits", {}).get("hits", [])
            for hit in hits:
                doc_id = f"{hit.get('_index', '')}:{hit.get('_id', '')}"
                if conn.execute("SELECT 1 FROM delivered WHERE document_id=?", (doc_id,)).fetchone():
                    continue
                src = hit.get("_source", {})
                incident_id = hashlib.sha256(doc_id.encode()).hexdigest()
                incident = {
                    "incident_id": incident_id,
                    "source": "elasticsearch-poller",
                    "rule_name": "High Error Rate - AI-Cart",
                    "affected_service": src.get("service_name", SERVICE_NAME),
                    "timestamp": src.get("@timestamp"),
                    "error_message": str(src.get("message", "Unknown error"))[:4000],
                    "stack_trace": str(src.get("stack_trace", src.get("error.stack_trace", "")))[:12000],
                    "trace_id": src.get("trace_id", src.get("trace.id")),
                    "request_id": src.get("request_id"),
                    "elasticsearch": {"index": hit.get("_index"), "document_id": hit.get("_id")}
                }
                try:
                    request_json(RCA_URL, incident)
                    conn.execute("INSERT OR IGNORE INTO delivered VALUES (?, ?)",
                                 (doc_id, datetime.now(timezone.utc).isoformat()))
                    conn.commit()
                    log(f"RCA accepted incident {incident_id}")
                except (HTTPError, URLError, TimeoutError, ValueError) as exc:
                    log(f"Delivery failed; will retry {incident_id}: {exc}")
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            log(f"Elasticsearch polling failed: {exc}")
        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    main()
