"""Rule-change emails. Authorised sender only; LLM extracts, code validates."""
from __future__ import annotations
import os, re
from . import config, brain, mailer, state as st

def authorised():
    """Addresses allowed to change the rules (KARTHIK_ADDRESS, comma-separated; normally just the one in the brief)."""
    return [a.strip().lower() for a in os.environ.get("KARTHIK_ADDRESS", "squad_1@pg27.mesaschool.co").split(",") if a.strip()]


def sender_ok(m):
    if m["from"] not in authorised():
        return False
    a = m.get("auth", "")
    # If Gmail recorded an authentication verdict, a failure means a spoofed From.
    return not any(x in a for x in ("dkim=fail", "spf=fail", "dmarc=fail"))


def validate(changes):
    """Whitelist + bounds. Returns (clean, rejected_notes)."""
    clean, notes = {}, []
    for k, v in (changes or {}).items():
        if k in config.BOUNDS:
            lo, hi = config.BOUNDS[k]
            try:
                x = float(v)
            except Exception:
                notes.append("%s: not a number" % k); continue
            if k in ("max_hold_days", "max_open_positions", "max_new_trades_per_day"):
                x = int(x)
            if not lo <= x <= hi:
                notes.append("%s=%s outside allowed range %s-%s" % (k, v, lo, hi)); continue
            clean[k] = x
        elif k in config.BOOL_KEYS:
            clean[k] = bool(v) if isinstance(v, bool) else str(v).lower() in ("true", "yes", "1")
        elif k in config.LIST_KEYS:
            vals = v if isinstance(v, list) else [v]
            vals = [re.sub(r"[^A-Za-z0-9 \-/&]", "", str(x)).strip()[:40] for x in vals]
            clean[k] = [x.upper() if k == "blocked_tickers" else x for x in vals if x]
        elif k in config.TEXT_KEYS:
            clean[k] = str(v)[:config.TEXT_KEYS[k]]
        else:
            notes.append("%s: not an allowed setting" % k)
    return clean, notes


def apply(state, clean):
    """Apply validated changes. Returns extra human-readable effects."""
    clean, fx = dict(clean), []
    if clean.pop("flatten_now", False):
        state["flatten_pending"] = True
        clean["paused"] = True
        fx.append("All open positions will be sold at the next market-open run, and new trading stays paused until you tell me to resume.")
    ov = state["overrides"]
    for k, v in clean.items():
        if k in config.LIST_KEYS:
            ov[k] = sorted(set(ov.get(k, config.DEFAULTS[k])) | set(v))
        else:
            ov[k] = v
    return fx


REPLY_PREFIX = "[Anchorline pilot] "


def _is_automatic(m):
    subj = m["subject"].lower()
    return (m.get("auto", "").strip() not in ("", "no") and any(x in m.get("auto", "") for x in ("auto", "bulk", "junk", "list"))) \
        or subj.startswith(REPLY_PREFIX.lower()) or subj.startswith(("anchorline pilot:", "[test to self]")) or "out of office" in subj or "automatic reply" in subj or "delivery status" in subj


def _rules_line(cfg):
    return ("Rules now in force: max %.0f%% per stock, sell within %d trading days, stop-loss %.1f%%, take-profit +%.1f%%, "
            "cash reserve %.0f%%, daily loss limit %.1f%%, min confidence %.2f, trading %s%s." % (
                cfg["max_position_pct"] * 100, cfg["max_hold_days"], cfg["stop_loss_pct"] * 100, cfg["take_profit_pct"] * 100,
                cfg["cash_reserve_pct"] * 100, cfg["daily_loss_limit_pct"] * 100, cfg["min_confidence"],
                "PAUSED" if cfg["paused"] else "active",
                ("; blocked stocks: " + ", ".join(cfg["blocked_tickers"])) if cfg["blocked_tickers"] else ""))


def reply(state, m, cfg, headline, lines):
    """Acknowledge an authorised sender by email. Loop-safe: automatic mail is never answered, max 12/day."""
    if _is_automatic(m):
        return
    day = st.iso()[:10]
    n = state.setdefault("replies", {})
    if n.get(day, 0) >= 12:
        return
    body = headline + "\n\n" + "\n".join("- " + l for l in lines if l) + "\n\n" + _rules_line(cfg) + \
        "\n\nThis is an automatic reply from the Anchorline pilot system. Every change is also logged on the dashboard and in the next daily report."
    try:
        mailer.send(REPLY_PREFIX + "Re: " + m["subject"][:100], body, to=m["from"])
        n[day] = n.get(day, 0) + 1
    except Exception:
        pass


def process(state, cfg, today):
    """Read inbox; returns list of human-readable events for the next report."""
    events, ignored, bounces = [], 0, 0
    if not mailer.configured():
        return ["Inbox not checked: mail credentials not configured."]
    try:
        msgs = mailer.fetch_recent(4, authorised())
    except Exception as e:
        return ["Inbox check failed: %s" % str(e)[:100]]
    for m in sorted(msgs, key=lambda x: x["date"]):
        if m["id"] in state["seen_mail"]:
            continue
        state["seen_mail"].append(m["id"])
        state["seen_mail"] = state["seen_mail"][-500:]
        own = os.environ.get("MAIL_ADDRESS", "").lower()
        if m["from"] == own and own not in authorised():
            continue
        if m["from"].startswith(("mailer-daemon@", "postmaster@")) and re.search(r"delivery status|undeliver|failure|returned|not delivered", m["subject"], re.I):
            bounces += 1
            continue
        if not sender_ok(m):
            ignored += 1     # never record other senders' addresses or subjects (privacy): count only
            continue
        entry = {"at": st.iso(), "from": m["from"], "subject": m["subject"][:120]}
        try:
            parsed, usd, tin, tout = brain.parse_mail(m["subject"], m["body"], cfg)
            st.add_cost(state, today, usd, tin, tout, cfg["infra_cost_per_day_usd"])
        except Exception as e:
            entry["result"] = "parse error: %s" % str(e)[:80]
            events.append("Could not parse email '%s' (%s); no change made." % (m["subject"][:60], str(e)[:60]))
            state["mail_log"].append(entry)
            state["seen_mail"].remove(m["id"])     # retry next cycle instead of silently dropping an instruction
            continue
        if not parsed.get("is_rule_change"):
            entry["result"] = "no rule change: " + str(parsed.get("summary", ""))[:160]
            events.append("Email '%s' received, not a rule change (%s)." % (m["subject"][:60], parsed.get("summary", "")))
            reply(state, m, cfg, "Thanks - I read your email, but it does not look like a change to the pilot's conditions, so I changed nothing.",
                  ["What I understood: " + str(parsed.get("summary", ""))[:200],
                   "To change a rule, say it directly, e.g. 'cap each stock at 5%', 'sell within 2 days', 'pause trading' or 'stop trading TSLA'."])
        else:
            clean, notes = validate(parsed.get("changes"))
            if clean:
                fx = apply(state, clean)
                cfg.update(config.effective(state))
                state["rule_log"].append({"at": st.iso(), "subject": m["subject"][:120], "applied": clean, "rejected": notes,
                                          "summary": parsed.get("summary", "")})
                entry["result"] = "applied %s" % clean
                events.append("RULE CHANGE applied from '%s': %s%s" % (
                    m["subject"][:60], clean, ("; not applied: " + "; ".join(notes)) if notes else ""))
                reply(state, m, cfg, "Understood and applied. I will follow this from now on.",
                      ["Applied: " + ", ".join("%s = %s" % kv for kv in clean.items())] + fx +
                      [("Not applied: " + "; ".join(notes)) if notes else "", ("Needs clarifying: " + parsed["unclear"]) if parsed.get("unclear") else ""])
            else:
                entry["result"] = "nothing applicable. %s %s" % (parsed.get("unclear", ""), notes)
                events.append("Email '%s' looked like a rule change but nothing could be applied (%s %s). Please clarify." % (
                    m["subject"][:60], parsed.get("unclear", ""), "; ".join(notes)))
                reply(state, m, cfg, "I could not apply that change, so nothing was changed.",
                      ["Why: " + ("; ".join(notes) or parsed.get("unclear") or "it was not specific enough"),
                       "Please resend with a clear value inside the allowed range (e.g. max per stock 1-20%, hold 1-5 days)."])
            if parsed.get("unclear"):
                events.append("Unclear part of '%s': %s" % (m["subject"][:60], parsed["unclear"]))
        state["mail_log"].append(entry)
    if bounces:
        events.append("DELIVERY FAILURE: the mail server reported %d bounced message(s). A report may not have reached its recipient." % bounces)
        state["mail_alert"] = "%d bounced message(s) reported by the mail server" % bounces
    if ignored:
        state["ignored_mail_total"] = state.get("ignored_mail_total", 0) + ignored
        events.append("%d other email(s) ignored (not from the authorised sender; contents not stored)." % ignored)
    return events
