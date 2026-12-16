"""Daily pre-open email: what was bought/sold, why, what happened to earlier trades."""
from __future__ import annotations
import re, html
from collections import Counter
from . import config, state as st


def _since(state):
    return state.get("last_report_at") or "1970"


def build(state, cfg, now):
    since = _since(state)
    trades = state["trades"]
    bought = [t for t in trades if t["opened_at"] > since and t["status"] != "failed"]
    sold = [t for t in trades if t.get("closed_at", "") > since]
    openp = [t for t in trades if t["status"] in ("open", "closing", "pending")]
    done = [t for t in trades if t["status"] == "closed"]
    live = state.get("live", {})
    eq = live.get("equity", cfg["starting_capital"])
    ret = eq / cfg["starting_capital"] - 1
    days = sorted(state["costs"])
    cyc = [c for c in state["cycles"] if c["at"] > since]
    S = []  # sections: (title, [lines])
    S.append(("Portfolio", ["Value $%s (%+.2f%% since start), cash $%s." % (
        format(eq, ",.0f"), ret * 100, format(live.get("cash", 0), ",.0f")),
        "Completed trades: %d of %d needed. Open positions: %d." % (len(done), cfg["target_trades"], len(openp))]))
    if bought:
        S.append(("Bought", ["%s %d sh @ $%.2f [%s, conf %.0f%%, trust %.2f]\n   Why: %s\n   News: %s" % (
            t["ticker"], t["qty"], t["entry_price"], t["source"], t["confidence"] * 100, t["trust"], t["reason"], t["source_url"])
            for t in bought]))
    if sold:
        S.append(("Sold / closed", ["%s %+.2f%% ($%+.0f), bought $%.2f sold $%.2f — %s" % (
            t["ticker"], t["pnl_pct"] * 100, t["pnl"], t["entry_price"], t["exit_price"], t["exit_reason"]) for t in sold]))
    prev = [t for t in openp if t not in bought]
    pos = {p["symbol"]: p for p in live.get("positions", [])}
    if prev or (openp and not bought):
        S.append(("Earlier trades still open", ["%s since %s: %s (stop %.0f%%, target +%.0f%%, sells by trading day %d)" % (
            t["ticker"], t["entry_date"],
            ("%+.2f%%" % (pos[t["ticker"]]["plpc"] * 100)) if t["ticker"] in pos else "n/a",
            cfg["stop_loss_pct"] * 100, cfg["take_profit_pct"] * 100, cfg["max_hold_days"]) for t in prev]))
    if not bought and not sold:
        skips = Counter()
        for c in cyc:
            skips.update(c.get("skips", {}))
        scanned = sum(c.get("screened", 0) for c in cyc)
        why = "; ".join("%s (%d)" % kv for kv in skips.most_common(4)) or "no qualifying news surfaced"
        S.append(("No trades this session", ["Nothing was bought or sold. %d news items were screened across %d runs. "
                                            "Main reasons: %s. A trade without a good reason is worse than no trade." % (scanned, len(cyc), why)]))
    lessons = [l["note"] for l in state["lessons"] if l["at"] > since]
    if lessons:
        S.append(("What the system learned", lessons))
    ev = state.get("report_events", [])
    if ev:
        S.append(("Emails and rule changes", ev))
    errs = sorted({e for c in cyc for e in c.get("errors", [])})[:5]
    if errs:
        S.append(("Issues", errs))
    ro = {k: v for k, v in state["overrides"].items()}
    S.append(("Rules in force", ["Max %.0f%% per stock, sell within %d trading days, stop %.1f%%, target +%.1f%%, cash reserve %.0f%%%s%s" % (
        cfg["max_position_pct"] * 100, cfg["max_hold_days"], cfg["stop_loss_pct"] * 100, cfg["take_profit_pct"] * 100,
        cfg["cash_reserve_pct"] * 100, ", PAUSED" if cfg["paused"] else "",
        (". Changed by email: %s" % ro) if ro else "")]))
    if days:
        c = state["costs"][days[-1]]
        tot = sum(v["llm_usd"] + v["infra_usd"] for v in state["costs"].values())
        S.append(("Running cost", ["Latest day %s: $%.3f (AI) + $%.2f (hosting). Total to date $%.2f." % (days[-1], c["llm_usd"], c["infra_usd"], tot)]))
    subject = "Anchorline pilot: %s — %d bought, %d sold, value $%s (%+.2f%%)" % (
        now.strftime("%d %b"), len(bought), len(sold), format(eq, ",.0f"), ret * 100)
    text = "\n\n".join("== %s ==\n%s" % (t, "\n".join("• " + l for l in ls)) for t, ls in S)
    link = lambda s: re.sub(r"(https?://\S+)", r'<a href="\1">\1</a>', html.escape(s)).replace("\n", "<br>")
    h = "<div style='font-family:Arial,sans-serif;font-size:14px;max-width:680px'>" + "".join(
        "<h3 style='margin:18px 0 6px'>%s</h3><ul>%s</ul>" % (html.escape(t), "".join("<li>%s</li>" % link(l) for l in ls)) for t, ls in S) + "</div>"
    return subject, text, h


def mark_sent(state, now):
    state["last_report_at"] = st.iso(now)
    state["report_events"] = []
