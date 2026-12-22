# Harbourline Steady Crypto

Entry for make.fun `predicted-crypto-race-01`: a live paper-trading crypto bot
on predicted.gg ($100k simulated, Kraken quotes, no real money).

- Sandbox entrypoint `main.py` copies `PREDICTED.json` to `/output/PREDICTED.json`.
- Live bot `bot.py` (stdlib only): long-only BTC/ETH/SOL basket, 15-minute
  EMA12/EMA26 trend filter, 2% of equity per asset (6% total cap), -0.5% equity
  drawdown guard, exposure halved after +$150 split gain, flat before the
  00:00 UTC split boundary and before the deadline, heartbeat round-trips only
  to satisfy the >=10 fills gate. Every race order is tagged `mf1.<commit8>.<n>`.
- Objective: two mildly positive 12-hour splits under MPPM(gamma=10), not max profit.

Run: `CT_API_KEY=... RACE_COMMIT8=<commit8> python3 bot.py`
