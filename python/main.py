#!/usr/bin/env python3
"""Kestrel Crypto Steady - conservative trend bot for predicted-crypto-week-02.

Design for MPPM(gamma=10): steady small gains beat heroic swings, and a
single bad day is punished far more than a good day is rewarded. So this
bot trades five liquid perpetuals (BTC/ETH/SOL/XRP/LTC) with a multi-
horizon trend score, inverse-volatility sizing, a modest gross cap that
scales with signal conviction, slow rebalancing with a wide deadband to
keep fees and funding drag low, and staged drawdown guards that halve
exposure first and flatten only on a deeper breach. It flattens well
before the race deadline so the final split is not hostage to a last
minute move. Every race order is tagged mf1.<commit8>.<n> with a
persistent counter.

Environment (never commit keys):
  CT_API_KEY     predicted.gg agent API key
  RACE_COMMIT8   first 8 hex chars of the submitted commit SHA
  STATE_PATH     persistent state json (counter, peak, halt)
  ONCE=1         run one step and exit (the daemon loops externally)
"""
import json
import math
import os
import subprocess
import time
import urllib.request

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
DEADLINE_EPOCH = 1799099640  # 2027-01-04T21:54:00Z race end
FLATTEN_LEAD_SEC = 45 * 60
REBALANCE_SEC = 8 * 3600
GROSS_BASE = 0.38
CAP_PER_SYMBOL = 0.20
SCORE_THRESHOLD = 0.12
DEADBAND_FRAC = 0.012
MAX_ORDER_NOTIONAL = 18000.0
UNIVERSE = {
    "BTC-PERP.HYPERLIQUID": ("XBTUSD", 0.00001),
    "ETH-PERP.HYPERLIQUID": ("ETHUSD", 0.0001),
    "SOL-PERP.HYPERLIQUID": ("SOLUSD", 0.01),
    "XRP-PERP.HYPERLIQUID": ("XRPUSD", 1.0),
    "LTC-PERP.HYPERLIQUID": ("LTCUSD", 0.01),
}


def http_json(method, url, key=None, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    cmd = ["curl", "-s", "--max-time", "30", "-X", method,
           "-H", "User-Agent: Mozilla/5.0",
           "-H", "Content-Type: application/json", "-w", "\n%{http_code}"]
    if key:
        cmd += ["-H", "Authorization: Bearer " + key]
    if data:
        cmd += ["-d", data.decode()]
    cmd.append(url)
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    body, _, code = out.rpartition("\n")
    try:
        return int(code), json.loads(body) if body.strip() else {}
    except ValueError:
        return int(code or 0), {"raw": body[:300]}


def kraken_closes(pair):
    code, doc = http_json(
        "GET", f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=60")
    result = doc.get("result", {})
    for name, rows in result.items():
        if name != "last" and rows:
            return [float(r[4]) for r in rows]
    return []


def ema_last(xs, span):
    a = 2.0 / (span + 1)
    v = xs[0]
    for x in xs[1:]:
        v = a * x + (1 - a) * v
    return v


def trend_score(closes):
    if len(closes) < 100:
        return 0.0, 0.02
    fast = ema_last(closes, 20)
    slow = ema_last(closes, 72)
    ret24 = closes[-1] / closes[-25] - 1
    ret72 = closes[-1] / closes[-73] - 1
    score = (0.45 * math.tanh((fast / slow - 1) / 0.01)
             + 0.35 * math.tanh(ret24 / 0.03)
             + 0.20 * math.tanh(ret72 / 0.06))
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 48, len(closes))]
    mean = sum(rets) / len(rets)
    vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets)) * math.sqrt(24)
    return score, max(vol, 0.008)


def load_state(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {"counter": 0, "peak": 100000.0, "last_rebalance": 0,
                "halt_until": 0, "day": "", "day_start_equity": 100000.0,
                "orders_sent": 0}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, path)


def position_notional(item, price):
    for field in ("market_value", "notional", "value_usd", "position_value"):
        v = item.get(field)
        if v not in (None, ""):
            return float(v)
    qty = float(item.get("qty") or item.get("quantity") or 0.0)
    ref = float(item.get("mark_price") or item.get("current_price")
                or item.get("avg_entry_price") or item.get("entry_price") or price or 0.0)
    return qty * ref


def main():
    key = os.environ.get("CT_API_KEY", "").strip()
    commit8 = os.environ.get("RACE_COMMIT8", "").strip()
    state_path = os.environ.get("STATE_PATH", "state.json")
    if not key or len(commit8) != 8:
        print(json.dumps({"error": "missing CT_API_KEY or RACE_COMMIT8"}))
        return 0
    state = load_state(state_path)
    now = int(time.time())
    code, account = http_json("GET", API + "/v1/account", key)
    if code != 200:
        print(json.dumps({"error": "account", "code": code}))
        return 0
    equity = float(account.get("equity") or 0.0)
    code, pos_doc = http_json("GET", API + "/v1/positions", key)
    positions = {}
    for item in pos_doc.get("items", []) if isinstance(pos_doc, dict) else []:
        positions[str(item.get("symbol"))] = item

    today = time.strftime("%Y-%m-%d", time.gmtime(now))
    if state.get("day") != today:
        state["day"] = today
        state["day_start_equity"] = equity
    state["peak"] = max(float(state.get("peak", equity)), equity)
    drawdown = 1.0 - equity / state["peak"] if state["peak"] > 0 else 0.0
    day_ret = equity / state["day_start_equity"] - 1 if state["day_start_equity"] else 0.0

    flatten = now >= DEADLINE_EPOCH - FLATTEN_LEAD_SEC
    scale = 1.0
    if drawdown > 0.018 and not flatten:
        state["halt_until"] = now + 12 * 3600
        state["peak"] = equity
        flatten = True
    elif drawdown > 0.010:
        scale = 0.5
    if day_ret < -0.006:
        scale = min(scale, 0.5)
    if now < int(state.get("halt_until", 0)):
        flatten = True
    # hard floor: down 3% on the week, stop digging entirely
    if equity < 97000:
        flatten = True
        state["halt_until"] = max(int(state.get("halt_until", 0)), now + 24 * 3600)
    # profit lock: a solid week gain gets defended, not gambled back
    if equity > 101500 and drawdown > 0.006:
        scale = min(scale, 0.5)

    due = now - int(state.get("last_rebalance", 0)) >= REBALANCE_SEC
    if not flatten and not due and scale == 1.0:
        save_state(state_path, state)
        print(json.dumps({"ts": now, "equity": round(equity, 2),
                          "dd": round(drawdown, 4), "action": "hold",
                          "positions": sorted(positions)}))
        return 0

    prices, scores, vols = {}, {}, {}
    for symbol, (pair, _inc) in UNIVERSE.items():
        closes = kraken_closes(pair)
        if closes:
            prices[symbol] = closes[-1]
            scores[symbol], vols[symbol] = trend_score(closes)

    targets = {}
    if not flatten and scores:
        active = {s: v for s, v in scores.items() if abs(v) > SCORE_THRESHOLD}
        if active:
            inv = {s: abs(v) / vols[s] for s, v in active.items()}
            total = sum(inv.values())
            conviction = min(1.0, sum(abs(v) for v in active.values()) / len(active))
            gross = GROSS_BASE * scale * (0.45 + 0.55 * conviction)
            for s, v in active.items():
                targets[s] = math.copysign(
                    min(CAP_PER_SYMBOL, gross * inv[s] / total), v) * equity

    # fill assurance: the race needs >=10 window fills; late in the week
    # with too few orders sent, tighten the deadband (still signal-led)
    deadband = max(900.0, DEADBAND_FRAC * equity)
    if state.get("orders_sent", 0) < 12 and now > DEADLINE_EPOCH - 3 * 86400:
        deadband = max(400.0, 0.004 * equity)

    sent = []
    for symbol, (_pair, increment) in UNIVERSE.items():
        price = prices.get(symbol, 0.0)
        current = position_notional(positions[symbol], price) if symbol in positions else 0.0
        delta = targets.get(symbol, 0.0) - current
        if flatten and abs(current) < 50:
            continue
        if not flatten and abs(delta) <= deadband:
            continue
        if price <= 0:
            continue
        remaining = delta
        while abs(remaining) > 50:
            chunk = math.copysign(min(abs(remaining), MAX_ORDER_NOTIONAL), remaining)
            qty = abs(chunk) / price
            qty = math.floor(qty / increment) * increment
            if qty <= 0:
                break
            state["counter"] = int(state.get("counter", 0)) + 1
            tag = f"mf1.{commit8}.{state['counter']}"
            order = {"client_order_id": tag, "symbol": symbol,
                     "asset_class": "crypto",
                     "side": "buy" if chunk > 0 else "sell",
                     "type": "market", "qty": f"{qty:.8f}".rstrip("0").rstrip("."),
                     "time_in_force": "gtc"}
            save_state(state_path, state)
            code, resp = http_json("POST", API + "/v1/orders", key, order)
            state["orders_sent"] = int(state.get("orders_sent", 0)) + 1
            sent.append({"symbol": symbol, "side": order["side"],
                         "notional": round(chunk), "code": code,
                         "status": resp.get("status") if isinstance(resp, dict) else None})
            if code not in (200, 201):
                sent[-1]["error"] = str(resp)[:160]
                break
            remaining -= chunk
            if abs(remaining) <= deadband and not flatten:
                break
    if due or flatten:
        state["last_rebalance"] = now
    save_state(state_path, state)
    print(json.dumps({"ts": now, "equity": round(equity, 2),
                      "dd": round(drawdown, 4), "scale": scale,
                      "flatten": flatten,
                      "scores": {s: round(v, 3) for s, v in scores.items()},
                      "targets": {s: round(v) for s, v in targets.items()},
                      "sent": sent, "counter": state["counter"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
