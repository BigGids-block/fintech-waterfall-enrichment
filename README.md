# Fintech Waterfall Enrichment Router

**Find more fintech buyers for less money.**

Selling into fintech means reaching compliance, risk and payments-ops people: Heads of Compliance, MLROs, fraud leads. Their contact details are hard to find, and no single data provider covers every market. A provider built on US and EU data might find almost half of London's fintech buyers and only one in seven in Lagos, Accra or Nairobi.

This router tries providers **one at a time**, verifies every answer, **stops at the first verified hit**, and logs the cost of every attempt. It then learns the **cheapest provider order for each market** from your own results.

```
contact ─► suppression check ─► cache ─► provider 1 ─► verify ─┬─ valid ──────► stop, log source + cost
                                          provider 2 ◄─ miss ───┤
                                          provider 3 ◄─ invalid ┘
                                          …           catch-all ─► flag risky, stop paying
```

Python standard library only. Runs in about a second, with no API keys needed for the demo.

**▶ [Watch the 2-minute explainer](media/explainer-16x9.mp4)**

## Run it

```bash
python data/generate_demo.py data/project1 data/demo   # synthetic fintech contacts (made-up people)
python -m wer.cli demo                                  # calibrate, compare strategies, write output/
python -m unittest -v
```

## Demo results (synthetic data)

999 buyer contacts at the 600 fintech accounts ranked by the [Signal Scoring Engine](https://github.com/BigGids-block/fintech-signal-scoring-engine), across Nigeria, Ghana, Kenya, South Africa, the UK, EU, US and LatAm. Six fictional email providers with different prices, pricing models and regional strengths.

| Strategy | Verified emails | Email spend | Cost per verified email |
|---|---:|---:|---:|
| Single provider | 27.3% | $38.37 | $0.141 |
| Call every provider | 70.7% | $172.35 | $0.244 |
| Fixed-order waterfall | 70.7% | $101.41 | $0.144 |
| **Optimised waterfall** | **70.7%** | **$65.86** | **$0.093** |

It matches the coverage of calling every provider, for **62% less**. In Africa, one provider finds **15%** of buyers and the waterfall finds **69%**.

What the run shows:

- **Order matters as much as which providers you use.** The same six providers cost 35% less in the right order.
- **Pay-per-hit providers go first.** You only pay them when they find something, so their coverage doesn't change their cost per hit.
- **Regional strength matters for pay-per-request providers.** The big US-centric database comes 5th in US/UK/EU and last in Africa.
- **Catch-all domains are a money pit.** When a domain accepts every address, no verifier can confirm the email. The router flags it as risky and stops paying instead of asking five more providers.
- **Learning the order isn't free.** Calibration cost $62.74 and pays for itself after about 1,650 contacts. The report states this plainly.

## Built for fintech

| Feature | Why it matters when selling to fintech |
|---|---|
| Per-market provider order | Coverage of African, LatAm and EU fintech varies a lot by provider |
| Provenance on every field (`email_source`, `email_status`, `phone_source`) | Compliance teams ask where you got their personal data. Under GDPR, NDPR and POPIA you should be able to say |
| Suppression list checked **before** spending | Existing customers and unsubscribes cost $0 and never get emailed |
| Phones only for Tier A accounts | A phone costs 3-5x an email, so only buy them where the Signal Scoring Engine says the account is hot |
| Country-code check on phones (+234, +233, +254, +27…) | A UK number for a Lagos MLRO is a wrong number |
| Per-contact budget cap | One hard-to-find person can't burn $5 of credits |
| Duplicate cache | The same MLRO on two lists is only paid for once |

## How the order is learned

1. **Calibrate.** For a sample of contacts (here 249), ask every provider and verify every answer. Per market and provider, that gives *p*, the chance of a verified hit, and *c*, the expected cost of one attempt including verification.
2. **Sort by c ÷ p.** For a sequence of tries that stops at the first success, sorting by cost per success minimises expected spend. This is the classic optimal search-order rule.
3. **Prune.** Drop any provider whose cost per verified hit is more than a contact is worth (default $1.50).
4. **Re-calibrate monthly.** Provider coverage drifts, and the attempt log tells you when.

## Real provider test

`wer/real.py` runs the same method against **real** email finders on **your** contact list, using only free tiers:

| Provider | Free tier (Dec 2026) | Charged when |
|---|---|---|
| Hunter | 50 credits/month | an email is found |
| Prospeo | 75 credits/month | a verified email is found |
| GetProspect | 50 valid emails/month | a valid email is found |
| ZeroBounce (independent verifier) | 100 verifications/month | any result except "unknown" |

```bash
cp .env.example .env                     # paste your keys
cp real/contacts_template.csv real/contacts.csv   # ~60 real fintech contacts
python -m wer.real run                   # caches every answer, never exceeds the free caps
python -m wer.real run --mock            # dry run, no keys, no network
```

It asks every provider about every contact, verifies every answer with ZeroBounce, then replays the strategies on those real answers: best single provider, asking everyone, and a waterfall in listed and learned order. `real/` is git-ignored because it holds real names and emails. Only the aggregated `real/REPORT.md` is meant to be shared.

## Use other providers

`wer/providers.py` includes `HttpEmailFinder`, a template for any GET + JSON email-finder API: endpoint, params, the environment variable holding the key, and the response path. **It has not been tested against a live API.** Check your provider's docs, and swap `SimVerifier` for your verification provider. The router, optimiser and logs work the same with real providers.

## Run it in n8n

Same setup as Project 1: `docker build -t waterfall-engine .`, then run it on the `gtm` network. Import `n8n/fintech-waterfall-demo.json` to get the run summary on Telegram. The engine's address is `http://waterfall-engine:8089`.

## Limits, stated plainly

- Providers, prices and people are **synthetic**. The method is the point, not these exact numbers.
- Providers are simulated as independent given how visible a person is online. Real providers often share sources, which lowers the value of adding more of them. Your calibration data shows this as falling marginal hits.
- Verification is simulated as perfect apart from catch-all domains. Real verifiers also return "unknown".

---
Project 2 of a 12-part GTM engineering build series aimed at fintech. Project 1: [Signal Scoring Engine](https://github.com/BigGids-block/fintech-signal-scoring-engine).
