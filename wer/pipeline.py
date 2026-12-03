"""Calibrate → learn order → enrich, and compare strategies on contacts the optimiser never saw."""
from __future__ import annotations

import csv
import random
from collections import defaultdict

from .optimize import best_order, calibrate, market, to_region_order
from .providers import demo_providers
from .router import Policy, Router, summarize

REGIONS = ["Nigeria", "Ghana", "Kenya", "South Africa", "UK", "US", "EU", "LatAm"]


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields=None):
    if not rows: return
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields or list(rows[0].keys()), extrasaction="ignore")
        w.writeheader(); w.writerows(rows)


def split(contacts, frac=0.2, seed=5):
    """Stratified by market so every market gets calibrated."""
    by = defaultdict(list)
    for c in contacts: by[market(c.get("hq", ""))].append(c)
    rng = random.Random(seed); cal, rest = [], []
    for m, cs in by.items():
        cs = cs[:]; rng.shuffle(cs); k = max(5, int(len(cs) * frac))
        cal += cs[:k]; rest += cs[k:]
    return cal, rest


def by_market(rows):
    out = {}
    groups = defaultdict(list)
    for r in rows: groups[market(r.get("hq", ""))].append(r)
    for m, rs in sorted(groups.items()):
        out[m] = summarize(rs)
    return out


def run_demo(contacts, suppression=(), cal_frac=0.2, max_cost_per_hit=1.50):
    email_p, phone_p, verifier = demo_providers()
    cal, test = split(contacts, cal_frac)

    e_stats, e_spend = calibrate(cal, email_p, verifier, "email")
    p_stats, p_spend = calibrate([c for c in cal if c.get("tier") in ("A", "B")] or cal, phone_p, verifier, "phone")
    e_order = best_order(e_stats, max_cost_per_hit)
    p_order = best_order(p_stats, max_cost_per_hit * 3)

    default_email = [p.name for p in email_p]           # alphabetical: the "we added providers as we found them" order
    default_phone = [p.name for p in phone_p]
    strategies = {
        "Single provider (atlas)": Policy(email_order={"*": ["atlas"]}, phone_order={"*": ["orbit_tel"]}),
        "Call every provider": None,                    # special: query all, keep best
        "Fixed waterfall": Policy(email_order={"*": default_email}, phone_order={"*": default_phone}),
        "Optimised waterfall": Policy(email_order=to_region_order(e_order, REGIONS),
                                      phone_order=to_region_order(p_order, REGIONS)),
    }
    results = {}
    for name, pol in strategies.items():
        if pol is None:
            rows = _call_everyone(test, email_p, phone_p, verifier, suppression)
        else:
            rows = Router(email_p, phone_p, verifier, pol, suppression).run(test)
        results[name] = {"rows": rows, "summary": summarize(rows), "by_market": by_market(rows)}
    opt_router = Router(email_p, phone_p, verifier, strategies["Optimised waterfall"], suppression)
    opt_rows = opt_router.run(test)
    return {
        "calibration": {"contacts": len(cal), "spend": round(e_spend + p_spend, 2), "email_stats": e_stats, "phone_stats": p_stats},
        "order": {"email": e_order, "phone": p_order},
        "results": results,
        "enriched": opt_rows,
        "attempts": opt_router.log,
        "test_contacts": len(test),
    }


def _call_everyone(contacts, email_p, phone_p, verifier, suppression, phone_tiers=("A",), phone_check=0.01):
    """Baseline: ask every provider about every contact and keep the best answer. Max coverage, max cost."""
    from .router import norm_key
    sup_dom = {s.lower() for s in suppression if "@" not in s}
    sup_em = {s.lower() for s in suppression if "@" in s}
    seen, rows = {}, []
    for c in contacts:
        out = {k: v for k, v in c.items() if not k.startswith("_")}
        out.update(email="", email_status="", email_source="", phone="", phone_source="", cost=0.0, email_cost=0.0, phone_cost=0.0, attempts=0, skipped="")
        k = norm_key(c)
        if c.get("domain", "").lower() in sup_dom: out["skipped"] = "suppressed_domain"; rows.append(out); continue
        if k in seen: out.update({f: seen[k][f] for f in ("email", "email_status", "email_source", "phone", "phone_source")}); out["skipped"] = "cache_hit"; rows.append(out); continue
        cost, valid, risky = 0.0, None, None
        for p in email_p:
            r = p.lookup(c); cost += r.cost; out["attempts"] += 1
            if r.value and r.value.lower() not in sup_em:
                st, vc = verifier.verify(c, r.value); cost += vc
                if st == "valid" and not valid: valid = (r.value, p.name)
                if st == "catch_all" and not risky: risky = (r.value, p.name)
        if valid: out.update(email=valid[0], email_status="valid", email_source=valid[1])
        elif risky: out.update(email=risky[0], email_status="catch_all (risky)", email_source=risky[1])
        out["email_cost"] = round(cost, 4)
        if c.get("tier") in phone_tiers:
            for p in phone_p:
                r = p.lookup(c); cost += r.cost; out["attempts"] += 1
                if r.value:
                    cost += phone_check
                    if r.value == c.get("_true_phone") and not out["phone"]: out.update(phone=r.value, phone_source=p.name)
        out["cost"] = round(cost, 4); out["phone_cost"] = round(cost - out["email_cost"], 4)
        seen[k] = out; rows.append(out)
    return rows
