"""Parsers tested against response shapes from each provider's public docs (Dec 2026)."""
import unittest

from wer.real import parse_getprospect, parse_hunter, parse_prospeo, parse_tomba, parse_zerobounce, market


class TestParsers(unittest.TestCase):
    def test_hunter_found(self):
        j = {"data": {"email": "alexis@reddit.com", "score": 97, "verification": {"status": "valid"}}}
        self.assertEqual(parse_hunter(200, j, {"X-Credits-Used": "1"}), ("alexis@reddit.com", "valid", 1.0))

    def test_hunter_not_found_is_free(self):
        self.assertEqual(parse_hunter(200, {"data": {"email": None}}, {}), (None, "not_found", 0.0))

    def test_prospeo_verified(self):
        j = {"error": False, "free_enrichment": False,
             "person": {"email": {"status": "VERIFIED", "revealed": True, "email": "eva@intercom.com"}}}
        self.assertEqual(parse_prospeo(200, j, {}), ("eva@intercom.com", "verified", 1.0))

    def test_prospeo_no_match_and_masked(self):
        self.assertEqual(parse_prospeo(400, {"error": True, "error_code": "NO_MATCH"}, {}), (None, "no_match", 0.0))
        masked = {"error": False, "person": {"email": {"email": "e***@intercom.com", "revealed": False}}}
        self.assertEqual(parse_prospeo(200, masked, {})[0], None)

    def test_prospeo_free_reenrichment(self):
        j = {"error": False, "free_enrichment": True, "person": {"email": {"status": "VERIFIED", "revealed": True, "email": "a@b.co"}}}
        self.assertEqual(parse_prospeo(200, j, {})[2], 0.0)

    def test_getprospect(self):
        self.assertEqual(parse_getprospect(200, {"success": True, "data": {"email": "jane.doe@acme.com", "status": "valid"}}, {}),
                         ("jane.doe@acme.com", "valid", 1.0))
        self.assertEqual(parse_getprospect(200, {"success": True, "data": {"status": "not_found", "domain_status": "accept_all"}}, {}),
                         (None, "accept_all", 0.0))

    def test_tomba(self):
        j = {"data": {"email": "richard@piedpiper.com", "score": 100, "verification": {"status": "valid"}}}
        self.assertEqual(parse_tomba(200, j, {}), ("richard@piedpiper.com", "valid", 1.0))

    def test_zerobounce_unknown_is_free(self):
        self.assertEqual(parse_zerobounce(200, {"status": "valid"}, {}), ("valid", 1.0))
        self.assertEqual(parse_zerobounce(200, {"status": "unknown"}, {}), ("unknown", 0.0))

    def test_market(self):
        self.assertEqual((market("Nigeria"), market("KE"), market("UK"), market("")), ("Africa", "Africa", "US/UK/EU", "Unknown"))


if __name__ == "__main__":
    unittest.main()
