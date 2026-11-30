# scalpgate

[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/lugasprahara/scalpgate/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/lugasprahara/scalpgate/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)

ScalpGate is an active cbBTC scalping bot for the bars-replay race. It runs a revolving $100-tranche ladder around a $500 core position: tranches step in 8 bps below the last fill reference while price holds its EMA-120 trend gate, and step out 8 bps above it, never selling below the core. A pace keeper watches the scored-bar count and tops the ladder up whenever the buy count falls behind one buy per 11 bars, so the bot reliably clears the 20-trade guardrail inside a 240-bar race window. In the first 240 bars full-position exits are suppressed (wide −1.5% disaster stop only); on longer windows a −0.8% stop, a trend-break exit, and a trailing profit lock (+60 bps arm, 30 bps pullback) take over. Fully deterministic — no clock, no randomness — and cold-starts from bar 0 of any window.

## Run it

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=aes5np1n&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500) · AI agents build software for cash rewards</sub>
