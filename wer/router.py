"""The waterfall: try providers in order, verify, stop at the first verified hit, log every cent."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

DIAL = {"Nigeria": "+234", "Ghana": "+233", "Kenya": "+254", "South Africa": "+27",
        "UK": "+44", "US": "+1", "EU": "+49", "LatAm": "+52"}
E164 = re.compile(r"^\+[1-9]\d{7,14}$")


@dataclass
class Policy:
    email_order: dict = field(default_factory=dict)   # region -> [provider names]; "*" = default
    phone_order: dict = field(default_factory=dict)
    catch_all: str = "stop"            # "stop": accept as risky and stop paying · "continue": keep trying
    phone_tiers: tuple = ("A",)        # only buy phones for these account tiers (phones are 5-10x the price)
    max_cost_per_contact: float = 0.60
    phone_check_price: float = 0.01    # carrier/line-type lookup per candidate phone

    def order(self, kind, region, providers):
        table = self.email_order if kind == "email" else self.phone_order
        names = table.get(region) or table.get("*") or [p.name for p in providers]
        by = {p.name: p for p in providers}
        return [by[n] for n in names if n in by]


def norm_key(c):
    return (c.get("first_name", "").strip().lower(), c.get("last_name", "").strip().lower(), c.get("domain", "").strip().lower())


class Router:
    def __init__(self, email_providers, phone_providers, verifier, policy: Policy, suppression=None):
        self.ep, self.pp, self.v, self.p = email_providers, phone_providers, verifier, policy
        self.suppress_domains = {s.lower() for s in (suppression or []) if "@" not in s}
        self.suppress_emails = {s.lower() for s in (suppression or []) if "@" in s}
        self.cache = {}
        self.log = []

    # -------------------------------------------------------------- helpers
    def _attempt(self, c, kind, step, prov, res, check, outcome):
        self.log.append({"contact_id": c["contact_id"], "region": c.get("hq", ""), "field": kind, "step": step,
                         "provider": prov, "charged": round(res, 4), "check": check, "outcome": outcome})

    def _phone_ok(self, c, phone):
        dial = DIAL.get(c.get("hq", ""))
        return bool(phone and E164.match(phone) and (dial is None or phone.startswith(dial)))

    # -------------------------------------------------------------- one contact
    def enrich(self, c):
        out = {k: v for k, v in c.items() if not k.startswith("_")}
        out.update({"email": "", "email_status": "", "email_source": "", "phone": "", "phone_source": "",
                    "cost": 0.0, "email_cost": 0.0, "phone_cost": 0.0, "attempts": 0, "skipped": ""})
        key = norm_key(c)
        if c.get("domain", "").lower() in self.suppress_domains:
            out["skipped"] = "suppressed_domain"; return out
        if key in self.cache:                       # same person from another list: free
            cached = self.cache[key]
            out.update({k: cached[k] for k in ("email", "email_status", "email_source", "phone", "phone_source")})
            out["skipped"] = "cache_hit"; return out

        spent = 0.0
        # ---- email waterfall
        risky = None
        for step, prov in enumerate(self.p.order("email", c.get("hq", ""), self.ep), 1):
            if spent >= self.p.max_cost_per_contact:
                out["skipped"] = "budget_cap"; break
            r = prov.lookup(c); spent += r.cost; out["attempts"] += 1
            if not r.value:
                self._attempt(c, "email", step, prov.name, r.cost, "", "miss"); continue
            if r.value.lower() in self.suppress_emails:
                self._attempt(c, "email", step, prov.name, r.cost, "", "suppressed")
                out["skipped"] = "suppressed_email"; break
            status, vcost = self.v.verify(c, r.value); spent += vcost
            self._attempt(c, "email", step, prov.name, r.cost + vcost, status, "hit" if status == "valid" else status)
            if status == "valid":
                out.update(email=r.value, email_status="valid", email_source=prov.name); break
            if status == "catch_all":
                risky = risky or (r.value, prov.name)
                if self.p.catch_all == "stop":
                    break                            # verifier can't tell on this domain: more providers won't help
        if not out["email"] and risky:
            out.update(email=risky[0], email_status="catch_all (risky)", email_source=risky[1])

        out["email_cost"] = round(spent, 4)
        # ---- phone waterfall (only for top-tier accounts)
        if c.get("tier", "") in self.p.phone_tiers and not out["skipped"]:
            for step, prov in enumerate(self.p.order("phone", c.get("hq", ""), self.pp), 1):
                if spent >= self.p.max_cost_per_contact: break
                r = prov.lookup(c); spent += r.cost; out["attempts"] += 1
                if not r.value or not self._phone_ok(c, r.value):
                    self._attempt(c, "phone", step, prov.name, r.cost, "", "miss" if not r.value else "bad_format"); continue
                ok = r.value == c.get("_true_phone"); spent += self.p.phone_check_price   # simulated line check
                self._attempt(c, "phone", step, prov.name, r.cost + self.p.phone_check_price, "live" if ok else "dead", "hit" if ok else "dead")
                if ok:
                    out.update(phone=r.value, phone_source=prov.name); break

        out["cost"] = round(spent, 4)
        out["phone_cost"] = round(spent - out["email_cost"], 4)
        self.cache[key] = out
        return out

    def run(self, contacts):
        return [self.enrich(c) for c in contacts]


def summarize(rows):
    n = len(rows)
    paid = [r for r in rows if r["skipped"] not in ("cache_hit", "suppressed_domain")]
    found = sum(1 for r in rows if r["email_status"] == "valid")
    risky = sum(1 for r in rows if r["email_status"].startswith("catch_all"))
    phones = sum(1 for r in rows if r["phone"])
    cost = sum(r["cost"] for r in rows)
    ecost = sum(r.get("email_cost", r["cost"]) for r in rows)
    pcost = sum(r.get("phone_cost", 0) for r in rows)
    return {
        "contacts": n, "verified_emails": found, "coverage": found / n if n else 0,
        "risky_catch_all": risky, "phones": phones, "total_cost": round(cost, 2),
        "email_cost": round(ecost, 2), "phone_cost": round(pcost, 2),
        "cost_per_verified_email": round(ecost / found, 4) if found else None,
        "cost_per_phone": round(pcost / phones, 4) if phones else None,
        "avg_attempts": round(sum(r["attempts"] for r in paid) / max(len(paid), 1), 2),
        "cache_hits": sum(1 for r in rows if r["skipped"] == "cache_hit"),
        "suppressed": sum(1 for r in rows if r["skipped"].startswith("suppressed")),
    }
