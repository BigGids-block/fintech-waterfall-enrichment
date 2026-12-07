"""REAL provider test: ask real email-finder APIs about real fintech contacts, verify with one neutral verifier,
and work out coverage, cost per verified email and the best order per market.

    python -m wer.real run --contacts real/contacts.csv          # uses keys from .env, caches every answer
    python -m wer.real run --contacts real/contacts.csv --mock   # no keys, no network: test the pipeline
    python -m wer.real report                                     # rebuild the report from the cache (free)

Keys (put them in .env, never commit it):
    HUNTER_API_KEY, PROSPEO_API_KEY, GETPROSPECT_API_KEY, ZEROBOUNCE_API_KEY, [TOMBA_KEY, TOMBA_SECRET]

Privacy: real/ holds real people's names and emails. It is git-ignored. Only the aggregated report
(real/REPORT.md, no names or emails) is meant to be shared.

Adapters follow each provider's public API docs (checked Dec 2026). Response fields can change: if a
provider returns something unexpected, the raw JSON is in real/cache/ so you can see exactly what came back.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import hashlib
import json
import os
import random
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path("real")
CACHE = ROOT / "cache"

# List price per charged credit on each provider's entry paid plan (for cost maths; free credits cost $0 today).
# Update these if prices change: they only affect the $ figures, not coverage.
PRICE = {"hunter": 49 / 2000, "prospeo": 39 / 1000, "getprospect": 49 / 1000, "tomba": 49 / 2500, "zerobounce": 39 / 2000}
FREE_CAP = {"hunter": 50, "prospeo": 75, "getprospect": 50, "tomba": 25, "zerobounce": 100}

MARKET = {"nigeria": "Africa", "ghana": "Africa", "kenya": "Africa", "south africa": "Africa", "egypt": "Africa",
          "rwanda": "Africa", "uganda": "Africa", "tanzania": "Africa", "senegal": "Africa", "cote d'ivoire": "Africa",
          "uk": "US/UK/EU", "united kingdom": "US/UK/EU", "us": "US/UK/EU", "usa": "US/UK/EU", "united states": "US/UK/EU"}


def market(country):
    c = (country or "").strip().lower()
    return MARKET.get(c, "Africa" if c in ("ng", "gh", "ke", "za") else ("US/UK/EU" if c else "Unknown"))


def load_env(path=".env"):
    p = Path(path)
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ------------------------------------------------------------------------------------------------ http
def _ctx():
    try:
        import certifi  # noqa: F401  (python.org macOS builds sometimes lack system certs)
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def http(method, url, headers=None, body=None, timeout=100):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Accept": "application/json", "User-Agent": "fintech-waterfall-enrichment/1.0", **(headers or {})}
    if data is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ctx()) as r:
            return r.status, json.loads(r.read() or b"{}"), dict(r.headers)
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {"raw_error": str(e)}
        return e.code, payload, dict(e.headers or {})


# ------------------------------------------------------------------------------------------------ parsers
# Each returns (email or None, provider_status, credits_charged). Kept separate from HTTP so they can be tested.
def parse_hunter(code, j, headers):
    d = (j or {}).get("data") or {}
    email = d.get("email")
    status = ((d.get("verification") or {}).get("status")) or ("not_found" if not email else "unknown")
    used = headers.get("X-Credits-Used") or headers.get("x-credits-used")
    credits = float(used) if used not in (None, "") else (1.0 if email else 0.0)
    return email, status, credits


def parse_prospeo(code, j, headers):
    if (j or {}).get("error"):
        return None, (j.get("error_code") or "error").lower(), 0.0
    e = (((j or {}).get("person") or {}).get("email") or {})
    email = e.get("email")
    if not email or "*" in email or e.get("revealed") is False:
        return None, "not_revealed", 0.0
    free = bool((j or {}).get("free_enrichment"))
    return email, (e.get("status") or "unknown").lower(), 0.0 if free else 1.0


def parse_getprospect(code, j, headers):
    d = (j or {}).get("data") or {}
    status = (d.get("status") or ("error" if not (j or {}).get("success") else "unknown")).lower()
    email = d.get("email") if status not in ("not_found",) else None
    if d.get("domain_status") == "accept_all" and not email:
        status = "accept_all"
    return email, status, 1.0 if (email and status == "valid") else 0.0


def parse_tomba(code, j, headers):
    d = (j or {}).get("data") or {}
    email = d.get("email")
    status = ((d.get("verification") or {}).get("status")) or ("not_found" if not email else "unknown")
    return email, status, 1.0 if (email and status != "unknown") else 0.0


def parse_zerobounce(code, j, headers):
    s = ((j or {}).get("status") or "error").lower()
    return s, 0.0 if s in ("unknown", "error") else 1.0


# ------------------------------------------------------------------------------------------------ providers
def call_provider(name, c):
    fn, ln, dom = c["first_name"].strip(), c["last_name"].strip(), c["domain"].strip().lower()
    if name == "hunter":
        q = urllib.parse.urlencode({"domain": dom, "first_name": fn, "last_name": ln, "api_key": os.environ["HUNTER_API_KEY"]})
        return http("GET", f"https://api.hunter.io/v2/email-finder?{q}", timeout=30)
    if name == "prospeo":
        return http("POST", "https://api.prospeo.io/enrich-person", {"X-KEY": os.environ["PROSPEO_API_KEY"]},
                    {"only_verified_email": True, "data": {"first_name": fn, "last_name": ln, "company_website": dom}})
    if name == "getprospect":
        return http("POST", "https://api.getprospect.com/v2/email/find", {"x-api-key": os.environ["GETPROSPECT_API_KEY"]},
                    {"data": {"first_name": fn, "last_name": ln, "domain": dom}}, timeout=100)
    if name == "tomba":
        q = urllib.parse.urlencode({"domain": dom, "first_name": fn, "last_name": ln})
        return http("GET", f"https://api.tomba.io/v1/email-finder?{q}",
                    {"X-Tomba-Key": os.environ["TOMBA_KEY"], "X-Tomba-Secret": os.environ["TOMBA_SECRET"]}, timeout=30)
    raise ValueError(name)


PARSE = {"hunter": parse_hunter, "prospeo": parse_prospeo, "getprospect": parse_getprospect, "tomba": parse_tomba}
KEYS = {"hunter": ["HUNTER_API_KEY"], "prospeo": ["PROSPEO_API_KEY"], "getprospect": ["GETPROSPECT_API_KEY"],
        "tomba": ["TOMBA_KEY", "TOMBA_SECRET"], "zerobounce": ["ZEROBOUNCE_API_KEY"]}
PAUSE = {"hunter": 1.0, "prospeo": 1.0, "getprospect": 1.0, "tomba": 31.0}   # seconds between calls (stay inside rate limits)


def call_verifier(email):
    q = urllib.parse.urlencode({"api_key": os.environ["ZEROBOUNCE_API_KEY"], "email": email, "ip_address": ""})
    return http("GET", f"https://api.zerobounce.net/v2/validate?{q}", timeout=40)


# ------------------------------------------------------------------------------------------------ mock (offline test)
def mock_provider(name, c):
    r = random.Random(f"{name}|{c['first_name']}|{c['last_name']}|{c['domain']}")
    cover = {"hunter": 0.35, "prospeo": 0.3, "getprospect": 0.4, "tomba": 0.3}[name] * (0.6 if market(c.get("country")) == "Africa" else 1)
    email = f"{c['first_name'].lower()}.{c['last_name'].lower()}@{c['domain']}" if r.random() < cover else None
    if name == "hunter":
        return 200, {"data": {"email": email, "score": 90, "verification": {"status": "valid" if email else None}}}, {"X-Credits-Used": "1" if email else "0"}
    if name == "prospeo":
        if email:
            return 200, {"error": False, "free_enrichment": False, "person": {"email": {"email": email, "status": "VERIFIED", "revealed": True}}}, {}
        return 400, {"error": True, "error_code": "NO_MATCH"}, {}
    if name == "getprospect":
        return 200, {"success": True, "data": {"email": email, "status": "valid" if email else "not_found"}}, {}
    return 200, {"data": {"email": email, "verification": {"status": "valid" if email else None}}}, {}


def mock_verifier(email):
    r = random.Random("zb|" + email)
    return 200, {"status": r.choices(["valid", "invalid", "catch-all", "unknown"], [0.75, 0.08, 0.12, 0.05])[0]}, {}


# ------------------------------------------------------------------------------------------------ cache + run
def key_of(c):
    return hashlib.sha256(f"{c['first_name'].strip().lower()}|{c['last_name'].strip().lower()}|{c['domain'].strip().lower()}".encode()).hexdigest()[:20]


def cached(kind, k):
    p = CACHE / kind / f"{k}.json"
    return json.loads(p.read_text()) if p.exists() else None


def store(kind, k, obj):
    p = CACHE / kind / f"{k}.json"; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(obj, indent=1))


def run_provider(name, contacts, mock, cap):
    used, asked, new = 0.0, 0, 0
    for c in contacts:
        k = key_of(c)
        hit = cached(name, k)
        if hit:
            used += hit["credits"]; continue
        if used + 1 > cap:
            print(f"  [{name}] free-credit cap reached ({cap}); remaining contacts not asked"); break
        code, j, hdr = (mock_provider(name, c) if mock else call_provider(name, c))
        if code in (401, 403) or (code == 400 and "INVALID_API_KEY" in json.dumps(j)):
            print(f"  [{name}] key rejected ({code}): {json.dumps(j)[:200]}"); break
        if code == 429:
            print(f"  [{name}] rate-limited; waiting 60s"); time.sleep(60)
            code, j, hdr = call_provider(name, c)
        if code == 402 or "INSUFFICIENT_CREDITS" in json.dumps(j):
            print(f"  [{name}] out of credits"); break
        email, status, credits = PARSE[name](code, j, hdr)
        store(name, k, {"http": code, "email": email, "status": status, "credits": credits, "raw": j, "at": time.time()})
        used += credits; asked += 1; new += 1
        if not mock: time.sleep(PAUSE[name])
    print(f"  [{name}] new calls {new}, credits used so far {used:g}")


def run_verifier(contacts, providers, mock, cap):
    emails = set()
    for c in contacts:
        for p in providers:
            hit = cached(p, key_of(c))
            if hit and hit["email"]: emails.add(hit["email"].lower())
    used = 0.0
    for e in sorted(emails):
        h = hashlib.sha256(e.encode()).hexdigest()[:20]
        hit = cached("zerobounce", h)
        if hit:
            used += hit["credits"]; continue
        if used + 1 > cap:
            print(f"  [zerobounce] free-credit cap reached ({cap})"); break
        code, j, hdr = mock_verifier(e) if mock else call_verifier(e)
        status, credits = parse_zerobounce(code, j, hdr)
        store("zerobounce", h, {"email": e, "status": status, "credits": credits, "raw": j})
        used += credits
        if not mock: time.sleep(0.5)
    print(f"  [zerobounce] {len(emails)} unique emails, credits used {used:g}")


def zb(email):
    if not email: return None
    hit = cached("zerobounce", hashlib.sha256(email.lower().encode()).hexdigest()[:20])
    return hit["status"] if hit else None


# ------------------------------------------------------------------------------------------------ analysis
def outcome(p, c, use_zb):
    """What provider p said about contact c: (asked, charged, email, verdict) with verdict in valid / catch_all / invalid / none."""
    hit = cached(p, key_of(c))
    if not hit: return False, 0.0, None, "not_asked"
    email = hit["email"]
    if not email:
        return True, hit["credits"], None, "catch_all" if hit["status"] in ("accept_all",) else "none"
    if use_zb and zb(email):
        v = {"valid": "valid", "catch-all": "catch_all", "invalid": "invalid", "spamtrap": "invalid",
             "abuse": "invalid", "do_not_mail": "invalid"}.get(zb(email), "unknown")
    else:
        v = "valid" if hit["status"] in ("valid", "verified") else ("catch_all" if hit["status"] == "accept_all" else "unknown")
    return True, hit["credits"], email, v


def analyse(contacts, providers, use_zb):
    zb_price = PRICE["zerobounce"] if use_zb else 0.0
    per = defaultdict(lambda: defaultdict(lambda: {"asked": 0, "found": 0, "valid": 0, "catch_all": 0, "credits": 0.0}))
    for c in contacts:
        m = market(c.get("country"))
        for p in providers:
            asked, cr, email, v = outcome(p, c, use_zb)
            if not asked: continue
            for mk in (m, "All"):
                s = per[mk][p]; s["asked"] += 1; s["credits"] += cr
                s["found"] += bool(email); s["valid"] += v == "valid"; s["catch_all"] += v == "catch_all"
    stats = {}
    for mk, ps in per.items():
        stats[mk] = {}
        for p, s in ps.items():
            n = max(s["asked"], 1)
            cost_attempt = (s["credits"] * PRICE[p] + s["found"] * zb_price) / n
            pv = s["valid"] / n
            stats[mk][p] = {**s, "coverage": pv, "precision": s["valid"] / s["found"] if s["found"] else None,
                            "cost_per_verified": (cost_attempt / pv) if pv else None}
    return stats


def order_for(stats_m):
    return sorted(stats_m, key=lambda p: (stats_m[p]["cost_per_verified"] is None, stats_m[p]["cost_per_verified"] or 0))


def simulate(contacts, providers, use_zb, order_by_market=None, everyone=False):
    zb_price = PRICE["zerobounce"] if use_zb else 0.0
    tot = {"contacts": 0, "valid": 0, "risky": 0, "cost": 0.0, "by_market": defaultdict(lambda: {"n": 0, "valid": 0})}
    for c in contacts:
        m = market(c.get("country"))
        order = (order_by_market or {}).get(m) or (order_by_market or {}).get("All") or providers
        got, risky, verified_emails = False, False, set()
        for p in order:
            asked, cr, email, v = outcome(p, c, use_zb)
            if not asked: continue
            tot["cost"] += cr * PRICE[p]
            if email and email.lower() not in verified_emails:
                tot["cost"] += zb_price; verified_emails.add(email.lower())
            if v == "valid": got = True
            if v == "catch_all": risky = True
            if not everyone and (got or v == "catch_all"): break
        tot["contacts"] += 1; tot["valid"] += got; tot["risky"] += (risky and not got)
        tot["by_market"][m]["n"] += 1; tot["by_market"][m]["valid"] += got
    tot["coverage"] = tot["valid"] / max(tot["contacts"], 1)
    tot["cost_per_verified"] = tot["cost"] / tot["valid"] if tot["valid"] else None
    return tot


def pct(x): return "–" if x is None else f"{100 * x:.0f}%"
def usd(x): return "–" if x is None else f"${x:.3f}"


def report(contacts, providers, use_zb):
    stats = analyse(contacts, providers, use_zb)
    orders = {m: order_for(s) for m, s in stats.items()}
    singles = {p: simulate(contacts, providers, use_zb, {"All": [p]}) for p in providers}
    best_single = max(singles, key=lambda p: singles[p]["coverage"])
    blast = simulate(contacts, providers, use_zb, everyone=True)
    fixed = simulate(contacts, providers, use_zb, {"All": providers})
    learned = simulate(contacts, providers, use_zb, orders)
    markets = sorted({market(c.get("country")) for c in contacts})
    L = ["# Real provider test — results", "",
         f"{len(contacts)} real fintech contacts · providers: {', '.join(providers)} · verification: "
         f"{'ZeroBounce (independent)' if use_zb else 'each provider’s own status (no independent verifier)'}", "",
         "Free-tier credits were used. Dollar figures use each provider's entry paid-plan list price per credit "
         "(see PRICE in wer/real.py), so they show what this would cost at scale.", "",
         "## Each provider on its own", "", "| Provider | Found | Verified valid | Coverage | Precision | Cost per verified email |",
         "|---|---:|---:|---:|---:|---:|"]
    for p in providers:
        s = stats.get("All", {}).get(p)
        if s: L.append(f"| {p} | {s['found']} | {s['valid']} | {pct(s['coverage'])} | {pct(s['precision'])} | {usd(s['cost_per_verified'])} |")
    L += ["", "## By market (coverage on its own)", "", "| Market | n | " + " | ".join(providers) + " | Waterfall |",
          "|---|---:|" + "---:|" * (len(providers) + 1)]
    for m in markets:
        n = learned["by_market"][m]["n"]
        row = [pct(stats.get(m, {}).get(p, {}).get("coverage")) for p in providers]
        L.append(f"| {m} | {n} | " + " | ".join(row) + f" | **{pct(learned['by_market'][m]['valid'] / n if n else None)}** |")
    L += ["", "## Strategies, replayed on the same answers", "", "| Strategy | Verified emails | Coverage | Total cost | Cost per verified email |",
          "|---|---:|---:|---:|---:|",
          f"| Best single provider ({best_single}) | {singles[best_single]['valid']} | {pct(singles[best_single]['coverage'])} | ${singles[best_single]['cost']:.2f} | {usd(singles[best_single]['cost_per_verified'])} |",
          f"| Ask every provider | {blast['valid']} | {pct(blast['coverage'])} | ${blast['cost']:.2f} | {usd(blast['cost_per_verified'])} |",
          f"| Waterfall, providers in listed order | {fixed['valid']} | {pct(fixed['coverage'])} | ${fixed['cost']:.2f} | {usd(fixed['cost_per_verified'])} |",
          f"| **Waterfall, learned order** | **{learned['valid']}** | **{pct(learned['coverage'])}** | **${learned['cost']:.2f}** | **{usd(learned['cost_per_verified'])}** |",
          "", "_Order learned and replayed on the same contacts. With a sample this small, treat order differences as indicative._", "",
          "Learned order: " + " · ".join(f"**{m}:** {' → '.join(o)}" for m, o in sorted(orders.items())), "",
          f"Contacts on catch-all domains (no verifier can confirm): {learned['risky']}.", "",
          ]
    known = [c for c in contacts if (c.get("known_email") or "").strip()]
    if known:
        L += ["## Ground truth check (contacts whose real email you already know)", "",
              "| Provider | Answered | Correct | Wrong |", "|---|---:|---:|---:|"]
        for p in providers:
            ans = cor = 0
            for c in known:
                hit = cached(p, key_of(c))
                if hit and hit["email"]:
                    ans += 1; cor += hit["email"].strip().lower() == c["known_email"].strip().lower()
            L.append(f"| {p} | {ans} of {len(known)} | {cor} | {ans - cor} |")
        L.append("")
    L += ["## Numbers for the post", ""]
    af = [m for m in markets if m == "Africa"]
    if af:
        a_single = stats["Africa"].get(best_single, {}).get("coverage")
        a_w = learned["by_market"]["Africa"]["valid"] / max(learned["by_market"]["Africa"]["n"], 1)
        L.append(f"- Best single provider on African fintech contacts: **{pct(a_single)}** · waterfall: **{pct(a_w)}** "
                 f"(n = {learned['by_market']['Africa']['n']})")
    cheap = min(providers, key=lambda p: PRICE[p])
    cs = stats.get("All", {}).get(cheap, {})
    L += [f"- Cheapest per credit: {cheap} (${PRICE[cheap]:.3f}/credit) → {usd(cs.get('cost_per_verified'))} per verified email",
          "- Waterfall vs asking everyone: {} vs {} verified emails · cost {} vs {} per verified email".format(
              learned["valid"], blast["valid"], usd(learned["cost_per_verified"]), usd(blast["cost_per_verified"])),
          "", f"Small sample: with n = {len(contacts)}, treat differences of a few points as noise. Say the sample size in the post."]
    return "\n".join(L) + "\n"


def read_contacts(path):
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8-sig")))
    need = {"first_name", "last_name", "domain"}
    bad = [i + 2 for i, r in enumerate(rows) if not all((r.get(k) or "").strip() for k in need)]
    if bad: raise SystemExit(f"rows missing first_name/last_name/domain: {bad[:10]}")
    for r in rows:
        r["domain"] = r["domain"].strip().lower().replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]
    return rows


def main():
    ap = argparse.ArgumentParser(prog="wer.real")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--contacts", default=str(ROOT / "contacts.csv"))
    r.add_argument("--providers", default="hunter,prospeo,getprospect"); r.add_argument("--mock", action="store_true")
    r.add_argument("--no-verify", action="store_true")
    rp = sub.add_parser("report"); rp.add_argument("--contacts", default=str(ROOT / "contacts.csv"))
    rp.add_argument("--providers", default="hunter,prospeo,getprospect"); rp.add_argument("--no-verify", action="store_true")
    a = ap.parse_args()
    load_env()
    global CACHE
    if getattr(a, "mock", False):
        CACHE = ROOT / "mock_cache"
    contacts = read_contacts(a.contacts)
    providers = [p.strip() for p in a.providers.split(",") if p.strip()]
    use_zb = not a.no_verify
    if a.cmd == "run":
        if not a.mock:
            missing = [k for p in providers + (["zerobounce"] if use_zb else []) for k in KEYS[p] if not os.environ.get(k)]
            if missing: raise SystemExit(f"missing keys in .env: {', '.join(missing)}  (or drop that provider with --providers / --no-verify)")
        print(f"{len(contacts)} contacts · providers {providers} · verify {'zerobounce' if use_zb else 'off'}")
        with cf.ThreadPoolExecutor(len(providers)) as ex:
            list(ex.map(lambda p: run_provider(p, contacts, a.mock, FREE_CAP[p]), providers))
        if use_zb: run_verifier(contacts, providers, a.mock, FREE_CAP["zerobounce"])
    rep = report(contacts, providers, use_zb)
    out = ROOT / ("MOCK_REPORT.md" if getattr(a, "mock", False) else "REPORT.md")
    out.write_text(rep, encoding="utf-8"); print(rep); print(f"→ {out}")


if __name__ == "__main__":
    main()
