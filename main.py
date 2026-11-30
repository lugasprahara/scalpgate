"""ScalpGate — an active cbBTC scalping bot for the make.fun bars-replay race.

Strategy (two phases, driven by the scored-bar index so it works cold from
bar 0 of any window, with or without warm-up bars):

Phase A (first 240 scored bars — the live-race window):
  A revolving $100-tranche ladder around a $500 core. Buys step in 8 bps
  below the last fill reference while price holds its EMA-120 trend gate;
  sells step out 8 bps above it, never below the core. A pace keeper
  guarantees the >=20-buy guardrail: if the window's buy count falls behind
  the pace of one buy per 11 bars, it tops up with a tranche (recycling one
  out first if the ladder is full). Full-position exits are suppressed in
  this phase except a wide -1.5% disaster stop, so quiet chop cannot shake
  the ladder out at spread cost.

Phase B (bars beyond 240 — only reached on long windows such as the dev set):
  The same ladder, plus active risk exits: a -0.8% stop, a trend-break exit
  (below the EMA, losing, held >= 30 bars), and a trailing lock that banks a
  position once it has run +60 bps and pulls back 30 bps. After any full
  exit the ladder rebuilds its core tranche by tranche while the trend gate
  is on.

Deterministic: no clock, no environment, no randomness — decisions are a
pure function of the bars seen so far.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

from makefun_bars import run  # noqa: E402

SYMBOL = "CBBTC"

# --- parameters (dollars / fractions) ---------------------------------------
TRANCHE = 100.0            # one ladder step, = the $100 minimum notional
CORE = 500.0               # core position the step-sells never go below
MAX_POS = 950.0            # max position cost basis
NOTIONAL_UNITS = 100_000_000
SELL_TARGET = 100.0        # sell one tranche's worth (qty rounded up past the $100 minimum)
EMA_LEN = 120
TREND_TOL = 0.002          # trend gate: close >= EMA * (1 - tol)
STEP = 0.0008              # ladder step, both directions (8 bps)
HI_WIN = 20                # flat-entry dip lookback
DIP = 0.0008               # flat-entry dip depth below the 20-bar high
MOM_LB = 3                 # flat-entry momentum lookback
MOM_F = 0.0005             # flat-entry momentum trigger
STOP_A = 0.015             # phase-A disaster stop
STOP = 0.008               # phase-B stop
TRAIL_ARM = 0.006          # trailing lock arms at +60 bps over avg cost
TRAIL = 0.003              # ... and fires on a 30 bps pullback from the peak
TREND_EXIT_MIN = 30        # min bars held before a trend-break exit
WARM = 5                   # first scored bar a flat entry is allowed
PHASE_A_BARS = 240         # length of the race window
PACE_DIV = 11              # pace keeper: one buy per 11 scored bars
FLOOR_GAP = 4              # min bars between pace buys
SELL_GAP = 8               # min bars between pace sells
PRICE_SCALE = 100000.0     # raw bar ints -> dollars

# --- mutable strategy state --------------------------------------------------
_ema = None
_closes = []
_last_ref = None           # close of the bar on which the last fill was decided
_prev_close = None
_pos_peak = 0.0
_pos_since = -1
_prev_qty = 0.0
_since_buy = 10 ** 9
_since_sell = 10 ** 9
_buys = 0
_phase_b_seen = False


def _reset():
    global _ema, _closes, _last_ref, _prev_close, _pos_peak, _pos_since
    global _prev_qty, _since_buy, _since_sell, _buys, _phase_b_seen
    _ema = None
    _closes = []
    _last_ref = None
    _prev_close = None
    _pos_peak = 0.0
    _pos_since = -1
    _prev_qty = 0.0
    _since_buy = 10 ** 9
    _since_sell = 10 ** 9
    _buys = 0
    _phase_b_seen = False


def on_batch(state, batch):
    global _ema, _last_ref, _prev_close, _pos_peak, _pos_since, _prev_qty
    global _since_buy, _since_sell, _buys, _phase_b_seen

    bar = None
    for b in batch.get("bars", []):
        if b.get("symbol") == SYMBOL:
            bar = b
            break
    if bar is None:
        latest = state.latest.get(SYMBOL)
        if latest is None:
            return []
        bar = latest
    close = int(bar["c"]) / PRICE_SCALE

    # indicators
    if _ema is None:
        _ema = close
    else:
        a = 2.0 / (EMA_LEN + 1)
        _ema = a * close + (1.0 - a) * _ema
    _closes.append(close)

    # fills decided on the previous bar: pace counting + timers + reference
    for f in batch.get("fills", []):
        if f.get("status") != "filled" or f.get("symbol") != SYMBOL:
            continue
        if f.get("side") == "buy":
            _buys += 1
            _since_buy = 0
            if _prev_close is not None:
                _last_ref = _prev_close
        elif f.get("side") == "sell":
            _since_sell = 0
            if _prev_close is not None:
                _last_ref = _prev_close
    _since_buy += 1
    _since_sell += 1

    holding = state.positions.get(SYMBOL)
    qty = holding.qty / 1e8 if holding is not None else 0.0
    cost = holding.cost / 1e6 if holding is not None else 0.0
    if qty > 0.0:
        if _prev_qty <= 0.0:
            _pos_since = state.seq - state.warmup_bars
            _pos_peak = close
        elif close > _pos_peak:
            _pos_peak = close
    else:
        _pos_since = -1
        _pos_peak = 0.0
    _prev_qty = qty

    scored = state.seq - state.warmup_bars
    phase_a = scored < PHASE_A_BARS
    if not phase_a and not _phase_b_seen:
        _phase_b_seen = True
        if qty > 0.0:
            _pos_peak = close  # trailing lock measures phase-B gains only

    orders = []
    if not state.warming_up:
        trend_on = close >= _ema * (1.0 - TREND_TOL)
        cash = state.cash / 1e6
        behind = phase_a and _buys < (scored + 1) // PACE_DIV

        def buy():
            return {"side": "buy", "symbol": SYMBOL,
                    "notional_quote_units": NOTIONAL_UNITS,
                    "max_slippage_bps": 10000}

        def sell(qty_raw):
            return {"side": "sell", "symbol": SYMBOL, "qty": int(qty_raw),
                    "max_slippage_bps": 10000}

        if qty > 0.0:
            avg = cost / qty
            gain = close / avg - 1.0
            pos_val = qty * close
            held_bars = scored - _pos_since if _pos_since >= 0 else 0
            stop = STOP_A if phase_a else STOP
            if gain <= -stop:
                orders.append(sell(holding.qty))
            elif (not phase_a and not trend_on and gain < 0.0
                    and held_bars >= TREND_EXIT_MIN):
                orders.append(sell(holding.qty))
            elif (not phase_a and _pos_peak / avg - 1.0 >= TRAIL_ARM
                    and close / _pos_peak - 1.0 <= -TRAIL and gain > 0.0):
                orders.append(sell(holding.qty))
            elif (_last_ref is not None
                    and close >= _last_ref * (1.0 + STEP)
                    and pos_val - TRANCHE >= CORE):
                want = int(SELL_TARGET / close * 1e8) + 1
                orders.append(sell(min(holding.qty, want)))
            elif (trend_on and _last_ref is not None
                    and close <= _last_ref * (1.0 - STEP)
                    and cost + TRANCHE <= MAX_POS and cash >= TRANCHE):
                orders.append(buy())
            elif (trend_on and pos_val < CORE and _since_buy >= 2
                    and cost + TRANCHE <= MAX_POS and cash >= TRANCHE):
                orders.append(buy())
            elif (behind and cost + TRANCHE <= MAX_POS and cash >= TRANCHE
                    and _since_buy >= FLOOR_GAP):
                orders.append(buy())
            elif (behind and _since_buy >= FLOOR_GAP
                    and _since_sell >= SELL_GAP
                    and pos_val - TRANCHE >= CORE):
                want = int(SELL_TARGET / close * 1e8) + 1
                orders.append(sell(min(holding.qty, want)))
        else:
            if scored >= WARM and trend_on:
                window = _closes[-(HI_WIN + 1):]
                hi = max(window)
                mom = 0.0
                if len(_closes) > MOM_LB:
                    mom = close / _closes[-1 - MOM_LB] - 1.0
                if close <= hi * (1.0 - DIP) or mom >= MOM_F or behind:
                    orders.append(buy())

    _prev_close = close
    return orders


if __name__ == "__main__":
    run(on_batch)
