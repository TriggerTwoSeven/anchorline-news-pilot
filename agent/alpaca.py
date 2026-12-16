"""Minimal Alpaca client. Hard-refuses anything but the paper endpoint."""
from __future__ import annotations
import os, time, requests

DATA = "https://data.alpaca.markets"


class Alpaca:
    def __init__(self, key=None, secret=None, base=None):
        self.base = (base or os.environ.get("ALPACA_BASE_URL") or "https://paper-api.alpaca.markets").rstrip("/")
        if "paper-api.alpaca.markets" not in self.base:
            raise RuntimeError("Refusing to run: only the Alpaca PAPER endpoint is allowed.")
        self.s = requests.Session()
        self.s.headers.update({
            "APCA-API-KEY-ID": key or os.environ["ALPACA_KEY_ID"],
            "APCA-API-SECRET-KEY": secret or os.environ["ALPACA_SECRET_KEY"],
        })

    def _get(self, url, **params):
        r = self.s.get(url, params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def account(self):
        return self._get(f"{self.base}/v2/account")

    def positions(self):
        return self._get(f"{self.base}/v2/positions")

    def clock(self):
        return self._get(f"{self.base}/v2/clock")

    def calendar(self, start, end):
        return self._get(f"{self.base}/v2/calendar", start=start, end=end)

    def asset(self, sym):
        try:
            return self._get(f"{self.base}/v2/assets/{sym}")
        except requests.HTTPError:
            return None

    def latest_price(self, sym):
        try:
            j = self._get(f"{DATA}/v2/stocks/{sym}/trades/latest")
            return float(j["trade"]["p"])
        except Exception:
            return None

    def snapshot(self, sym):
        """Normalised quote/volume snapshot, or None."""
        try:
            j = self._get(f"{DATA}/v2/stocks/{sym}/snapshot")
            q, t, pd_ = j.get("latestQuote") or {}, j.get("latestTrade") or {}, j.get("prevDailyBar") or {}
            return {"price": float(t["p"]) if t.get("p") else None, "bid": float(q.get("bp") or 0), "ask": float(q.get("ap") or 0),
                    "prev_close": float(pd_.get("c") or 0), "prev_volume": float(pd_.get("v") or 0)}
        except Exception:
            return None

    def submit(self, sym, qty, side):
        r = self.s.post(f"{self.base}/v2/orders", json={
            "symbol": sym, "qty": str(qty), "side": side,
            "type": "market", "time_in_force": "day"}, timeout=30)
        r.raise_for_status()
        return r.json()

    def order(self, oid):
        return self._get(f"{self.base}/v2/orders/{oid}")

    def wait_fill(self, oid, seconds=25):
        end = time.time() + seconds
        o = self.order(oid)
        while time.time() < end and o["status"] not in ("filled", "canceled", "expired", "rejected"):
            time.sleep(2)
            o = self.order(oid)
        return o

    def news(self, start_iso, limit=50, pages=3):
        out, token = [], None
        for _ in range(pages):
            p = dict(start=start_iso, limit=limit, sort="desc", exclude_contentless="true")
            if token:
                p["page_token"] = token
            j = self._get(f"{DATA}/v1beta1/news", **p)
            out += j.get("news", [])
            token = j.get("next_page_token")
            if not token:
                break
        return out
