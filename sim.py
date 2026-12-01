"""Integer replay for CBBTC; no official grader invocation or copied engine code.

One order per bar, so each fill sees the recorded untouched pool depth.
All divisions match nonnegative BigInt division; signed gain truncates toward zero.
"""
import gzip
import json
from pathlib import Path
from dataclasses import dataclass, replace
import subprocess

KIT = Path('/home/hatch/workspace/makefun-kit-btc4h-dec01/btc-race-4h-20261201-1000-kit')
manifest = json.loads((KIT / 'dataset/manifest.json').read_text())
symbol = manifest['symbols'][0]
P = 10 ** symbol['price_scale']
T = 10 ** symbol['qty_scale']
Q = 10 ** manifest['source']['quote']['decimals']
DEN = P * T
FEE, SLIP, MIN = 4, 2, 100 * Q
bars = [json.loads(line) for line in gzip.open(KIT / 'dataset' / symbol['file'], 'rt')]

@dataclass(frozen=True)
class Params:
    drop: float = 30
    target: float = 35
    hold: int = 999
    slice: int = 150 * Q
    look: int = 60
    tranches: int = 6

DEFAULT = Params()

def value(qty, price):
    return qty * price * Q // DEN

def trunc_div(n, d):
    return n // d if n >= 0 else -((-n) // d)

def fill(side, amount, ref, depths):
    # CBBTC has one USDC pool. Impact uses spend AFTER fee for buys.
    assert len(depths) == 1 and Q == 10**6
    depth = int(depths[0])
    if side == 'buy':
        spend = amount * (10000 - FEE) // 10000
        price = ref * (10000 + SLIP) * (depth + spend) // (10000 * depth)
        qty = spend * DEN // (price * Q)
        return price, qty, amount, amount - spend
    worth = value(amount, ref)
    price = max(1, ref * (10000 - SLIP) * depth // (10000 * (depth + worth)))
    gross = value(amount, price)
    proceeds = gross * (10000 - FEE) // 10000
    return price, amount, proceeds, gross - proceeds

class Strategy:
    def __init__(self, par, broken=False):
        self.par, self.broken = par, broken
        self.closes, self.tranches = [], []
        self.next_id = 1

    def decide(self, i, b, fills, cash, warmup):
        p = self.par
        for f in fills:
            if f['status'] != 'filled':
                continue
            q, cost = int(f['qty']), int(f['notional_quote_units'])
            if f['side'] == 'buy':
                self.tranches.append([q, cost, i - 1])
            else:
                while q and self.tranches:
                    t = self.tranches[0]
                    take = min(q, t[0])
                    t[1] -= t[1] * take // t[0]
                    t[0] -= take
                    q -= take
                    if not t[0]:
                        self.tranches.pop(0)
        c = int(b['c'])
        self.closes.append(c)
        self.closes = self.closes[-p.look:]
        if i < warmup or len(self.closes) < p.look:
            return []
        order = None
        if self.tranches:
            q, cost, opened = self.tranches[0]
            if self.broken:
                entry = cost * 10**10 // q
                gain = trunc_div((c - entry) * 10000, entry)
            else:
                gain = trunc_div((value(q, c) - cost) * 10000, cost)
            if gain >= p.target or i - opened >= p.hold:
                order = dict(side='sell', qty=str(q))
        if order is None and len(self.tranches) < p.tranches and cash >= p.slice:
            high = max(self.closes)
            drop = (high - c) * 10000 // high
            if drop >= p.drop:
                order = dict(side='buy', notional_quote_units=str(p.slice))
        if order is None:
            return []
        order.update(client_id=f't{self.next_id}', symbol='CBBTC', max_slippage_bps=1000)
        self.next_id += 1
        return [order]

def hello(data, warmup):
    return dict(type='hello', protocol='agent-fun/bars-replay/v1', seed='1',
        symbols=[{k: symbol[k] for k in ('symbol', 'mint', 'price_scale', 'qty_scale')}],
        capital=dict(quote='USDC', quote_scale=6, quote_units=str(1000*Q)),
        bar_interval='1m', first_close_ms=data[0]['t'],
        caps=dict(max_open_positions=1, max_orders_per_bar=16, max_weight_bps=10000, shorts=False, leverage=False),
        fees=dict(fee_bps=FEE, slippage_bps=SLIP, min_notional_quote_units=str(MIN)),
        latency_bars=1, warmup_bars=warmup)

def run(par=DEFAULT, data=bars, bot=False, warmup=0, broken=False):
    cash, qty, cost = 1000*Q, 0, 0
    fees, trades, rejects = 0, 0, []
    equity, events, replies = [cash], [], []
    strategy = Strategy(par, broken)
    pending = []
    proc = None
    if bot:
        proc = subprocess.Popen(['node', '--experimental-strip-types', 'main.ts'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        proc.stdin.write(json.dumps(hello(data, warmup))+'\n')
        proc.stdin.flush()
    def account(c):
        return dict(cash_quote_units=str(cash), equity_quote_units=str(cash+value(qty,c)),
            positions=[dict(symbol='CBBTC', qty=str(qty), cost_quote_units=str(cost))] if qty else [])
    for i, b in enumerate(data):
        fills = []
        for order, reason, close in pending:
            side = order['side']
            amount = int(order['notional_quote_units'] if side == 'buy' else order['qty'])
            price, q, notional, fee = fill(side, amount, int(b['o']), b['o_depth'])
            if reason is None and (price*10000 > close*11000 if side == 'buy' else price*10000 < close*9000):
                reason = 'max_slippage'
            if reason is None and not q:
                reason = 'zero_amount'
            f = dict(client_id=order['client_id'], symbol='CBBTC', side=side,
                status='rejected' if reason else 'filled', reason=reason,
                decided_bar=data[i-1]['t'], fill_bar=b['t'], price=str(price if not reason else 0),
                qty=str(q if not reason else 0), notional_quote_units=str(notional if not reason else 0),
                fee_quote_units=str(fee if not reason else 0))
            fills.append(f)
            if reason:
                rejects.append((i,reason))
                continue
            if side == 'buy':
                cash -= notional
                qty += q
                cost += notional
            else:
                cash += notional
                cost = cost*(qty-q)//qty
                qty -= q
            fees += fee
            trades += 1
            events.append((i, side, q, notional, fee))
        c = int(b['c'])
        if i >= warmup:
            equity.append(cash+value(qty,c))
        orders = strategy.decide(i,b,fills,cash,warmup)
        if proc:
            wire_bar = {k:b[k] for k in ('t','o','h','l','c','v','o_depth','c_depth')}
            wire_bar['symbol']='CBBTC'
            batch = dict(type='batch', seq=i, t=b['t'], bars=[wire_bar], fills=fills, account=account(c))
            proc.stdin.write(json.dumps(batch)+'\n')
            proc.stdin.flush()
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError(proc.stderr.read())
            reply = json.loads(line)
            assert reply == dict(type='reply',seq=i,orders=orders), (i,reply,orders)
            orders = reply['orders']
        replies.append(orders)
        pending = []
        for o in orders:
            amount = int(o['notional_quote_units'] if o['side']=='buy' else o['qty'])
            reason = None
            if i < warmup: reason='warmup'
            elif i==len(data)-1: reason='after_end'
            elif o['side']=='buy':
                if amount<MIN: reason='below_min_notional'
                elif amount>cash: reason='insufficient_cash'
            elif amount>qty: reason='insufficient_position'
            elif amount!=qty and value(amount,c)<MIN: reason='below_min_notional'
            pending.append((o,reason,c))
    rejects.extend((len(data),r) for _,r,_ in pending if r)
    flatten = 0
    if qty:
        _,_,proceeds,fee = fill('sell',qty,int(data[-1]['c']),data[-1]['c_depth'])
        cash += proceeds
        fees += fee
        qty, cost, flatten = 0, 0, 1
    equity.append(cash)
    if proc:
        proc.stdin.write(json.dumps(dict(type='done',seq=len(data),reason='end_of_data',account=account(int(data[-1]['c']))))+'\n')
        proc.stdin.flush()
        proc.stdin.close()
        proc.wait(timeout=10)
        assert proc.returncode==0, proc.stderr.read()
    peak, dd = equity[0], 0
    for e in equity:
        peak = max(peak,e)
        dd = max(dd,(peak-e)/peak)
    return dict(pnl=(cash-1000*Q)/Q, trades=trades, dd=dd, fees=fees/Q,
        flatten=flatten, events=events, rejects=rejects, replies=replies)

if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--bot',action='store_true')
    parser.add_argument('--broken',action='store_true')
    args=parser.parse_args()
    result=run(bot=args.bot,broken=args.broken)
    print({k:v for k,v in result.items() if k not in ('events','replies')})
