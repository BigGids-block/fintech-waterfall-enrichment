"""Tiny HTTP API so n8n can run the router. Standard library only.

  python -m wer.server                  # :8089
  GET /health  -> {"ok": true}
  GET /demo    -> calibrates on the synthetic fintech contacts, compares strategies,
                  returns {summary, by_market, order, alert_text}

Set WER_TOKEN to require `Authorization: Bearer <token>`.
"""
import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .pipeline import read_csv, run_demo

DATA = Path(__file__).resolve().parent.parent / "data" / "demo"
TOKEN = os.environ.get("WER_TOKEN", "")
_cache = {}


def demo_payload():
    if "demo" not in _cache:
        res = run_demo(read_csv(DATA / "contacts.csv"), [r["value"] for r in read_csv(DATA / "suppression.csv")])
        R = res["results"]
        opt, blast, single = R["Optimised waterfall"], R["Call every provider"], R["Single provider (atlas)"]
        o, b = opt["summary"], blast["summary"]
        af1, af2 = single["by_market"]["Africa"]["coverage"], opt["by_market"]["Africa"]["coverage"]
        text = "\n".join([
            f"💧 Waterfall enrichment · {res['test_contacts']} fintech contacts",
            f"Verified emails: {o['verified_emails']} ({100 * o['coverage']:.1f}%)",
            f"Cost per verified email: ${o['cost_per_verified_email']:.3f} (vs ${b['cost_per_verified_email']:.3f} calling every provider)",
            f"Saved ${b['email_cost'] - o['email_cost']:.0f} on emails vs calling every provider",
            f"Africa coverage: {100 * af1:.0f}% with one provider → {100 * af2:.0f}% with the waterfall",
            f"Phones (Tier A only): {o['phones']}",
            f"Skipped for $0: {o['cache_hits']} duplicates · {o['suppressed']} do-not-contact",
        ])
        _cache["demo"] = {"summary": {k: v["summary"] for k, v in R.items()},
                          "by_market": {k: v["by_market"] for k, v in R.items()},
                          "order": res["order"], "calibration_spend": res["calibration"]["spend"],
                          "alert_text": html.escape(text, quote=False)}
    return _cache["demo"]


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health": return self._send(200, {"ok": True})
        if self.path.startswith("/demo"):
            if TOKEN and self.headers.get("Authorization", "") != f"Bearer {TOKEN}":
                return self._send(401, {"error": "unauthorized"})
            return self._send(200, demo_payload())
        self._send(404, {"error": "not found"})

    def log_message(self, fmt, *a): print("[wer]", self.address_string(), fmt % a)


def main():
    port = int(os.environ.get("PORT", 8089))
    print(f"Waterfall Enrichment API on :{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
