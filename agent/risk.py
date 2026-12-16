"""Hard rules, enforced in plain code. The model cannot bypass these."""
from __future__ import annotations
import math, datetime as dt


def effective_conf(conf, trust):
    return conf * min(trust, 1.15)


def min_conf(cfg, behind_pace):
    return cfg["min_confidence_floor"] if behind_pace and cfg["min_confidence_floor"] < cfg["min_confidence"] else cfg["min_confidence"]


def check_entry(d, cfg, acct, positions, trades_today, trust, price, behind_pace=False):
    """Return (ok, why, qty). d is a screened decision."""
    it, tk = d["item"], d["ticker"]
    if cfg["paused"]:
        return False, "trading paused by operator", 0
    if tk not in it["tickers"]:
        return False, "ticker not in cited news item", 0
    if tk in cfg["blocked_tickers"]:
        return False, "ticker blocked by operator", 0
    if not it.get("url"):
        return False, "no source link", 0
    if len(d["reason"]) < cfg["min_reason_chars"]:
        return False, "reason too thin to audit", 0
    if trust < 0.35:
        return False, "source trust too low (%.2f)" % trust, 0
    ec = effective_conf(d["confidence"], trust)
    need = min_conf(cfg, behind_pace)
    if ec < need:
        return False, "confidence %.2f x trust %.2f below %.2f" % (d["confidence"], trust, need), 0
    held = {p["symbol"] for p in positions}
    if tk in held:
        return False, "already holding", 0
    if len(held) >= cfg["max_open_positions"]:
        return False, "max open positions reached", 0
    if trades_today >= cfg["max_new_trades_per_day"]:
        return False, "daily trade limit reached", 0
    if not price or price < cfg["min_price"]:
        return False, "price unavailable or below minimum", 0
    equity, cash = float(acct["equity"]), float(acct["cash"])
    cap = equity * cfg["max_position_pct"]
    frac = max(0.35, min(1.0, (ec - 0.4) / 0.6))
    notional = min(cap * cfg["size_pct_of_cap"] * frac, cap)
    spendable = cash - equity * cfg["cash_reserve_pct"]
    notional = min(notional, spendable)
    qty = int(math.floor(notional / price))
    if qty < 1:
        return False, "not enough spendable cash after reserve", 0
    return True, "ok", qty


def exit_reason(trade, pos, cfg, held_days, now_utc, last_day):
    """Return a reason string if the position must be sold now, else None."""
    pl = float(pos["unrealized_plpc"]) if pos else 0.0
    if pl <= -cfg["stop_loss_pct"]:
        return "stop-loss %.1f%%" % (pl * 100)
    if pl >= cfg["take_profit_pct"]:
        return "take-profit +%.1f%%" % (pl * 100)
    if held_days >= cfg["max_hold_days"]:
        return "max hold reached (%d trading days)" % held_days
    if last_day and now_utc.strftime("%H:%M") >= cfg["final_day_flatten_utc"]:
        return "pilot ending: flatten"
    return None


def check_liquidity(snap, cfg):
    """Return (ok, why). Skips thin, wide-spread or already-run-away stocks. None snapshot = no data = allowed."""
    if not snap:
        return True, "ok"
    px = snap.get("price") or 0
    if snap.get("prev_close") and snap.get("prev_volume") is not None:
        if snap["prev_close"] * snap["prev_volume"] < cfg["min_dollar_volume"]:
            return False, "thin trading (low prior-day volume)"
    if snap.get("bid") and snap.get("ask") and snap["ask"] >= snap["bid"] > 0:
        mid = (snap["ask"] + snap["bid"]) / 2
        if (snap["ask"] - snap["bid"]) / mid > cfg["max_spread_pct"]:
            return False, "bid-ask spread too wide"
    if px and snap.get("prev_close"):
        if abs(px / snap["prev_close"] - 1) > cfg["max_gap_pct"]:
            return False, "already moved %.0f%% vs prior close (not chasing)" % ((px / snap["prev_close"] - 1) * 100)
    return True, "ok"
