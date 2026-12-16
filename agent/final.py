"""Pilot scorecard: benchmark comparison, trade statistics, committee-rule compliance, recommendation.
One computation feeds both the dashboard's 'Pilot report' tab and the final email."""
from __future__ import annotations
import datetime as dt, html, re
from . import state as st


def _wd(a, b):
    """Weekdays between two ISO dates, inclusive (entry day counts as day 1)."""
    d0, d1 = dt.date.fromisoformat(a[:10]), dt.date.fromisoformat(b[:10])
    n, d = 0, d0
    while d <= d1:
        n += d.weekday() < 5
        d += dt.timedelta(days=1)
    return n


def benchmark(state, cap):
    pts = [e for e in state["equity"] if e.get("spy")]
    if len(pts) < 2:
        return None
    p0, s0 = pts[0], pts[0]["spy"]
    port = pts[-1]["equity"] / p0["equity"] - 1
    spy = pts[-1]["spy"] / s0 - 1
    return {"since": p0["t"], "portfolio_ret": round(port, 5), "spy_ret": round(spy, 5), "alpha": round(port - spy, 5)}


def stats(state, cfg):
    cap = cfg["starting_capital"]
    eq = state.get("live", {}).get("equity", cap)
    tr = [t for t in state["trades"] if t["status"] != "failed"]
    closed = [t for t in tr if t["status"] == "closed"]
    wins = [t for t in closed if t["pnl"] > 0]
    losses = [t for t in closed if t["pnl"] <= 0]
    avg = lambda xs: sum(xs) / len(xs) if xs else 0.0
    gp, gl = sum(t["pnl"] for t in wins), -sum(t["pnl"] for t in losses)
    best = max(closed, key=lambda t: t["pnl"], default=None)
    worst = min(closed, key=lambda t: t["pnl"], default=None)
    sizes = [t["size_pct"] for t in tr if t.get("size_pct")]
    cashp = [e["cash"] / e["equity"] for e in state["equity"] if e.get("equity")]
    holds = [_wd(t["entry_date"], t["closed_at"]) for t in closed if t.get("closed_at")]
    costs = sum(c["llm_usd"] + c["infra_usd"] for c in state["costs"].values())
    bm = benchmark(state, cap)
    comp = [
        ("Every position opened for a specific news event, with a link", not any(not t.get("source_url") for t in tr),
         "%d of %d trades carry a link" % (sum(1 for t in tr if t.get("source_url")), len(tr))),
        ("Every trade has a written reason", not any(len(t.get("reason", "")) < cfg["min_reason_chars"] for t in tr), "%d trades checked" % len(tr)),
        ("No stock above %.0f%% of the portfolio at purchase" % (cfg["max_position_pct"] * 100),
         (max(sizes) <= cfg["max_position_pct"] + 1e-9) if sizes else True,
         ("largest position %.1f%%" % (max(sizes) * 100)) if sizes else "no trades yet"),
        ("Everything sold within %d trading days" % cfg["max_hold_days"], (max(holds) <= cfg["max_hold_days"]) if holds else True,
         ("longest hold %d trading days" % max(holds)) if holds else "no closed trades yet"),
        ("Account never ran out of cash", (min(cashp) > 0.01) if cashp else True,
         ("lowest cash %.1f%% of portfolio" % (min(cashp) * 100)) if cashp else "no data yet"),
        ("At least %d completed trades" % cfg["target_trades"], len(closed) >= cfg["target_trades"], "%d completed" % len(closed)),
    ]
    out = {
        "provisional": st.utcnow().strftime("%Y-%m-%d") < cfg["pilot_end"] or not closed,
        "equity": eq, "ret": eq / cap - 1, "pnl": eq - cap, "benchmark": bm,
        "completed": len(closed), "open": len([t for t in tr if t["status"] != "closed"]),
        "wins": len(wins), "losses": len(losses), "win_rate": len(wins) / len(closed) if closed else None,
        "avg_win": avg([t["pnl_pct"] for t in wins]), "avg_loss": avg([t["pnl_pct"] for t in losses]),
        "profit_factor": (gp / gl) if gl else None, "total_closed_pnl": sum(t["pnl"] for t in closed),
        "best": {"ticker": best["ticker"], "pnl": best["pnl"], "pct": best["pnl_pct"], "why": best["reason"]} if best else None,
        "worst": {"ticker": worst["ticker"], "pnl": worst["pnl"], "pct": worst["pnl_pct"], "why": worst["reason"]} if worst else None,
        "compliance": [{"rule": r, "ok": ok, "detail": d} for r, ok, d in comp],
        "cost_total": round(costs, 3), "cost_per_trade": round(costs / len(closed), 3) if closed else None,
        "rule_changes": len(state["rule_log"]),
        "sources": sorted([{"source": k, **v} for k, v in state["sources"].items()], key=lambda x: -x["trust"]),
    }
    out["verdict"] = verdict(out, cfg)
    return out


def verdict(s, cfg):
    """Plain, deterministic, honest conclusions (no invented claims)."""
    L = []
    n, bm = s["completed"], s["benchmark"]
    if n == 0:
        return ["No trades have completed yet, so there is nothing to judge."]
    L.append("The portfolio is %+.2f%% (%s) after %d completed trades, %.0f%% of them profitable." % (
        s["ret"] * 100, ("+" if s["pnl"] >= 0 else "-") + "$" + format(abs(s["pnl"]), ",.0f"), n, (s["win_rate"] or 0) * 100))
    if bm:
        L.append("Over the same period the S&P 500 returned %+.2f%%, so the system was %s the market by %.2f percentage points." % (
            bm["spy_ret"] * 100, "ahead of" if bm["alpha"] >= 0 else "behind", abs(bm["alpha"]) * 100))
    if n < cfg["target_trades"]:
        L.append("Only %d of the %d trades the committee asked for were completed, so this is too small a sample to call the strategy proven." % (n, cfg["target_trades"]))
    else:
        L.append("The committee's minimum of %d completed trades was reached." % cfg["target_trades"])
    L.append("A one-week test mostly measures luck. Treat it as a test of whether the system follows the rules and explains itself, not as proof it can beat the market.")
    bad = [c["rule"] for c in s["compliance"] if not c["ok"]]
    L.append("Rule check: all committee rules held." if not bad else "Rule check: not met - " + "; ".join(bad) + ".")
    return L


def email(state, cfg):
    s = stats(state, cfg)
    bm = s["benchmark"]
    lines = [("Result", ["Portfolio value $%s (%+.2f%%)." % (format(s["equity"], ",.0f"), s["ret"] * 100)] +
              (["S&P 500 over the same period: %+.2f%%. Difference: %+.2f points." % (bm["spy_ret"] * 100, bm["alpha"] * 100)] if bm else [])),
             ("Trades", ["%d completed (%d wins, %d losses), %d still open." % (s["completed"], s["wins"], s["losses"], s["open"]),
                         "Average win %+.2f%%, average loss %+.2f%%." % (s["avg_win"] * 100, s["avg_loss"] * 100)] +
              (["Best: %s %+.2f%%. Worst: %s %+.2f%%." % (s["best"]["ticker"], s["best"]["pct"] * 100, s["worst"]["ticker"], s["worst"]["pct"] * 100)] if s["best"] else [])),
             ("Committee rules", ["%s %s (%s)" % ("PASS" if c["ok"] else "FAIL", c["rule"], c["detail"]) for c in s["compliance"]]),
             ("Cost", ["Total $%.2f to run, %s per completed trade." % (s["cost_total"], ("$%.2f" % s["cost_per_trade"]) if s["cost_per_trade"] is not None else "n/a")]),
             ("What this means", s["verdict"])]
    subject = "Anchorline pilot: final report (%+.2f%%, %d trades completed)" % (s["ret"] * 100, s["completed"])
    text = "\n\n".join("== %s ==\n%s" % (t, "\n".join("• " + x for x in ls)) for t, ls in lines)
    h = "<div style='font-family:Arial,sans-serif;font-size:14px;max-width:680px'>" + "".join(
        "<h3 style='margin:18px 0 6px'>%s</h3><ul>%s</ul>" % (html.escape(t), "".join("<li>%s</li>" % html.escape(x) for x in ls)) for t, ls in lines) + \
        "<p style='color:#666'>Full detail and every trade's reason: the dashboard's Pilot report tab.</p></div>"
    return subject, text, h
