# Real provider test

This folder is git-ignored apart from this file and the template, because it will hold real people's names and emails.

1. Copy `contacts_template.csv` to `contacts.csv` and fill in ~60 people (compliance, risk, payments-ops and growth leads at fintechs).
   - `domain` = the company's website domain (`flutterwave.com`), never `linkedin.com`.
   - `country` = Nigeria, Kenya, Ghana, South Africa, UK, US, …
   - `known_email` (optional) = their real work email if you already know it. Leave it blank otherwise. Used only to check who answers correctly.
2. Put your API keys in `../.env` (see `../.env.example`).
3. Run `python -m wer.real run` from the repo root. Every answer is cached in `real/cache/`, so re-running never spends credits twice.
4. Share `REPORT.md`. It has only aggregated numbers, no names or emails.
