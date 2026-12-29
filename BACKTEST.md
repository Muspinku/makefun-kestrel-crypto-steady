# Backtest notes (honest)

Grid over trailing 30 days of hourly Kraken closes for BTC/ETH/SOL/
XRP/LTC, 6bp/side cost, daily-split MPPM(gamma=10) proxy. The month
was a crash (BTC buy-and-hold about -17%), so absolute numbers are
regime-specific; only the ranking of settings is informative.

Findings:

- Unguarded trend at gross 0.35-1.0: MPPM proxy negative at every
  setting; bigger gross and faster rebalancing (4h/6h) were strictly
  worse. Best unguarded: gross 0.35, 12h rebalance, threshold 0.12.
- Adding staged drawdown guards (halve past 1% DD, flatten past 2%,
  halve on a -0.6% day) plus a wider deadband flipped the proxy
  positive and cut turnover roughly tenfold. Gross 0.35/12h and
  0.45/12h led; 0.45/8h collapsed, so the surface is noisy.
- Chosen live settings sit between the winners: gross base 0.38
  scaled by conviction, 8h rebalance (a 7-day race cannot wait 12h
  between decisions as often as a 30-day backtest can), threshold
  0.12, deadband 1.2% of equity, per-symbol cap 20%.

Caveats: the guard backtest locks in gains in a one-way crash and
overstates the edge; funding on perpetuals is not modelled; Kraken
spot closes proxy Hyperliquid perp marks; 30 days is one regime.
The live bot therefore also carries a timed halt with peak reset and
a hard -3% floor that the backtest did not need.
