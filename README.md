# Anchorline Capital — News-Driven Pilot (paper trading)

Autonomous system that reads public news and SEC filings, proposes long-only US stock trades with an LLM,
enforces the committee's rules in plain code, trades an **Alpaca paper account**, learns which sources to trust,
emails a daily report, obeys rule-change emails from the investment head, and publishes a 3-view dashboard.

## Flow (every 30 min while the US market is open, via GitHub Actions)
`inbox -> reconcile orders -> exits (stop/target/3-day/negative news/cap trim) -> fetch news -> LLM screen -> risk checks -> orders -> log`

| Concern | Where |
|---|---|
| Sources: Alpaca News, SEC EDGAR 8-K, GlobeNewswire, PR Newswire | `agent/news.py` |
| LLM proposes (never executes) | `agent/brain.py` |
| Hard rules: 10% cap, cash reserve, 3-day max hold, stop/target, reason + link required | `agent/risk.py`, `agent/engine.py` |
| Source trust learning after each closed trade | `agent/learner.py` |
| Email in: authorised sender only, LLM extracts, code whitelists + bounds | `agent/inbox.py` |
| Daily report (also on quiet days), 13:30 UTC = 19:00 IST | `agent/report.py` |
| Dashboard: Karthik / Family / Mr Anand | `agent/dashboard.py` → `docs/` (GitHub Pages) |

## Safety
* Alpaca client refuses any base URL that is not `paper-api.alpaca.markets`.
* The model cannot place orders; every order passes `risk.check_entry`.
* Email body is treated as untrusted data; only whitelisted keys inside fixed bounds can change.
* Sender must equal `KARTHIK_ADDRESS` and must not carry a failed SPF/DKIM/DMARC verdict.

## Setup
1. Repo secrets: `ALPACA_KEY_ID`, `ALPACA_SECRET_KEY` (paper), `ANTHROPIC_API_KEY`, `MAIL_ADDRESS`, `MAIL_APP_PASSWORD` (Gmail app password, IMAP enabled).
2. Settings → Pages → deploy from branch `main`, folder `/docs`.
3. Actions → `trade` → Run workflow (`cycle`) to test; schedules run on their own.

Local: `cp .env.example .env`, fill, `python run.py cycle|report`. Offline test: `python tests/test_offline.py`.

Family ownership shares in `agent/config.py` are an assumption (14 families, 100% total).
Learning exercise only; not investment advice.
