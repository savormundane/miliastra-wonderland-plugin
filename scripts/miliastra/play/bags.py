"""What units carry: items, money, equipment, the resources of skills, shops and what falls down."""
from collections import Counter
import math

from miliastra.play.values import Fault

NEW_ITEM, ITEM_GONE, ITEM_COUNT, MONEY, USED = 681, 682, 683, 684, 733
MADE, WORN, TAKEN_OFF, AFFIX_CHANGED = 694, 695, 696, 680
SOLD, SOLD_FROM_BAG, BOUGHT, EQUIPMENT_BOUGHT, EQUIPMENT_SOLD = 700, 701, 705, 820, 821
BY_GRAPH, BY_USE, BY_SHOP, BY_PICKUP = 4905, 4902, 4904, 4950


class Bags:
    def __init__(self, world):
        self.world, self.pieces, self.serial = world, {}, 0

    def equip(self, unit):
        unit.items, unit.money, unit.worn, unit.resources, unit.graphs_of_items = Counter(), Counter(), {}, {}, {}
        unit.drops = None
        held = unit.parts.get('backpack') or {}
        unit.has_bag, unit.room = bool(held), (self.world.config('backpack', held.get('backpack')) or {}).get('capacity', 10)
        for row in held.get('items', ()):
            (unit.money if self.is_money(row.get('what')) else unit.items)[row.get('what')] += row.get('amount', 1)
        unit.pile = Counter({row.get('what'): row.get('amount', 1) for row in (unit.parts.get('pickup') or {}).get('items', ())})
        shop = (unit.parts.get('shop') or {}).get('shop')
        unit.shops = {1: self.shelf(shop)} if shop else {}

    def is_money(self, ident):
        return self.world.config('currency', ident) is not None

    def is_equipment(self, ident):
        return self.world.config('equipment', ident) is not None

    def holder(self, unit):
        """A player and the character share one bag, on whichever of them the level put it."""
        if unit.kind not in ('player', 'character'):
            return unit
        pair = (unit.character, unit) if unit.kind == 'player' else (unit, unit.player)
        return next((one for one in pair if one is not None and one.has_bag), pair[0] or unit)

    def tell(self, holder, item, number, *outs):
        """The graph of an item hears what happens to it."""
        row = self.world.config('item', item) or self.world.config('equipment', item) or {}
        if not row.get('graph'):
            return
        if item not in holder.graphs_of_items:
            holder.graphs_of_items[item] = self.world.mount(holder, row['graph'], context={'item': item})
        inst = holder.graphs_of_items[item]
        if inst is not None:
            for site in inst.plan.events.get(number, ()):
                self.world.queue.append((inst, site, outs, (number, outs)))

    # ---- items and money ----

    def count(self, unit, item):
        holder = self.holder(unit)
        return sum(1 for index in self.owned(holder) if self.pieces[index]['config'] == item) if self.is_equipment(item) else holder.items[item]

    def add(self, unit, item, amount, why=BY_GRAPH):
        holder = self.holder(unit)
        if self.world.config('item', item) is None and not self.is_equipment(item):
            raise Fault(f'关卡里没有编号为 {item} 的道具')
        if self.is_equipment(item):
            for _ in range(max(0, amount)):
                self.make(holder, item)
            return
        before = holder.items[item]
        after = max(0, before + amount)
        if after == before:
            return
        holder.items[item] = after
        self.tell(holder, item, ITEM_COUNT, holder, holder.guid, item, before, after, why)
        if after > before:
            self.tell(holder, item, NEW_ITEM, holder, holder.guid, item, after - before)
        else:
            self.tell(holder, item, ITEM_GONE, holder, holder.guid, item, before - after)
        if (self.world.config('item', item) or {}).get('auto_use') and after > before:
            self.use(holder, item)

    def pay(self, unit, money, amount):
        if not self.is_money(money):
            raise Fault(f'关卡里没有编号为 {money} 的货币')
        holder = self.holder(unit)
        before = holder.money[money]
        holder.money[money] = max(0, before + amount)
        if holder.money[money] != before:
            self.world.emit(holder, MONEY, holder, holder.guid, money, holder.money[money] - before)

    def use(self, unit, item, amount=1):
        holder = self.holder(unit)
        if holder.items[item] < amount:
            return False
        self.add(holder, item, -amount, BY_USE)
        self.tell(holder, item, USED, holder, holder.guid, item, amount)
        return True

    # ---- equipment ----

    def make(self, holder, item):
        self.serial += 1
        row = self.world.config('equipment', item) or {}
        self.pieces[self.serial] = {'config': item, 'owner': holder, 'affixes': [[affix, self._roll(affix)] for affix in row.get('affixes', ())], 'spot': None}
        self.tell(holder, item, MADE, holder, holder.guid, self.serial)
        return self.serial

    def _roll(self, affix):
        row = self.world.config('affix', affix) or {}
        least, most = row.get('least', 0) or 0, row.get('most', row.get('least', 0)) or 0
        return self.world.rng.uniform(min(least, most), max(least, most))

    def piece(self, index):
        if index not in self.pieces:
            raise Fault(f'没有索引为 {index} 的装备')
        return self.pieces[index]

    def owned(self, unit):
        return [index for index, row in self.pieces.items() if row['owner'] is unit]

    def wear(self, unit, index, spot):
        piece, holder = self.piece(index), self.holder(unit)
        old = next((i for i in self.owned(holder) if self.pieces[i]['spot'] == spot), None)
        if old:
            self.strip(holder, old)
        piece['spot'] = spot
        for affix, _ in piece['affixes']:
            status = (self.world.config('affix', affix) or {}).get('status')
            if status:
                self.world.combat.add(holder, holder.here(), status)
        self.tell(holder, piece['config'], WORN, holder, holder.guid, index)

    def strip(self, holder, index):
        piece = self.piece(index)
        piece['spot'] = None
        for affix, _ in piece['affixes']:
            status = (self.world.config('affix', affix) or {}).get('status')
            if status:
                self.world.combat.take_off(holder, status, why=1511)
        self.tell(holder, piece['config'], TAKEN_OFF, holder, holder.guid, index)

    # ---- the resources skills cost ----

    def resource(self, unit, ident):
        unit = unit.here()
        if ident not in unit.resources:
            row = self.world.config('skill_resource', ident) or {}
            unit.resources[ident] = float(row.get('most', 100))
        return unit.resources[ident]

    def add_resource(self, unit, ident, amount, put=False):
        unit = unit.here()
        most = float((self.world.config('skill_resource', ident) or {}).get('most', 100))
        unit.resources[ident] = max(0.0, min(most, amount if put else self.resource(unit, ident) + amount))

    # ---- shops ----

    def shelf(self, ident):
        row = self.world.config('shop', ident) or {}
        money = lambda good: {good['currency']: good.get('price', 0)} if good.get('currency') else {}
        return {'goods': {good.get('number', k): {'item': good.get('item'), 'price': money(good), 'on_sale': good.get('on_sale', False), 'left': good.get('stock') if good.get('limited') else None,
                                                  'tab': good.get('tab', 1), 'order': good.get('order', 0)} for k, good in enumerate(row.get('sell', ()), 1)},
                'buys': {good.get('item'): {'price': money(good), 'on_sale': good.get('on_sale', False)} for good in row.get('buy', ())},
                'from_bag_goods': {}, 'from_bag': row.get('sells_from') == 'backpack'}

    def shop(self, unit, number):
        if number not in unit.shops:
            raise Fault(f'实体上没有序号为 {number} 的商店')
        return unit.shops[number]

    def buy(self, buyer, unit, number, good, amount=1):
        """Buy something off the shelf. False when it is not to be had."""
        shelf, holder = self.shop(unit, number), self.holder(buyer)
        row = shelf['goods'].get(good)
        if not row or not row['on_sale'] or row['left'] is not None and row['left'] < amount or any(holder.money[m] < p * amount for m, p in row['price'].items()):
            return False
        for money, price in row['price'].items():
            self.pay(holder, money, -price * amount)
        if row['left'] is not None:
            row['left'] -= amount
        self.add(holder, row['item'], amount, BY_SHOP)
        self.world.emit(unit, SOLD, unit, unit.guid, buyer.here(), number, good, amount)
        return True

    def sell(self, seller, unit, number, item, amount=1):
        shelf, holder = self.shop(unit, number), self.holder(seller)
        row = shelf['buys'].get(item)
        if not row or not row['on_sale'] or holder.items[item] < amount:
            return False
        self.add(holder, item, -amount, BY_SHOP)
        for money, price in row['price'].items():
            self.pay(holder, money, price * amount)
        self.world.emit(unit, BOUGHT, unit, unit.guid, seller.here(), number, {item: amount})
        return True

    # ---- what lies on the ground ----

    def drop_loot(self, unit):
        w, row = self.world, unit.parts.get('loot') or {}
        content = unit.drops if unit.drops is not None else {r.get('what'): r.get('amount', 1) for r in row.get('items', ())}
        if not row or not content:
            return
        pile = w.create(row.get('drop') or 10007002, unit.pos, unit.rot)
        if pile is not None:
            pile.pile = Counter(content)
            w.lists.clear()

    def near(self, character):
        return [unit for unit in self.world.among('piles', lambda unit: unit.pile) if unit.pile and math.dist(unit.pos, character.pos) <= 2.5]

    def take(self, character, unit):
        """Pick up what lies there."""
        for what, amount in list(unit.pile.items()):
            self.pay(character, what, amount) if self.is_money(what) else self.add(character, what, amount, BY_PICKUP)
        unit.pile = Counter()
        self.world.remove(unit)
