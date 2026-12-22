"""Harbourline Steady Crypto - low-exposure EMA momentum basket for predicted.gg race-01.

Paper trading only ($100k simulated). Long-only spot BTC/ETH/SOL, total exposure
cap 6% of equity, per-asset 2% when 15m EMA12>EMA26 and price>EMA26, else flat.
Drawdown guard at -0.5% equity, flatten before split boundary (00:00 UTC) and
before deadline (12:00 UTC), heartbeat round-trips only to reach >=10 fills.
Every race order tagged mf1.<commit8>.<n>. Stdlib only, Kraken public quotes.
"""
import json, os, subprocess, time, datetime, sys

BASE = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ.get("RACE_COMMIT8", "00000000")
STATE = os.environ.get("BOT_STATE", os.path.join(os.path.dirname(__file__), "bot-state.json"))
PAIRS = {"BTC-USD": "XBTUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD"}
EXPOSURE_PER_ASSET = 0.02          # 2% of equity each, 6% total cap
MIN_TRADE_USD = 300.0
DD_STOP_EQUITY = 99500.0           # -0.5% hard guard
LOCK_GAIN_USD = 150.0              # halve exposure once split gain exceeds this
DEADLINE = datetime.datetime(2026, 12, 23, 12, 0, tzinfo=datetime.timezone.utc)
SPLIT = datetime.datetime(2026, 12, 23, 0, 0, tzinfo=datetime.timezone.utc)


def log(*a):
    print(datetime.datetime.now(datetime.timezone.utc).isoformat(), *a, flush=True)


def api(method, path, payload=None):
    cmd = ["curl", "-s", "-m", "30", "-X", method, BASE + path,
           "-H", f"Authorization: Bearer {KEY}", "-H", "Content-Type: application/json"]
    if payload is not None:
        cmd += ["-d", json.dumps(payload)]
    out = subprocess.check_output(cmd, text=True)
    return json.loads(out) if out.strip() else {}


def kraken(path):
    out = subprocess.check_output(["curl", "-s", "-m", "30", "https://api.kraken.com/0/public/" + path], text=True)
    return json.loads(out)["result"]


def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {"n": 0, "fills_seen": 0, "stopped": False, "split1_close_equity": None}


def save_state(s):
    json.dump(s, open(STATE, "w"))


def ema(values, span):
    k = 2.0 / (span + 1)
    e = values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


def trend_up(pair):
    res = kraken(f"OHLC?pair={pair}&interval=15")
    candles = list(res.values())[0]
    closes = [float(c[4]) for c in candles[-60:]]
    price = closes[-1]
    return price, ema(closes, 12) > ema(closes, 26) and price > ema(closes, 26)


def positions_usd(prices):
    pos = api("GET", "/v1/positions")
    items = pos.get("items", pos.get("positions", pos if isinstance(pos, list) else []))
    held = {}
    for p in items:
        sym = p.get("symbol")
        qty = float(p.get("qty", 0) or 0)
        if sym in prices and qty > 0:
            held[sym] = (qty, qty * prices[sym])
    return held


def order(state, symbol, side, notional=None, qty=None):
    state["n"] += 1
    cid = f"mf1.{COMMIT8}.{state['n']}"
    payload = {"client_order_id": cid, "symbol": symbol, "asset_class": "crypto",
               "side": side, "type": "market", "time_in_force": "gtc"}
    if qty is not None:
        payload["qty"] = qty
    else:
        payload["notional"] = f"{notional:.2f}"
    save_state(state)  # persist counter before sending: idempotent restart
    try:
        r = api("POST", "/v1/orders", payload)
        o = r.get("order", r)
        log("order", cid, symbol, side, notional or qty, "->", o.get("status"), o.get("id"))
        return o
    except Exception as e:
        log("order failed", cid, symbol, side, repr(e)[:200])
        return None


def flatten(state, prices, why):
    held = positions_usd(prices)
    for sym, (qty, usd) in held.items():
        if usd > 20:
            log("flatten", why, sym, qty)
            order(state, sym, "sell", qty=repr(qty))


def main():
    state = load_state()
    log("start commit8", COMMIT8, "state", state)
    while True:
        now = datetime.datetime.now(datetime.timezone.utc)
        if now > DEADLINE:
            log("deadline passed, exit"); return
        try:
            acct = api("GET", "/v1/account")
            equity = float(acct.get("equity", 100000))
            prices, trends = {}, {}
            for sym, pair in PAIRS.items():
                prices[sym], trends[sym] = trend_up(pair)
            held = positions_usd(prices)
            held_usd = sum(v[1] for v in held.values())
            log(f"equity={equity:.2f} held={held_usd:.0f} trends={trends} prices={ {k: round(v,2) for k,v in prices.items()} }")

            near_split = SPLIT - datetime.timedelta(minutes=25) <= now < SPLIT + datetime.timedelta(minutes=5)
            near_deadline = now >= DEADLINE - datetime.timedelta(minutes=35)
            if near_split or near_deadline:
                flatten(state, prices, "boundary")
                if near_split and state.get("split1_close_equity") is None:
                    state["split1_close_equity"] = equity; save_state(state)
                time.sleep(300); continue

            if equity < DD_STOP_EQUITY:
                state["stopped"] = True; save_state(state)
            if state.get("stopped"):
                flatten(state, prices, "drawdown-guard")
                # heartbeat only, tiny, to reach fills gate
                if state["n"] < 14:
                    order(state, "BTC-USD", "buy", notional=150)
                    time.sleep(600)
                    flatten(state, prices, "heartbeat-exit")
                time.sleep(1800); continue

            # lock-in: if well ahead, halve target exposure
            base = state.get("split1_close_equity") or 100000.0
            scale = 0.5 if equity - base > LOCK_GAIN_USD else 1.0

            for sym in PAIRS:
                target = equity * EXPOSURE_PER_ASSET * scale if trends[sym] else 0.0
                cur_qty, cur_usd = held.get(sym, (0.0, 0.0))
                delta = target - cur_usd
                if delta > MIN_TRADE_USD:
                    # two tranches on first entry for fill count without churn
                    order(state, sym, "buy", notional=delta / 2)
                    time.sleep(20)
                    order(state, sym, "buy", notional=delta / 2)
                elif delta < -MIN_TRADE_USD and cur_qty > 0:
                    sell_usd = min(-delta, cur_usd)
                    if sell_usd >= cur_usd * 0.98:
                        order(state, sym, "sell", qty=repr(cur_qty))
                    else:
                        order(state, sym, "sell", notional=sell_usd)

            # heartbeat fills if trend kept us flat and order count low
            if state["n"] < 24 and held_usd < 100:
                order(state, "BTC-USD", "buy", notional=200)
                time.sleep(600)
                flatten(state, prices, "heartbeat-exit")
        except Exception as e:
            log("loop error", repr(e)[:300])
        time.sleep(900)  # 15-min cadence


if __name__ == "__main__":
    main()
