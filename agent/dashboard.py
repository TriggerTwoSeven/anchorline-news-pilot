"""Static dashboard (GitHub Pages /docs). Three views: Karthik, Family, Mr Anand."""
from __future__ import annotations
import json, os
from . import config, final

DOCS = os.path.join(os.path.dirname(__file__), "..", "docs")


def build_data(state, cfg):
    return {
        "generated": state.get("live", {}).get("at"),
        "cfg": {k: cfg[k] for k in ("starting_capital", "target_trades", "max_position_pct", "max_hold_days",
                                    "stop_loss_pct", "take_profit_pct", "cash_reserve_pct", "paused", "blocked_tickers",
                                    "avoid_themes", "pilot_start", "pilot_end", "min_confidence", "daily_loss_limit_pct")},
        "overrides": state["overrides"], "live": state.get("live", {}), "equity": state["equity"],
        "trades": state["trades"], "sources": state["sources"], "costs": state["costs"],
        "rule_log": state["rule_log"], "mail_log": state["mail_log"][-30:], "lessons": state["lessons"][-40:],
        "families": config.FAMILIES, "cycles": state["cycles"][-30:],
        "ignored_mail_total": state.get("ignored_mail_total", 0),
        "news": state.get("news_log", [])[:120], "quotes": state.get("quotes", {}),
        "final": final.stats(state, cfg), "last_ok": state.get("last_ok_at"), "last_error": state.get("last_error"),
    }


def write(state, cfg):
    os.makedirs(DOCS, exist_ok=True)
    data = build_data(state, cfg)
    with open(os.path.join(DOCS, "data.json"), "w") as f:
        json.dump(data, f)
    blob = json.dumps(data).replace("</", "<\\/")
    with open(os.path.join(DOCS, "index.html"), "w") as f:
        f.write(open(TEMPLATE).read().replace("/*DATA*/null", blob))


TEMPLATE = os.path.join(os.path.dirname(__file__), "dashboard_template.html")
