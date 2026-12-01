# Round 2 measurements

Run `python3 report_sim.py` from this repository to rebuild this report. The script launches the actual main.ts through Node type stripping and the unchanged SDK. It does not invoke grade-local.

Scales: price 10^5, quantity 10^8, quote 10^6, read from the kit manifest. Fill arithmetic uses integers, fees of 4 bps, slippage of 2 bps, fee-adjusted buy impact, next-open execution, decision-time minimum notionals, and close-depth final liquidation. Trade counts exclude forced liquidation, matching the engine contract. Fees and drawdown include it.

| Run | Net PnL ($) | Trades | Max DD | Fees ($) |
|---|---:|---:|---:|---:|
| Broken-gain reconstruction | +20.783239 | 18 | 2.9766% | 1.448609 |
| Fixed Python sim | +19.624918 | 74 | 2.9318% | 4.808834 |
| Actual main.ts / SDK protocol replay | +19.624918 | 74 | 2.9318% | 4.808834 |

Cross-check: every order on all 1,440 bars matched, including identifiers and amounts; the two runs produced identical metrics, fills and rejection lists. Additional checks matched with 60 warm-up bars and on a fresh last-240-bar account. The broken-gain reconstruction reproduces the parent’s official 18 trades and rounded +$20.78. The fixed official grade has not been run here; the parent must confirm it.

## Trade density

| Dev bars (zero-based, end exclusive) | Fills with state carried over |
|---|---:|
| [0, 240) | 8 |
| [240, 480) | 0 |
| [480, 720) | 0 |
| [720, 960) | 0 |
| [960, 1200) | 32 |
| [1200, 1440) | 34 |

Fresh account on the last 240 bars: 36 fills, $+5.197117 net PnL (including its initial history-building period). The carried-state last block has 34 strategy fills; forced liquidation is excluded.

## Fresh slices

Each slice starts from $1,000 cash with empty strategy history and liquidates at its end. These are independent restarts, so their PnLs do not sum to the continuous full-dev result.

| Slice | Net PnL ($) | Trades | Max DD | Fees ($) |
|---|---:|---:|---:|---:|
| first720 | -9.140506 | 8 | 2.9318% | 0.836511 |
| last720 | +18.009559 | 72 | 0.6162% | 4.688163 |
| block1 [0,360) | -10.741675 | 8 | 2.0050% | 0.835870 |
| block2 [360,720) | +0.357365 | 16 | 2.0508% | 1.320411 |
| block3 [720,1080) | +9.758099 | 24 | 0.6162% | 1.444199 |
| block4 [1080,1440) | +5.487266 | 36 | 0.5285% | 2.522711 |

## One-at-a-time parameter plateau

All other parameters stay at the shipped defaults: drop 30 bps, target 35 bps, hold 999 bars, slice $150, lookback 60 bars, maximum 6 tranches. Thresholds use integer bps, just as main.ts does. The exact ±25% hold thresholds (749.25 and 1248.75) first trigger at integer ages 750 and 1249. Every row executes the current fixed simulation code.

| Parameter / value | Net PnL ($) | Trades | Max DD | Fees ($) | Last 240 fills |
|---|---:|---:|---:|---:|---:|
| drop 22.5 | +14.122372 | 68 | 2.9760% | 4.446557 | 36 |
| drop 30 | +19.624918 | 74 | 2.9318% | 4.808834 | 34 |
| drop 37.5 | +20.182729 | 71 | 2.8391% | 4.448984 | 23 |
| target 26.25 | +19.852461 | 92 | 2.8415% | 5.889143 | 36 |
| target 35 | +19.624918 | 74 | 2.9318% | 4.808834 | 34 |
| target 43.75 | +19.272610 | 64 | 2.9766% | 4.208569 | 30 |
| hold 750 | +14.253904 | 86 | 2.9318% | 5.526830 | 34 |
| hold 999 | +19.624918 | 74 | 2.9318% | 4.808834 | 34 |
| hold 1249 | +19.624918 | 74 | 2.9318% | 4.808834 | 34 |
| slice 112.5 USD | +15.190369 | 74 | 2.2007% | 3.606817 | 34 |
| slice 150 USD | +19.624918 | 74 | 2.9318% | 4.808834 | 34 |
| slice 187.5 USD | +19.133660 | 63 | 3.0457% | 5.108693 | 28 |

## Assessment

The fixed full-dev simulation clears the positive-PnL dev gate. Three of four independent 360-bar slices are positive, but the first half loses money. All requested one-at-a-time ±25% variations remain profitable on full dev.

The last-240 check clears 20 trades with margin (34 carried-state fills, 36 from cash), so 20 fills is plausible in a similar market. It is not a robust race-density guarantee: three earlier 240-bar blocks had zero fills because all six FIFO tranches were trapped below target. No claim of reliable guardrail compliance or prize eligibility follows from this sample. Shortening the hold to 12–90 bars at targets 20/26/35 bps raised turnover but every tested combination lost money on full dev; the shipped parameters are retained.

Round-1 offline PnL, slices and plateau are superseded by this report. No grade-local or commit was attempted. The SDK was not modified.
