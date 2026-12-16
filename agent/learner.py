"""After a trade closes, move the trust score of the source that triggered it."""
from __future__ import annotations

LR, LO, HI = 0.20, 0.20, 1.50


def get(state, source):
    return state["sources"].setdefault(source, {"trust": 1.0, "wins": 0, "losses": 0, "n": 0, "pnl_pct_sum": 0.0})


def trust(state, source):
    return get(state, source)["trust"]


def learn(state, trade):
    s = get(state, trade["source"])
    r = trade["pnl_pct"]
    score = max(-1.0, min(1.0, r / 0.03))          # +/-3% move = full-strength signal
    before = s["trust"]
    s["trust"] = round(max(LO, min(HI, before + LR * score)), 3)
    s["n"] += 1
    s["wins" if r > 0 else "losses"] += 1
    s["pnl_pct_sum"] = round(s["pnl_pct_sum"] + r, 5)
    note = "%s %s closed %+.2f%% -> source %s trust %.2f -> %.2f" % (
        trade["ticker"], trade["exit_reason"], r * 100, trade["source"], before, s["trust"])
    state["lessons"].append({"at": trade["closed_at"], "note": note})
    return note
