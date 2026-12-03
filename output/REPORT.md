# Fintech Waterfall Enrichment Router — run report

999 fintech buyer contacts (compliance, risk, payments-ops, growth) at the accounts ranked by the Signal Scoring Engine. Provider order learned on a separate calibration batch of 249 contacts.

## 1. Same coverage, a fraction of the spend

| Strategy | Verified emails | Email spend | Cost per verified email | Phones found | Phone spend |
|---|---:|---:|---:|---:|---:|
| Single provider (atlas) | 273 (27.3%) | $38.37 | $0.141 | 13 | $4.42 |
| Call every provider | 706 (70.7%) | $172.35 | $0.244 | 40 | $19.77 |
| Fixed waterfall | 706 (70.7%) | $101.41 | $0.144 | 40 | $17.31 |
| **Optimised waterfall** | **706 (70.7%)** | **$65.86** | **$0.093** | 40 | $14.95 |

The optimised waterfall finds as many verified emails as calling every provider, for **62% less**, and is **35% cheaper** than the same providers in a fixed order.

## 2. One provider is not enough for African fintech

| Market | Single provider coverage | Waterfall coverage | Waterfall cost per verified email |
|---|---:|---:|---:|
| Africa | 14.9% | **69.3%** | $0.110 |
| LatAm | 22.6% | **68.5%** | $0.093 |
| US/UK/EU | 45.0% | **73.2%** | $0.073 |

## 3. The learned order (cheapest expected cost per verified hit first)

**Africa:** beacon ($0.033/hit, 17.3%) → forge ($0.047/hit, 10.1%) → ember ($0.075/hit, 35.9%) → drift ($0.111/hit, 7.7%) → cobalt ($0.250/hit, 40.7%) → atlas ($0.325/hit, 12.5%)

**LatAm:** beacon ($0.032/hit, 17.2%) → forge ($0.048/hit, 29.7%) → ember ($0.050/hit, 14.1%) → drift ($0.077/hit, 10.9%) → atlas ($0.175/hit, 23.4%) → cobalt ($0.242/hit, 42.2%)

**US/UK/EU:** beacon ($0.029/hit, 26.6%) → forge ($0.045/hit, 33.9%) → drift ($0.056/hit, 16.1%) → ember ($0.073/hit, 7.8%) → atlas ($0.105/hit, 40.1%) → cobalt ($0.198/hit, 51.6%)

Pay-per-hit providers go first: you only pay them when they find something, so their coverage doesn't change their cost per hit. Pay-per-request providers are ranked by coverage in each market, which is why a big US database drops to last place in Africa.

## 4. What it cost to learn this

Calibration (asking every provider about 249 contacts) cost **$62.74**. The optimised order saves $0.038 per contact against a fixed waterfall, so it pays for itself after **~1,653 contacts**.

## 5. Money it didn't spend

- **45 duplicates** (same person from another list) were served from cache for $0.
- **34 contacts** were skipped before any credit was spent: existing customers and people who unsubscribed.
- **91 contacts on catch-all domains** were flagged as risky instead of paying more providers for an answer no verifier can confirm.
- Phones were only bought for Tier A accounts (40 found, $0.374 each), because a phone costs 3-5x an email.

Every enriched row records which provider supplied each value and how it was verified (`email_source`, `email_status`, `phone_source`), so a compliance team can trace where personal data came from.
