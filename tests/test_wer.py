import unittest

from wer.optimize import best_order, calibrate
from wer.providers import SimProvider, SimVerifier
from wer.router import Policy, Router, summarize


def contact(cid="C1", hq="Nigeria", catch_all="0", tier="A", vis=1.0):
    return {"contact_id": cid, "first_name": "Ada", "last_name": "Obi", "domain": "payco.example", "hq": hq,
            "tier": tier, "_true_email": "ada.obi@payco.example", "_true_phone": "+2348012345678",
            "_visibility": vis, "_catch_all": catch_all}


ALWAYS = lambda name, price=0.05, charge="per_request", acc=1.0: SimProvider(name, "email", price, charge, {}, acc, default_coverage=1.0)
NEVER = lambda name, price=0.05, charge="per_request": SimProvider(name, "email", price, charge, {}, 1.0, default_coverage=0.0)


class TestRouter(unittest.TestCase):
    def test_stops_at_first_verified_hit(self):
        r = Router([NEVER("a"), ALWAYS("b"), ALWAYS("c")], [], SimVerifier(), Policy(phone_tiers=()))
        out = r.enrich(contact())
        self.assertEqual(out["email_source"], "b")
        self.assertEqual([l["provider"] for l in r.log], ["a", "b"])        # c never called
        self.assertAlmostEqual(out["cost"], 0.05 + 0.05 + 0.004)

    def test_per_hit_provider_costs_nothing_on_miss(self):
        r = Router([NEVER("a", charge="per_hit")], [], SimVerifier(), Policy(phone_tiers=()))
        self.assertEqual(r.enrich(contact())["cost"], 0.0)

    def test_wrong_answer_fails_verification_and_falls_through(self):
        r = Router([ALWAYS("bad", acc=0.0), ALWAYS("good")], [], SimVerifier(), Policy(phone_tiers=()))
        out = r.enrich(contact())
        self.assertEqual((out["email_source"], out["email_status"]), ("good", "valid"))

    def test_catch_all_stops_and_is_flagged_risky(self):
        r = Router([ALWAYS("a"), ALWAYS("b")], [], SimVerifier(), Policy(phone_tiers=()))
        out = r.enrich(contact(catch_all="1"))
        self.assertTrue(out["email_status"].startswith("catch_all"))
        self.assertEqual(len(r.log), 1)                                      # didn't pay provider b

    def test_suppressed_domain_costs_nothing(self):
        r = Router([ALWAYS("a")], [], SimVerifier(), Policy(), suppression=["payco.example"])
        out = r.enrich(contact())
        self.assertEqual((out["skipped"], out["cost"]), ("suppressed_domain", 0.0))

    def test_duplicate_person_served_from_cache(self):
        r = Router([ALWAYS("a")], [], SimVerifier(), Policy(phone_tiers=()))
        r.enrich(contact("C1")); out = r.enrich(contact("C2"))
        self.assertEqual((out["skipped"], out["cost"], out["email_source"]), ("cache_hit", 0.0, "a"))

    def test_phones_only_for_top_tier_and_right_country(self):
        ph = SimProvider("tel", "phone", 0.2, "per_hit", {}, 1.0, default_coverage=1.0)
        r = Router([ALWAYS("a")], [ph], SimVerifier(), Policy())
        self.assertEqual(r.enrich(contact("C1", tier="C"))["phone"], "")
        self.assertEqual(r.enrich(contact("C9", tier="A") | {"first_name": "Bo"})["phone"], "+2348012345678")

    def test_budget_cap(self):
        r = Router([NEVER(f"p{i}", price=0.3) for i in range(5)], [], SimVerifier(), Policy(max_cost_per_contact=0.6, phone_tiers=()))
        out = r.enrich(contact())
        self.assertLessEqual(out["cost"], 0.6 + 1e-9); self.assertEqual(out["skipped"], "budget_cap")

    def test_summary(self):
        s = summarize([{"email_status": "valid", "phone": "", "cost": 0.1, "attempts": 1, "skipped": ""},
                       {"email_status": "", "phone": "", "cost": 0.1, "attempts": 2, "skipped": ""}])
        self.assertEqual((s["verified_emails"], s["cost_per_verified_email"]), (1, 0.2))


class TestOptimiser(unittest.TestCase):
    def test_order_is_cost_per_verified_hit(self):
        cheap_rare = SimProvider("cheap_rare", "email", 0.01, "per_request", {}, 1.0, default_coverage=0.05)
        pricey_sure = SimProvider("pricey_sure", "email", 0.08, "per_request", {}, 1.0, default_coverage=0.95)
        per_hit = SimProvider("per_hit", "email", 0.05, "per_hit", {}, 1.0, default_coverage=0.3)
        cs = [contact(f"C{i}") | {"first_name": f"N{i}"} for i in range(300)]
        stats, _ = calibrate(cs, [cheap_rare, pricey_sure, per_hit], SimVerifier())
        order = best_order(stats)["Africa"]
        self.assertEqual(order[0], "per_hit")                 # pay only on success → cheapest per hit
        self.assertEqual(order[-1], "cheap_rare")             # $0.01 a call but $0.20+ per hit

    def test_prune_expensive(self):
        stats = {"X": {"a": {"cost_per_verified_hit": 0.1}, "b": {"cost_per_verified_hit": 5.0}}}
        self.assertEqual(best_order(stats, max_cost_per_hit=1.0)["X"], ["a"])


if __name__ == "__main__":
    unittest.main()
