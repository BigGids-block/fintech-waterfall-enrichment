"""Data providers and the email verifier.

A provider takes a contact and returns a candidate value (or nothing) and what it charged.
Two kinds ship here:
  * SimProvider: deterministic simulated providers for the demo (fictional names, fictional prices).
  * HttpEmailFinder: a template for wiring a real email-finder API. Fill in the request and parsing
    for your provider. It is NOT tested against any live API.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import urllib.parse
import urllib.request
from dataclasses import dataclass, field


@dataclass
class Result:
    value: str | None          # the email or phone found, or None
    cost: float                # USD charged for this call
    note: str = ""


def _rng(*parts) -> random.Random:
    """Same inputs → same random draw, so the demo is reproducible and order-independent."""
    h = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return random.Random(int(h[:16], 16))


# ----------------------------------------------------------------------------- simulated world
@dataclass
class SimProvider:
    """A fictional provider. `coverage[region]` = chance it returns something for a findable contact,
    `accuracy` = chance what it returns is the real address, `price` per call or per hit."""
    name: str
    field: str                       # "email" or "phone"
    price: float
    charge: str                      # "per_request" (pay every call) or "per_hit" (pay only when it returns a value)
    coverage: dict[str, float]
    accuracy: float
    default_coverage: float = 0.3

    def lookup(self, contact: dict) -> Result:
        region = contact.get("hq", "")
        p = self.coverage.get(region, self.default_coverage) * float(contact.get("_visibility", 1.0))
        r = _rng(self.name, contact["contact_id"], self.field)
        if r.random() < p:
            correct = r.random() < self.accuracy
            value = contact["_true_" + self.field] if correct else _wrong(contact, self.field, r)
            return Result(value, self.price)
        return Result(None, self.price if self.charge == "per_request" else 0.0, "no match")


def _wrong(contact, field, r):
    if field == "email":
        first, last, dom = contact["first_name"].lower(), contact["last_name"].lower(), contact["domain"]
        return r.choice([f"{first[0]}{last}@{dom}", f"{last}.{first}@{dom}", f"{first}_{last}@{dom}"])
    return contact["_true_phone"][:-4] + "".join(str(r.randint(0, 9)) for _ in range(4))


@dataclass
class SimVerifier:
    """Simulated SMTP-style verifier: valid / invalid / catch_all."""
    price: float = 0.004

    def verify(self, contact: dict, email: str) -> tuple[str, float]:
        if contact.get("_catch_all") == "1":
            return "catch_all", self.price
        return ("valid" if email == contact["_true_email"] else "invalid"), self.price


# ----------------------------------------------------------------------------- real-API template
@dataclass
class HttpEmailFinder:
    """Template adapter for a real email-finder API (GET with query params, JSON response).

    Example config (check your provider's docs for the real endpoint, params and response shape):
        HttpEmailFinder(name="my_provider", price=0.05, charge="per_hit",
                        url="https://api.example.com/v1/find",
                        params={"domain": "{domain}", "first_name": "{first_name}", "last_name": "{last_name}"},
                        key_env="MY_PROVIDER_KEY", key_param="api_key", result_path=["data", "email"])
    """
    name: str
    price: float
    charge: str
    url: str
    params: dict
    key_env: str
    key_param: str = "api_key"
    result_path: list = field(default_factory=lambda: ["email"])
    field: str = "email"
    timeout: float = 15.0

    def lookup(self, contact: dict) -> Result:
        key = os.environ.get(self.key_env)
        if not key:
            raise RuntimeError(f"{self.name}: set {self.key_env}")
        q = {k: v.format(**contact) for k, v in self.params.items()}
        q[self.key_param] = key
        with urllib.request.urlopen(self.url + "?" + urllib.parse.urlencode(q), timeout=self.timeout) as resp:
            data = json.load(resp)
        for k in self.result_path:
            data = data.get(k) if isinstance(data, dict) else None
        found = data if isinstance(data, str) and data else None
        return Result(found, self.price if (found or self.charge == "per_request") else 0.0)


# ----------------------------------------------------------------------------- demo catalogue
# Fictional providers with deliberately different strengths. Prices are illustrative, not quotes.
AFRICA = ("Nigeria", "Ghana", "Kenya", "South Africa")


def _cov(us_uk_eu, africa, latam):
    c = {r: us_uk_eu for r in ("US", "UK", "EU")}
    c.update({r: africa for r in AFRICA})
    c["LatAm"] = latam
    return c


def demo_providers():
    email = [
        SimProvider("atlas",  "email", 0.040, "per_request", _cov(0.72, 0.22, 0.40), 0.92),   # big US/EU database
        SimProvider("beacon", "email", 0.020, "per_hit",     _cov(0.45, 0.30, 0.35), 0.85),   # cheap, pay on success
        SimProvider("cobalt", "email", 0.100, "per_request", _cov(0.80, 0.62, 0.65), 0.95),   # premium, global
        SimProvider("drift",  "email", 0.008, "per_request", _cov(0.25, 0.12, 0.15), 0.70),   # bargain bin
        SimProvider("ember",  "email", 0.050, "per_hit",     _cov(0.20, 0.70, 0.30), 0.90),   # strong in African fintech
        SimProvider("forge",  "email", 0.030, "per_hit",     _cov(0.55, 0.15, 0.55), 0.88),   # EU + LatAm specialist
    ]
    phone = [
        SimProvider("orbit_tel", "phone", 0.25, "per_hit",     _cov(0.55, 0.15, 0.30), 0.90),
        SimProvider("relay_tel", "phone", 0.12, "per_request", _cov(0.35, 0.25, 0.25), 0.80),
        SimProvider("savanna_tel", "phone", 0.15, "per_hit",   _cov(0.10, 0.55, 0.10), 0.88),
    ]
    return email, phone, SimVerifier()
