#!/usr/bin/env python3
"""python run.py cycle | report | dashboard"""
import os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
envf = os.path.join(ROOT, ".env")
if os.path.exists(envf):
    for line in open(envf):
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            v = v.strip().strip('"').strip("'")
            if k == "MAIL_APP_PASSWORD":
                v = v.replace(" ", "")
            os.environ.setdefault(k, v)

from agent import config, state as st, alpaca, news, brain, inbox, engine, report, dashboard, mailer, final


def deps():
    return engine.Deps(fetch_news=news.fetch_all, screen=brain.screen, inbox=inbox.process)


def _alert(state, subject, detail):
    """Tell the operator (the system's own mailbox by default, never the instructors). Max one alert per hour."""
    try:
        last = state.get("last_alert_at")
        if last and (st.utcnow() - st.dt.datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=st.dt.timezone.utc)).total_seconds() < 3600:
            return
        if mailer.configured():
            mailer.send("[ALERT] Anchorline pilot: " + subject, detail, to=os.environ.get("ALERT_TO") or os.environ["MAIL_ADDRESS"])
            state["last_alert_at"] = st.iso()
    except Exception:
        pass


def dt_parse(x):
    return st.dt.datetime.strptime(x, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=st.dt.timezone.utc)


def _send_final(state, now, force=False):
    """Final scorecard email: sent once, after the last session of the pilot closes."""
    if state.get("final_sent") and not force:
        return
    cfg = config.effective(state)
    subj, text, html = final.email(state, cfg)
    print(subj); print(text)
    if mailer.configured():
        mailer.send(subj, text, html)
        state["final_sent"] = st.iso(now)


def main(cmd):
    state = st.load()
    broker = alpaca.Alpaca()
    now = st.utcnow()
    try:
        if cmd == "inbox":
            # Light job between market sessions: read mail, apply rule changes, reply. No trading, no snapshot.
            cfg = config.effective(state)
            ev = inbox.process(state, cfg, now.strftime("%Y-%m-%d"))
            state.setdefault("report_events", []).extend(ev)
            if state.get("mail_alert"):
                _alert(state, "mail delivery problem", state.pop("mail_alert"))
            if ev:
                dashboard.write(state, config.effective(state))
            return
        state["last_started_at"] = st.iso(now)
        if cmd == "cycle":
            sm = engine.run_cycle(state, broker, deps(), now)
            print(sm)
            cfg = config.effective(state)
            if now.strftime("%Y-%m-%d") == cfg["pilot_end"] and now.strftime("%H:%M") >= "21:00":
                _send_final(state, now)
        elif cmd == "final":
            _send_final(state, now, force=True)
        elif cmd in ("report", "report_once"):
            last = state.get("last_report_at")
            if cmd == "report_once" and last and (now - dt_parse(last)).total_seconds() < 20 * 3600:
                print("report already sent in the last 20 hours; skipping")
                return
            cfg = config.effective(state)
            ev = inbox.process(state, cfg, now.strftime("%Y-%m-%d"))
            state.setdefault("report_events", []).extend(ev)
            cfg = config.effective(state)
            acct, pos = broker.account(), broker.positions()
            engine.snapshot(state, now, acct, pos, engine.spy_price(broker))
            subj, text, html = report.build(state, cfg, now)
            print(subj); print(text)
            if mailer.configured():
                mailer.send(subj, text, html)
                report.mark_sent(state, now)
            else:
                print("(mail not configured: report not sent)")
        if state.get("mail_alert"):
            _alert(state, "mail delivery problem", state.pop("mail_alert"))
        state["last_ok_at"] = st.iso()
        state["last_error"] = None
        dashboard.write(state, config.effective(state))
    except Exception as e:
        state["last_error"] = {"at": st.iso(), "msg": "%s: %s" % (type(e).__name__, str(e)[:240])}
        _alert(state, "run failed (%s)" % cmd, state["last_error"]["msg"])
        try:
            dashboard.write(state, config.effective(state))
        except Exception:
            pass
        raise
    finally:
        st.save(state)


def serve(port=8000):
    """Local mode: serve the dashboard and run a cycle every 30 min (report at 13:30 UTC)."""
    import threading, time, http.server, functools
    docs = os.path.join(ROOT, "docs")
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=docs)
    threading.Thread(target=http.server.ThreadingHTTPServer(("0.0.0.0", port), h).serve_forever, daemon=True).start()
    print("Dashboard: http://localhost:%d  (Ctrl+C to stop)" % port, flush=True)
    last = None
    while True:
        now = st.utcnow()
        slot = now.strftime("%Y-%m-%d %H") + (":00" if now.minute < 30 else ":30")
        if slot != last and now.weekday() < 5:
            last = slot
            try:
                main("report" if now.strftime("%H:%M") == "13:30" else "cycle")
            except Exception as e:
                print("cycle error:", e, flush=True)
        time.sleep(20)


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else "cycle"
    serve() if c == "serve" else main(c)
