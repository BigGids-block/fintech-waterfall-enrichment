"""Learn the cheapest provider order per market from a calibration batch.

Calibration: for a sample of contacts, ask EVERY provider and verify every answer. That gives, per market
and provider:  p = chance of a verified hit,  c = expected cost of one attempt (incl. verification).

For a sequence of independent tries that stops at the first success, the order that minimises expected
spend is ascending c / p ("cost per success"). This is the classic optimal search-order rule.
Providers whose c / p is above `max_cost_per_hit` are dropped: they cost more than a contact is worth.
"""
from __future__ import annotations

from collections import defaultdict

MARKET = {"Nigeria": "Africa", "Ghana": "Africa", "Kenya": "Africa", "South Africa": "Africa",
          "UK": "US/UK/EU", "US": "US/UK/EU", "EU": "US/UK/EU", "LatAm": "LatAm"}


def market(region):
    return MARKET.get(region, "Other")


def calibrate(contacts, providers, verifier, kind="email", phone_check_price=0.01):
    """Ask every provider about every contact. Returns stats[market][provider] and the calibration spend."""
    agg = defaultdict(lambda: defaultdict(lambda: {"n": 0, "found": 0, "valid": 0, "cost": 0.0}))
    spend = 0.0
    for c in contacts:
        m = market(c.get("hq", ""))
        for p in providers:
            r = p.lookup(c)
            s = agg[m][p.name]; s["n"] += 1; s["cost"] += r.cost
            if r.value:
                s["found"] += 1
                if kind == "email":
                    status, vc = verifier.verify(c, r.value); s["cost"] += vc
                    ok = status == "valid"
                else:
                    s["cost"] += phone_check_price; ok = r.value == c.get("_true_phone")
                s["valid"] += ok
    stats = {}
    for m, provs in agg.items():
        stats[m] = {}
        for name, s in provs.items():
            p_hit = (s["valid"] + 0.5) / (s["n"] + 1)          # tiny smoothing so 0/12 isn't "impossible"
            c_att = s["cost"] / s["n"]
            spend += s["cost"]
            stats[m][name] = {"n": s["n"], "p_found": s["found"] / s["n"], "p_verified": p_hit,
                              "cost_per_attempt": c_att, "cost_per_verified_hit": c_att / p_hit}
    return stats, round(spend, 2)


def best_order(stats, max_cost_per_hit=None):
    order = {}
    for m, provs in stats.items():
        ranked = sorted(provs, key=lambda n: provs[n]["cost_per_verified_hit"])
        if max_cost_per_hit is not None:
            ranked = [n for n in ranked if provs[n]["cost_per_verified_hit"] <= max_cost_per_hit] or ranked[:1]
        order[m] = ranked
    return order


def to_region_order(order_by_market, regions):
    return {r: order_by_market.get(market(r), []) for r in regions}
