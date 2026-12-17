"""Pump.fun 6H Paper Sprint (Dec 17) bot.

Deterministic, stdlib only. Protocol: hello, then batch messages with
events/marks/fills/account at a slot; reply with orders. Strategy:
only coins with real SOL reserve, at least five distinct buyers and
buy flow clearly above sell flow; enter on confirmed rise that is not
yet parabolic; exit on take-profit, stop-loss, trailing give-back or
time stop; one shot per mint, never re-chase after an exit.
"""
import json
import sys

LAMPORTS = 1_000_000_000
CLIP = 300_000_000
MIN_RESERVE = 2 * LAMPORTS
MIN_BUYERS = 5
MIN_RISE = 1.22
MAX_RISE = 3.5
TAKE_PROFIT = 1.55
STOP_LOSS = 0.76
TRAIL = 0.81
MAX_HOLD = 6000
MAX_POS = 8
SLIPPAGE = 800


def num(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class Coin:
    __slots__ = ("first", "price", "reserve", "buys", "sells",
                 "buyers", "born", "done")

    def __init__(self, slot):
        self.first = None
        self.price = None
        self.reserve = 0
        self.buys = 0
        self.sells = 0
        self.buyers = set()
        self.born = slot
        self.done = False

    def update(self, ev):
        vsol = num(ev.get("virtual_sol_reserves")
                   or ev.get("virtual_quote_reserves"))
        vtok = num(ev.get("virtual_token_reserves"))
        if vsol > 0 and vtok > 0:
            self.price = vsol / vtok
            if self.first is None:
                self.first = self.price
        self.reserve = num(ev.get("real_sol_reserves")
                           or ev.get("real_quote_reserves"), self.reserve)
        if ev.get("event") == "TradeEvent":
            amount = num(ev.get("sol_amount") or ev.get("quote_amount"))
            if ev.get("is_buy"):
                self.buys += amount
                if ev.get("user"):
                    self.buyers.add(ev["user"])
            else:
                self.sells += amount
        if ev.get("event") == "CompleteEvent":
            self.done = True


class Bot:
    def __init__(self, hello):
        caps = hello.get("caps") or {}
        self.max_pos = min(MAX_POS, num(caps.get("max_open_positions"),
                                        MAX_POS) or MAX_POS)
        self.max_orders = num(caps.get("max_orders_per_batch"), 4) or 4
        self.reserve_bps = num(caps.get("max_order_bps_of_real_reserve"),
                               10000)
        self.cash = num((hello.get("capital") or {}).get("lamports"),
                        10 * LAMPORTS)
        self.coins = {}
        self.positions = {}
        self.pending = set()
        self.exited = set()
        self.seq = 0

    def coin(self, mint, slot):
        found = self.coins.get(mint)
        if found is None:
            found = self.coins[mint] = Coin(slot)
        return found

    def absorb(self, batch):
        for fill in batch.get("fills") or []:
            if not isinstance(fill, dict) or not fill.get("mint"):
                continue
            mint = fill["mint"]
            self.pending.discard(mint)
            tokens = num(fill.get("token_amount") or fill.get("qty")
                         or fill.get("amount"))
            if fill.get("side") == "buy" and tokens > 0 \
                    and mint in self.positions:
                self.positions[mint]["tokens"] = tokens
            if fill.get("side") == "sell" \
                    and fill.get("status") == "filled":
                self.positions.pop(mint, None)
        account = batch.get("account")
        if isinstance(account, dict):
            if "cash_lamports" in account:
                self.cash = num(account.get("cash_lamports"), self.cash)
            for pos in account.get("positions") or []:
                if not isinstance(pos, dict):
                    continue
                mint = pos.get("mint")
                tokens = num(pos.get("token_amount") or pos.get("qty")
                             or pos.get("amount"))
                if mint and tokens > 0 and mint in self.positions:
                    self.positions[mint]["tokens"] = tokens

    def exits(self, slot):
        orders = []
        for mint, pos in list(self.positions.items()):
            coin = self.coins.get(mint)
            if coin is None or coin.price is None or not pos["tokens"]:
                continue
            pos["peak"] = max(pos["peak"], coin.price)
            ratio = coin.price / pos["entry"]
            aged = slot - pos["slot"] > MAX_HOLD
            if ratio >= TAKE_PROFIT or ratio <= STOP_LOSS \
                    or coin.price / pos["peak"] <= TRAIL or aged:
                self.seq += 1
                orders.append({"side": "sell",
                               "client_id": "s%d" % self.seq,
                               "mint": mint,
                               "token_amount": str(pos["tokens"]),
                               "max_slippage_bps": SLIPPAGE})
                del self.positions[mint]
                self.exited.add(mint)
        return orders

    def entries(self, slot, budget):
        ranked = []
        for mint, coin in self.coins.items():
            if mint in self.positions or mint in self.pending \
                    or mint in self.exited or coin.done:
                continue
            if coin.price is None or coin.first is None:
                continue
            if coin.reserve < MIN_RESERVE \
                    or len(coin.buyers) < MIN_BUYERS:
                continue
            if coin.buys < 1.6 * max(1, coin.sells):
                continue  # net flow must be clearly positive
            rise = coin.price / coin.first
            if rise < MIN_RISE or rise > MAX_RISE \
                    or slot - coin.born > 20000:
                continue
            ranked.append((rise, mint))
        ranked.sort(reverse=True)
        orders = []
        for _rise, mint in ranked:
            if len(orders) >= budget:
                break
            if len(self.positions) + len(self.pending) >= self.max_pos:
                break
            coin = self.coins[mint]
            cap = coin.reserve * self.reserve_bps // 10000 \
                if self.reserve_bps else CLIP
            amount = min(CLIP, cap, self.cash // 4)
            if amount < 50_000_000:
                continue
            self.seq += 1
            orders.append({"side": "buy",
                           "client_id": "b%d" % self.seq,
                           "mint": mint,
                           "quote_lamports": str(amount),
                           "max_slippage_bps": SLIPPAGE})
            self.pending.add(mint)
            self.positions[mint] = {
                "entry": coin.price, "peak": coin.price, "slot": slot,
                "tokens": int(amount / coin.price) if coin.price else 0}
            self.cash -= amount
        return orders

    def on_batch(self, batch):
        slot = num(batch.get("slot"))
        for ev in batch.get("events") or []:
            if isinstance(ev, dict) and ev.get("mint"):
                self.coin(ev["mint"], slot).update(ev)
        for mark in batch.get("marks") or []:
            if isinstance(mark, dict) and mark.get("mint"):
                self.coin(mark["mint"], slot).update(mark)
        self.absorb(batch)
        orders = self.exits(slot)
        if len(orders) < self.max_orders:
            orders += self.entries(slot, self.max_orders - len(orders))
        return orders[:self.max_orders]


def main():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch":
            if bot is None:
                bot = Bot({})
            try:
                orders = bot.on_batch(msg)
            except Exception:
                orders = []
            sys.stdout.write(json.dumps(
                {"type": "reply", "seq": msg.get("seq", 0),
                 "orders": orders}) + "\n")
            sys.stdout.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()
