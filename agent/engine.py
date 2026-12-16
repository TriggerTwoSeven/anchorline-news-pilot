"""One trading cycle: inbox -> reconcile -> exits -> news -> screen -> risk checks -> orders -> log."""
from __future__ import annotations
import datetime as dt
from collections import Counter
from . import config, risk, learner, brain, news as newsmod, state as st


class Deps:
    """Injectable I/O so the whole cycle can be tested offline."""
    def __init__(self, fetch_news, screen, inbox):
        self.fetch_news, self.screen, self.inbox = fetch_news, screen, inbox


# ---------- helpers ----------
def trading_days(broker, start, end):
    try:
        return [c["date"] for c in broker.calendar(start, end)]
    except Exception:
        d, out = dt.date.fromisoformat(start), []
        while d <= dt.date.fromisoformat(end):
            if d.weekday() < 5:
                out.append(d.isoformat())
            d += dt.timedelta(days=1)
        return out


def held_days(broker, entry_date, today):
    return len([d for d in trading_days(broker, entry_date, today)])  # entry day counts as day 1


_asset_cache = {}


def _tradable(broker, tk):
    if tk not in _asset_cache:
        a = broker.asset(tk)
        _asset_cache[tk] = bool(a and a.get("tradable") and a.get("status") == "active")
    return _asset_cache[tk]


def parse_ts(s):
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def spy_price(broker):
    try:
        return broker.latest_price("SPY")
    except Exception:
        return None


def snapshot(state, now, acct, positions, spy=None):
    eq, cash = float(acct["equity"]), float(acct["cash"])
    pt = {"t": st.iso(now), "equity": round(eq, 2), "cash": round(cash, 2)}
    if spy:
        pt["spy"] = round(float(spy), 2)
    state["equity"].append(pt)
    state["equity"] = state["equity"][-1500:]
    state["live"] = {"at": st.iso(now), "equity": eq, "cash": cash, "positions": [
        {"symbol": p["symbol"], "qty": float(p["qty"]), "avg": float(p["avg_entry_price"]),
         "price": float(p["current_price"]), "value": float(p["market_value"]),
         "pl": float(p["unrealized_pl"]), "plpc": float(p["unrealized_plpc"])} for p in positions]}


def _fill_price(o, fallback):
    return float(o.get("filled_avg_price") or fallback)


def reconcile(state, broker, now):
    for t in state["trades"]:
        try:
            if t["status"] == "pending":
                o = broker.order(t["entry_order"])
                if o["status"] == "filled":
                    t.update(status="open", entry_price=_fill_price(o, t["entry_price"]), qty=int(float(o["filled_qty"])))
                elif o["status"] in ("canceled", "expired", "rejected"):
                    t["status"] = "failed"
            elif t["status"] == "closing":
                o = broker.order(t["exit_order"])
                if o["status"] == "filled":
                    _finish(state, t, _fill_price(o, t["entry_price"]), t["exit_reason"], now)
                elif o["status"] in ("canceled", "expired", "rejected"):
                    t["status"] = "open"
        except Exception:
            pass


def _finish(state, t, px, reason, now):
    t.update(status="closed", exit_price=px, exit_reason=reason, closed_at=st.iso(now),
             pnl=round((px - t["entry_price"]) * t["qty"], 2),
             pnl_pct=round(px / t["entry_price"] - 1, 5))
    note = learner.learn(state, t)
    state.setdefault("report_events", []).append("LEARNED: " + note)


def sell(state, broker, t, reason, now, summary):
    try:
        o = broker.submit(t["ticker"], t["qty"], "sell")
    except Exception as e:
        summary["errors"].append("sell %s failed: %s" % (t["ticker"], str(e)[:80]))
        return
    t.update(status="closing", exit_order=o["id"], exit_reason=reason)
    o = broker.wait_fill(o["id"])
    if o["status"] == "filled":
        _finish(state, t, _fill_price(o, t["entry_price"]), reason, now)
    summary["sold"] += 1


# ---------- main ----------
def run_cycle(state, broker, deps, now=None, log=print):
    now = now or st.utcnow()
    today = now.strftime("%Y-%m-%d")
    cfg = config.effective(state)
    sm = {"at": st.iso(now), "scanned": 0, "screened": 0, "bought": 0, "sold": 0,
          "skips": {}, "errors": [], "market_open": False}

    ev = deps.inbox(state, cfg, today)
    state.setdefault("report_events", []).extend(ev)
    cfg = config.effective(state)

    acct = broker.account()
    sm["market_open"] = bool(broker.clock()["is_open"])
    reconcile(state, broker, now)
    positions = broker.positions()
    snapshot(state, now, acct, positions, spy_price(broker))
    state["costs"].setdefault(today, {"llm_usd": 0.0, "infra_usd": cfg["infra_cost_per_day_usd"],
                                      "calls": 0, "tokens_in": 0, "tokens_out": 0})

    in_window = cfg["pilot_start"] <= today <= cfg["pilot_end"]
    last_day = today == cfg["pilot_end"]

    if sm["market_open"]:
        pos_by = {p["symbol"]: p for p in positions}
        # ---- operator flatten (email: "sell everything") ----
        if state.get("flatten_pending"):
            for t in [x for x in state["trades"] if x["status"] == "open"]:
                sell(state, broker, t, "operator instruction: flatten all positions", now, sm)
            state["flatten_pending"] = False
            state["report_events"].append("FLATTEN executed: all open positions sold on operator instruction. Trading stays paused until told to resume.")
        # ---- exits ----
        for t in [x for x in state["trades"] if x["status"] == "open"]:
            p = pos_by.get(t["ticker"])
            if p is None:
                if (parse_ts(t["opened_at"]) or now) < now - dt.timedelta(minutes=30):
                    _finish(state, t, t["entry_price"], "position not found at broker", now)
                continue
            why = risk.exit_reason(t, p, cfg, held_days(broker, t["entry_date"], today), now, last_day)
            if why:
                sell(state, broker, t, why, now, sm)
        # ---- trim any position drifting above the cap ----
        acct = broker.account(); equity = float(acct["equity"])
        for p in broker.positions():
            if float(p["market_value"]) > equity * cfg["max_position_pct"] * 1.02:
                t = next((x for x in state["trades"] if x["ticker"] == p["symbol"] and x["status"] == "open"), None)
                if t:
                    sell(state, broker, t, "position exceeded %.0f%% cap" % (cfg["max_position_pct"] * 100), now, sm)

        breaker = _breaker(state, cfg, float(broker.account()["equity"]), today)
        sm["breaker"] = breaker
        if breaker and state.get("breaker_day") != today:
            state["breaker_day"] = today
            state["report_events"].append("CIRCUIT BREAKER: portfolio is down more than %.1f%% today, so no new buys until tomorrow (exits still run)." % (cfg["daily_loss_limit_pct"] * 100))
        # ---- news ----
        held = {t["ticker"] for t in state["trades"] if t["status"] == "open"}
        opening = now.hour * 60 + now.minute < 14 * 60 + 30 + cfg["no_entry_first_minutes"]
        if opening:
            sm["skips"]["opening-minutes pause"] = 1     # news is not consumed, so nothing is lost
        elif in_window and not cfg["paused"] or held:
            since = (now - dt.timedelta(hours=cfg["max_news_age_hours"])).strftime("%Y-%m-%dT%H:%M:%SZ")
            items, errs = deps.fetch_news(broker, cfg, since)
            sm["errors"] += errs
            sm["scanned"] = len(items)
            state["seen_news"] = {k: v for k, v in state["seen_news"].items() if v > st.iso(now - dt.timedelta(days=4))}
            fresh = [i for i in items if i["id"] not in state["seen_news"]]
            cut = now - dt.timedelta(hours=cfg["max_news_age_hours"])
            fresh = [i for i in fresh if (parse_ts(i["published"]) or now) >= cut]
            fresh.sort(key=lambda i: -((100 if set(i["tickers"]) & held else 0) +
                                       newsmod.heuristic(i, learner.trust(state, i["source"]))))
            cand = []
            for i in [x for x in fresh if learner.trust(state, x["source"]) >= 0.35][:90]:
                ok_t = [t for t in i["tickers"] if _tradable(broker, t)]   # drop non-US / untradable names before paying for the LLM
                if ok_t:
                    i["tickers"] = ok_t
                    cand.append(i)
                if len(cand) >= cfg["max_items_per_cycle"]:
                    break
            sm["screened"] = len(cand)
            if cand:
                try:
                    decisions, usd, tin, tout = deps.screen(cand, held, cfg)
                    st.add_cost(state, today, usd, tin, tout, cfg["infra_cost_per_day_usd"])
                except Exception as e:
                    decisions = []
                    sm["errors"].append("screening failed: %s" % str(e)[:100])
                    cand = []   # don't mark unscreened items as seen
                for i in cand:
                    state["seen_news"][i["id"]] = st.iso(now)
                _act(state, broker, cfg, decisions, now, today, in_window, last_day, sm, breaker)
    else:
        sm["skips"]["market closed"] = 1

    state["cycles"].append(sm)
    state["cycles"] = state["cycles"][-400:]
    acct = broker.account()
    snapshot(state, now, acct, broker.positions(), spy_price(broker))
    return sm


def _breaker(state, cfg, equity_now, today):
    first = next((e for e in state["equity"] if e["t"][:10] == today), None)
    return bool(first and first["equity"] and equity_now / first["equity"] - 1 <= -cfg["daily_loss_limit_pct"])


def _pace(state, cfg, broker, today):
    started = len([t for t in state["trades"] if t["status"] != "failed"])
    days = trading_days(broker, cfg["pilot_start"], cfg["pilot_end"]) or [today]
    elapsed = len([d for d in days if d <= today])
    expected = cfg["target_trades"] * elapsed / max(1, len(days))
    return started < 0.8 * expected


def _act(state, broker, cfg, decisions, now, today, in_window, last_day, sm, breaker=False):
    skips = Counter()
    held = {t["ticker"]: t for t in state["trades"] if t["status"] == "open"}
    # sells on negative news for held names
    for d in decisions:
        if d["action"] == "sell" and d["ticker"] in held and d["confidence"] >= 0.6 and len(d["reason"]) > 15:
            t = held.pop(d["ticker"])
            sell(state, broker, t, "negative news: " + d["reason"][:200] + " [" + d["item"]["url"] + "]", now, sm)
    buys = sorted([d for d in decisions if d["action"] == "buy"], key=lambda d: -d["confidence"])
    for d in decisions:
        if d["action"] == "skip":
            skips["model judged not tradable"] += 1
    if not in_window:
        skips["outside pilot window"] += len(buys)
        buys = []
    if last_day and now.strftime("%H:%M") >= cfg["final_day_entry_cutoff_utc"]:
        skips["final-day entry cutoff"] += len(buys)
        buys = []
    if breaker:
        skips["daily loss limit reached"] += len(buys)
        buys = []
    behind = _pace(state, cfg, broker, today)
    for d in buys:
        acct = broker.account(); positions = broker.positions()
        trades_today = len([t for t in state["trades"] if t["entry_date"] == today and t["status"] != "failed"])
        tr = learner.trust(state, d["item"]["source"])
        snap = broker.snapshot(d["ticker"]) if hasattr(broker, "snapshot") else None
        price = (snap or {}).get("price") or broker.latest_price(d["ticker"])
        ok, why, qty = risk.check_entry(d, cfg, acct, positions, trades_today, tr, price, behind)
        if ok:
            ok, why = risk.check_liquidity(snap, cfg)
        if ok:
            a = broker.asset(d["ticker"])
            if not a or not a.get("tradable") or a.get("status") != "active":
                ok, why = False, "asset not tradable"
        if not ok:
            skips[why] += 1
            continue
        try:
            o = broker.submit(d["ticker"], qty, "buy")
        except Exception as e:
            skips["order rejected: " + str(e)[:50]] += 1
            continue
        o = broker.wait_fill(o["id"])
        filled = o["status"] == "filled"
        it = d["item"]
        state["trades"].append({
            "id": "T%04d" % (len(state["trades"]) + 1), "ticker": d["ticker"], "side": "long",
            "status": "open" if filled else "pending", "opened_at": st.iso(now), "entry_date": today,
            "entry_price": _fill_price(o, price), "qty": int(float(o.get("filled_qty") or qty)) if filled else qty,
            "entry_order": o["id"], "size_pct": round(qty * _fill_price(o, price) / float(acct["equity"]), 4), "source": it["source"], "source_url": it["url"], "headline": it["headline"],
            "reason": d["reason"], "confidence": d["confidence"], "trust": tr,
            "expected_move_pct": d["expected_move_pct"], "behind_pace_mode": behind,
            "news_id": it["id"], "news_published": it["published"], "model": brain.model_name(cfg),
        })
        sm["bought"] += 1
    sm["skips"] = dict(skips)
