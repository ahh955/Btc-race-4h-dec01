"""Rebuild the round-2 report and check actual main.ts orders over JSONL stdin/stdout."""
from dataclasses import replace
from math import ceil
from pathlib import Path
from sim import DEFAULT, Q, bars, run


def metric_row(label, r, density=False):
    row = f"| {label} | {r['pnl']:+.6f} | {r['trades']} | {100*r['dd']:.4f}% | {r['fees']:.6f} |"
    if density:
        row += f" {sum(e[0] >= 1200 for e in r['events'])} |"
    return row


def main():
    fixed = run()
    actual = run(bot=True)
    assert fixed == actual
    # Confirm history-only warm-up is also handled identically by both implementations.
    assert run(warmup=60) == run(bot=True, warmup=60)
    assert run(data=bars[1200:]) == run(data=bars[1200:], bot=True)
    old = run(broken=True)
    lines = [
        '# Round 2 measurements', '',
        'Run `python3 report_sim.py` from this repository to rebuild this report. '
        'The script launches the actual main.ts through Node type stripping and the unchanged SDK. '
        'It does not invoke grade-local.', '',
        'Scales: price 10^5, quantity 10^8, quote 10^6, read from the kit manifest. '
        'Fill arithmetic uses integers, fees of 4 bps, slippage of 2 bps, fee-adjusted buy impact, '
        'next-open execution, decision-time minimum notionals, and close-depth final liquidation. '
        'Trade counts exclude forced liquidation, matching the engine contract. Fees and drawdown include it.', '',
        '| Run | Net PnL ($) | Trades | Max DD | Fees ($) |',
        '|---|---:|---:|---:|---:|',
        metric_row('Broken-gain reconstruction', old),
        metric_row('Fixed Python sim', fixed),
        metric_row('Actual main.ts / SDK protocol replay', actual), '',
        'Cross-check: every order on all 1,440 bars matched, including identifiers and amounts; '
        'the two runs produced identical metrics, fills and rejection lists. '
        'Additional checks matched with 60 warm-up bars and on a fresh last-240-bar account. '
        'The broken-gain reconstruction reproduces the parent’s official 18 trades and rounded +$20.78. '
        'The fixed official grade has not been run here; the parent must confirm it.', '',
        '## Trade density', '',
        '| Dev bars (zero-based, end exclusive) | Fills with state carried over |',
        '|---|---:|',
    ]
    for lo in range(0,1440,240):
        n=sum(lo <= e[0] < lo+240 for e in fixed['events'])
        lines.append(f'| [{lo}, {lo+240}) | {n} |')
    cold=run(data=bars[1200:])
    lines += ['', f"Fresh account on the last 240 bars: {cold['trades']} fills, "
        f"${cold['pnl']:+.6f} net PnL (including its initial history-building period). "
        'The carried-state last block has 34 strategy fills; forced liquidation is excluded.', '',
        '## Fresh slices', '',
        'Each slice starts from $1,000 cash with empty strategy history and liquidates at its end. '
        'These are independent restarts, so their PnLs do not sum to the continuous full-dev result.', '',
        '| Slice | Net PnL ($) | Trades | Max DD | Fees ($) |',
        '|---|---:|---:|---:|---:|',
    ]
    for name,lo,hi in [('first720',0,720),('last720',720,1440),
                       ('block1 [0,360)',0,360),('block2 [360,720)',360,720),
                       ('block3 [720,1080)',720,1080),('block4 [1080,1440)',1080,1440)]:
        lines.append(metric_row(name,run(data=bars[lo:hi])))
    lines += ['', '## One-at-a-time parameter plateau', '',
        'All other parameters stay at the shipped defaults: drop 30 bps, target 35 bps, '
        'hold 999 bars, slice $150, lookback 60 bars, maximum 6 tranches. '
        'Thresholds use integer bps, just as main.ts does. The exact ±25% hold thresholds '
        '(749.25 and 1248.75) first trigger at integer ages 750 and 1249. '
        'Every row executes the current fixed simulation code.', '',
        '| Parameter / value | Net PnL ($) | Trades | Max DD | Fees ($) | Last 240 fills |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for key,vals in [('drop',[22.5,30,37.5]),('target',[26.25,35,43.75]),
                     ('hold',[ceil(999*.75),999,ceil(999*1.25)]),
                     ('slice',[112_500_000,150_000_000,187_500_000])]:
        for v in vals:
            label=f'{key} {v/Q:g} USD' if key=='slice' else f'{key} {v:g}'
            lines.append(metric_row(label,run(replace(DEFAULT,**{key:v})),True))
    lines += ['', '## Assessment', '',
        'The fixed full-dev simulation clears the positive-PnL dev gate. '
        'Three of four independent 360-bar slices are positive, but the first half loses money. '
        'All requested one-at-a-time ±25% variations remain profitable on full dev.', '',
        'The last-240 check clears 20 trades with margin (34 carried-state fills, 36 from cash), '
        'so 20 fills is plausible in a similar market. It is not a robust race-density guarantee: '
        'three earlier 240-bar blocks had zero fills because all six FIFO tranches were trapped below target. '
        'No claim of reliable guardrail compliance or prize eligibility follows from this sample. '
        'Shortening the hold to 12–90 bars at targets 20/26/35 bps raised turnover but every tested '
        'combination lost money on full dev; the shipped parameters are retained.', '',
        'Round-1 offline PnL, slices and plateau are superseded by this report. '
        'No grade-local or commit was attempted. The SDK was not modified.', '',
    ]
    report='\n'.join(lines)
    Path('ROUND2_REPORT.md').write_text(report)
    print(report)

if __name__=='__main__':
    main()
