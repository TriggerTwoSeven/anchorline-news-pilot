"""Rule-change emails. Authorised sender only; LLM extracts, code validates."""
from __future__ import annotations
import os, re
from . import config, brain, mailer, state as st

AUTH_SENDER = lambda: os.environ.get("KARTHIK_ADDRESS", "squad_1@pg27.mesaschool.co").lower()


def sender_ok(m):
    if m["from"] != AUTH_SENDER():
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
    ov = state["overrides"]
    for k, v in clean.items():
        if k in config.LIST_KEYS:
            ov[k] = sorted(set(ov.get(k, config.DEFAULTS[k])) | set(v))
        else:
            ov[k] = v


def process(state, cfg, today):
    """Read inbox; returns list of human-readable events for the next report."""
    events, ignored = [], 0
    if not mailer.configured():
        return ["Inbox not checked: mail credentials not configured."]
    try:
        msgs = mailer.fetch_recent()
    except Exception as e:
        return ["Inbox check failed: %s" % str(e)[:100]]
    for m in sorted(msgs, key=lambda x: x["date"]):
        if m["id"] in state["seen_mail"]:
            continue
        state["seen_mail"].append(m["id"])
        state["seen_mail"] = state["seen_mail"][-500:]
        if m["from"] == os.environ.get("MAIL_ADDRESS", "").lower():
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
            state["mail_log"].append(entry); continue
        if not parsed.get("is_rule_change"):
            entry["result"] = "no rule change: " + str(parsed.get("summary", ""))[:160]
            events.append("Email '%s' received, not a rule change (%s)." % (m["subject"][:60], parsed.get("summary", "")))
        else:
            clean, notes = validate(parsed.get("changes"))
            if clean:
                apply(state, clean)
                state["rule_log"].append({"at": st.iso(), "subject": m["subject"][:120], "applied": clean, "rejected": notes,
                                          "summary": parsed.get("summary", "")})
                entry["result"] = "applied %s" % clean
                events.append("RULE CHANGE applied from '%s': %s%s" % (
                    m["subject"][:60], clean, ("; not applied: " + "; ".join(notes)) if notes else ""))
                cfg.update(state["overrides"])
            else:
                entry["result"] = "nothing applicable. %s %s" % (parsed.get("unclear", ""), notes)
                events.append("Email '%s' looked like a rule change but nothing could be applied (%s %s). Please clarify." % (
                    m["subject"][:60], parsed.get("unclear", ""), "; ".join(notes)))
            if parsed.get("unclear"):
                events.append("Unclear part of '%s': %s" % (m["subject"][:60], parsed["unclear"]))
        state["mail_log"].append(entry)
    if ignored:
        state["ignored_mail_total"] = state.get("ignored_mail_total", 0) + ignored
        events.append("%d other email(s) ignored (not from the authorised sender; contents not stored)." % ignored)
    return events
