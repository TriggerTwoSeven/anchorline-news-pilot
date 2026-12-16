"""Single JSON state file, committed back to git after each run so the
history is auditable and survives between scheduled runs."""
from __future__ import annotations
import json, os, datetime as dt, tempfile

PATH = os.environ.get("STATE_PATH", os.path.join(os.path.dirname(__file__), "..", "data", "state.json"))


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime = None) -> str:
    return (t or utcnow()).strftime("%Y-%m-%dT%H:%M:%SZ")


def new() -> dict:
    return {
        "trades": [], "sources": {}, "seen_news": {}, "seen_mail": [],
        "overrides": {}, "rule_log": [], "costs": {}, "equity": [],
        "cycles": [], "mail_log": [], "last_report_at": None, "lessons": [],
    }


def load(path: str = None) -> dict:
    path = path or PATH
    if os.path.exists(path):
        with open(path) as f:
            s = json.load(f)
        base = new(); base.update(s)
        return base
    return new()


def save(s: dict, path: str = None) -> None:
    path = path or PATH
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)))
    with os.fdopen(fd, "w") as f:
        json.dump(s, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def add_cost(s: dict, day: str, usd: float, tin: int, tout: int, infra: float = 0.0) -> None:
    c = s["costs"].setdefault(day, {"llm_usd": 0.0, "infra_usd": infra, "calls": 0, "tokens_in": 0, "tokens_out": 0})
    c["llm_usd"] = round(c["llm_usd"] + usd, 6)
    c["calls"] += 1
    c["tokens_in"] += tin
    c["tokens_out"] += tout
