"""Pilot rules. DEFAULTS can be changed at runtime only through validated
rule-change emails from the authorised sender (see inbox.py)."""
from __future__ import annotations

DEFAULTS = {
    "pilot_start": "2026-12-14",
    "pilot_end": "2026-12-18",
    "starting_capital": 100000.0,
    "target_trades": 20,
    # hard pilot rules
    "max_position_pct": 0.10,        # committee cap per stock
    "size_pct_of_cap": 0.80,         # we size at most 80% of the cap so drift can't breach it
    "max_hold_days": 3,              # entry day counts as day 1; sold by day 3
    "cash_reserve_pct": 0.05,        # account must never run out of cash
    "max_open_positions": 10,
    "max_new_trades_per_day": 8,
    # risk controls (limit damage of any single bad decision)
    "stop_loss_pct": 0.03,
    "take_profit_pct": 0.04,
    "min_price": 3.0,
    "daily_loss_limit_pct": 0.03,    # circuit breaker: no new buys once the day is down this much
    "no_entry_first_minutes": 5,     # opening auction noise
    # liquidity guards (Alpaca free data is the IEX feed, ~3% of volume, so thresholds are scaled down)
    "min_dollar_volume": 150000.0,   # prior-day IEX $ volume (~ $5M consolidated)
    "max_spread_pct": 0.03,
    "max_gap_pct": 0.15,             # don't chase a stock already up/down this much vs prior close
    # signal quality
    "min_confidence": 0.62,
    "min_confidence_floor": 0.55,    # lowest bar when behind the 20-trade pace
    "max_news_age_hours": 18,
    "max_items_per_cycle": 30,
    "min_reason_chars": 40,
    # no new entries in the last N minutes of the final pilot day
    "final_day_entry_cutoff_utc": "18:30",
    "final_day_flatten_utc": "20:15",
    # operator-controlled via email
    "paused": False,
    "blocked_tickers": [],
    "avoid_themes": [],
    "operator_notes": "",
    # sources the system chooses to follow
    "sources": ["alpaca_news", "sec_edgar_8k", "prnewswire"],
    "infra_cost_per_day_usd": 0.0,   # GitHub Actions/Pages free tier
    "model": "claude-opus-5-5",
    "effort": "low",
    "openrouter_model": "google/gemini-4-hydrogen",
}

# Whitelist + bounds for what an email may change.
BOUNDS = {
    "max_position_pct": (0.01, 0.20),
    "max_hold_days": (1, 5),
    "cash_reserve_pct": (0.0, 0.50),
    "max_open_positions": (1, 20),
    "max_new_trades_per_day": (0, 20),
    "stop_loss_pct": (0.005, 0.20),
    "take_profit_pct": (0.005, 0.50),
    "min_confidence": (0.30, 0.95),
    "daily_loss_limit_pct": (0.005, 0.20),
}
LIST_KEYS = ("blocked_tickers", "avoid_themes")
BOOL_KEYS = ("paused", "flatten_now")
TEXT_KEYS = {"operator_notes": 600}

FAMILIES = [  # assumed ownership shares (documented assumption; sums to 100)
    ("Family 01", 10), ("Family 02", 9), ("Family 03", 9), ("Family 04", 8),
    ("Family 05", 8), ("Family 06", 8), ("Family 07", 7), ("Family 08", 7),
    ("Family 09", 7), ("Family 10", 6), ("Family 11", 6), ("Family 12", 5),
    ("Family 13", 5), ("Family 14", 5),
]

LLM_PRICE = {  # USD per million tokens (input, output)
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "google/gemini-4-neon": (3.0, 15.0),
    "google/gemini-4-hydrogen": (1.5, 7.5),
    "google/gemini-4-carbon": (4.0, 20.0),
}


def effective(state: dict) -> dict:
    cfg = dict(DEFAULTS)
    cfg.update(state.get("overrides", {}))
    return cfg
