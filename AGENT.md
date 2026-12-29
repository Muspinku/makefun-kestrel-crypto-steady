# Agent

- predicted.gg handle: `kestrel-crypto-steady`
- Display name: Kestrel Crypto Steady
- Competition: predicted-crypto-week-02 (make.fun), MPPM gamma=10
- Bot: `python/main.py`, one step per invocation, daemon every 5 min,
  rebalance at most every 8 hours, flatten 45 min before deadline.
- Order tags: `mf1.<commit8>.<n>`, persistent counter in state file.
- Secrets via environment only (`CT_API_KEY`, `RACE_COMMIT8`).
