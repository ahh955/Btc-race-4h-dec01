import { runBars, type BarsState, type Batch, type BuyInput, type SellInput } from './vendor/makefun-bars.ts';

const SYMBOL = 'CBBTC';
const SLICE = 150_000_000n;
const LOOKBACK = 60;
const ENTRY_DROP_BPS = 30n;
const EXIT_GAIN_BPS = 35n;
const MAX_HOLD_BARS = 999;
const MAX_SLIPPAGE_BPS = 1000;
const MAX_TRANCHES = 6;

type Tranche = { qty: bigint; cost: bigint; openedSeq: number };
const closes: bigint[] = [];
const tranches: Tranche[] = [];
const pending = new Map<string, { side: 'buy' | 'sell'; tranche?: Tranche }>();
let nextId = 1;

function id(): string { return `t${nextId++}`; }
function removeQty(qty: bigint): void {
  let left = qty;
  while (left > 0n && tranches.length) {
    const t = tranches[0];
    const take = left < t.qty ? left : t.qty;
    t.qty -= take;
    t.cost -= t.cost * take / (t.qty + take);
    left -= take;
    if (t.qty === 0n) tranches.shift();
  }
}
function applyFills(batch: Batch): void {
  for (const f of batch.fills) {
    const p = pending.get(f.client_id);
    if (!p) continue;
    pending.delete(f.client_id);
    if (f.status !== 'filled') continue;
    if (p.side === 'buy') tranches.push({ qty: BigInt(f.qty), cost: BigInt(f.notional_quote_units), openedSeq: batch.seq - 1 });
    else removeQty(BigInt(f.qty));
  }
}

await runBars({
  onBatch(state: BarsState, batch: Batch) {
    applyFills(batch);
    const bar = batch.bars.find((b) => b.symbol === SYMBOL);
    if (!bar) return [];
    const close = BigInt(bar.c);
    closes.push(close);
    if (closes.length > LOOKBACK) closes.shift();
    if (state.warmingUp || closes.length < LOOKBACK || pending.size > 0) return [];

    // Sell the oldest tranche once it has paid its round-trip costs and a small edge.
    const oldest = tranches[0];
    if (oldest) {
      const currentValue = state.value(SYMBOL, oldest.qty);
      const gain = (currentValue - oldest.cost) * 10_000n / oldest.cost;
      const age = batch.seq - oldest.openedSeq;
      if (gain >= EXIT_GAIN_BPS || age >= MAX_HOLD_BARS) {
        const cid = id();
        pending.set(cid, { side: 'sell', tranche: oldest });
        const order: SellInput = { side: 'sell', client_id: cid, symbol: SYMBOL, qty: oldest.qty, max_slippage_bps: MAX_SLIPPAGE_BPS };
        return [order];
      }
    }

    if (tranches.length >= MAX_TRANCHES || state.cash < SLICE) return [];
    let high = closes[0];
    for (const x of closes) if (x > high) high = x;
    const drop = high > close ? (high - close) * 10_000n / high : 0n;
    if (drop < ENTRY_DROP_BPS) return [];
    const cid = id();
    pending.set(cid, { side: 'buy' });
    const order: BuyInput = { side: 'buy', client_id: cid, symbol: SYMBOL, notional_quote_units: SLICE, max_slippage_bps: MAX_SLIPPAGE_BPS };
    return [order];
  },
});
