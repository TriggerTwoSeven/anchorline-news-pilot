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

from agent import config, state as st, alpaca, news, brain, inbox, engine, report, dashboard, mailer


def deps():
    return engine.Deps(fetch_news=news.fetch_all, screen=brain.screen, inbox=inbox.process)


def main(cmd):
    state = st.load()
    broker = alpaca.Alpaca()
    now = st.utcnow()
    try:
        if cmd == "cycle":
            sm = engine.run_cycle(state, broker, deps(), now)
            print(sm)
        elif cmd == "report":
            cfg = config.effective(state)
            ev = inbox.process(state, cfg, now.strftime("%Y-%m-%d"))
            state.setdefault("report_events", []).extend(ev)
            cfg = config.effective(state)
            acct, pos = broker.account(), broker.positions()
            engine.snapshot(state, now, acct, pos)
            subj, text, html = report.build(state, cfg, now)
            print(subj); print(text)
            if mailer.configured():
                mailer.send(subj, text, html)
                report.mark_sent(state, now)
            else:
                print("(mail not configured: report not sent)")
        dashboard.write(state, config.effective(state))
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
