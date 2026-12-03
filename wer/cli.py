"""python -m wer.cli demo [--out output]   → calibrate, compare strategies, write enriched contacts + report"""
import argparse
import json
from pathlib import Path

from .pipeline import read_csv, run_demo, write_csv

STRAT_ORDER = ["Single provider (atlas)", "Call every provider", "Fixed waterfall", "Optimised waterfall"]


def pct(x): return f"{100 * x:.1f}%"
def usd(x): return "–" if x is None else f"${x:,.2f}" if x >= 1 else f"${x:.3f}"


def report(res):
    R = res["results"]; opt, fixed, blast, single = (R[k]["summary"] for k in
                                                       ("Optimised waterfall", "Fixed waterfall", "Call every provider", "Single provider (atlas)"))
    cal = res["calibration"]; n = res["test_contacts"]
    save_per_contact = (fixed["email_cost"] + fixed["phone_cost"] - opt["email_cost"] - opt["phone_cost"]) / n
    breakeven = cal["spend"] / save_per_contact if save_per_contact > 0 else None
    L = ["# Fintech Waterfall Enrichment Router — run report", "",
         f"{n:,} fintech buyer contacts (compliance, risk, payments-ops, growth) at the accounts ranked by the Signal Scoring Engine. "
         f"Provider order learned on a separate calibration batch of {cal['contacts']} contacts.", "",
         "## 1. Same coverage, a fraction of the spend", "",
         "| Strategy | Verified emails | Email spend | Cost per verified email | Phones found | Phone spend |",
         "|---|---:|---:|---:|---:|---:|"]
    for k in STRAT_ORDER:
        s = R[k]["summary"]; b = "**" if k == "Optimised waterfall" else ""
        L.append(f"| {b}{k}{b} | {b}{s['verified_emails']} ({pct(s['coverage'])}){b} | {b}{usd(s['email_cost'])}{b} | "
                 f"{b}{usd(s['cost_per_verified_email'])}{b} | {s['phones']} | {usd(s['phone_cost'])} |")
    L += ["", f"The optimised waterfall finds as many verified emails as calling every provider, for "
          f"**{100 * (1 - opt['email_cost'] / blast['email_cost']):.0f}% less**, and is "
          f"**{100 * (1 - opt['email_cost'] / fixed['email_cost']):.0f}% cheaper** than the same providers in a fixed order.", "",
          "## 2. One provider is not enough for African fintech", "",
          "| Market | Single provider coverage | Waterfall coverage | Waterfall cost per verified email |", "|---|---:|---:|---:|"]
    for m, s in R["Optimised waterfall"]["by_market"].items():
        s1 = R["Single provider (atlas)"]["by_market"][m]
        L.append(f"| {m} | {pct(s1['coverage'])} | **{pct(s['coverage'])}** | {usd(s['cost_per_verified_email'])} |")
    L += ["", "## 3. The learned order (cheapest expected cost per verified hit first)", ""]
    for m, order in sorted(res["order"]["email"].items()):
        st = cal["email_stats"][m]
        L.append(f"**{m}:** " + " → ".join(f"{p} ({usd(st[p]['cost_per_verified_hit'])}/hit, {pct(st[p]['p_verified'])})" for p in order))
        L.append("")
    L += ["Pay-per-hit providers go first: you only pay them when they find something, so their coverage doesn't change their cost per hit. "
          "Pay-per-request providers are ranked by coverage in each market, which is why a big US database drops to last place in Africa.", "",
          "## 4. What it cost to learn this", "",
          f"Calibration (asking every provider about {cal['contacts']} contacts) cost **{usd(cal['spend'])}**. "
          f"The optimised order saves {usd(save_per_contact)} per contact against a fixed waterfall, so it pays for itself after "
          f"**~{breakeven:,.0f} contacts**." if breakeven else "", "",
          "## 5. Money it didn't spend", "",
          f"- **{opt['cache_hits']} duplicates** (same person from another list) were served from cache for $0.",
          f"- **{opt['suppressed']} contacts** were skipped before any credit was spent: existing customers and people who unsubscribed.",
          f"- **{opt['risky_catch_all']} contacts on catch-all domains** were flagged as risky instead of paying more providers for an answer no verifier can confirm.",
          f"- Phones were only bought for Tier A accounts ({opt['phones']} found, {usd(opt['cost_per_phone'])} each), because a phone costs 3-5x an email.", "",
          "Every enriched row records which provider supplied each value and how it was verified (`email_source`, `email_status`, `phone_source`), "
          "so a compliance team can trace where personal data came from."]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(prog="wer")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo"); d.add_argument("--data", default="data/demo"); d.add_argument("--out", default="output")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    contacts = read_csv(Path(a.data) / "contacts.csv")
    sup = [r["value"] for r in read_csv(Path(a.data) / "suppression.csv")]
    res = run_demo(contacts, sup)
    write_csv(out / "enriched_contacts.csv", res["enriched"],
              ["contact_id", "first_name", "last_name", "title", "company", "hq", "segment", "tier", "email", "email_status",
               "email_source", "phone", "phone_source", "cost", "attempts", "skipped"])
    write_csv(out / "attempt_log.csv", res["attempts"])
    rows = []
    for m, provs in res["calibration"]["email_stats"].items():
        for p, s in provs.items():
            rows.append({"market": m, "provider": p, **{k: round(v, 4) if isinstance(v, float) else v for k, v in s.items()}})
    write_csv(out / "provider_stats.csv", rows)
    (out / "summary.json").write_text(json.dumps({k: v["summary"] for k, v in res["results"].items()}, indent=2))
    rep = report(res); (out / "REPORT.md").write_text(rep, encoding="utf-8"); print(rep)


if __name__ == "__main__":
    main()
