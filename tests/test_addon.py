"""ForeverMarket 2.0 through a Forever-like mock session: checks the trade book math and that every tab draws."""
import json, os, sys
from lupa import LuaRuntime   # pip install lupa

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

ADDON = os.path.join(REPO, 'addon', 'ForeverMarket', '')
L = LuaRuntime()
mock = open(os.path.join(HERE, 'mock', 'mockforever.lua')).read()
# reuse the event whitelist from the mock, plus 2.0's extras
mock = mock.replace('"PLAYER_INTERACTION_MANAGER_FRAME_HIDE"}) do known[e] = true end',
                    '"PLAYER_INTERACTION_MANAGER_FRAME_HIDE","TRADE_SKILL_LIST_UPDATE"}) do known[e] = true end\nfunction KNOWN_EVENT(e) return known[e] end')
L.execute(mock)
L.execute(open(os.path.join(HERE, 'mock', 'mock_ui.lua')).read())
L.execute('''
ForeverTradePlan = { generated = time() - 600, bankroll = 300000,
  ideas = { { id = 1, type = "flip", item = 2319, buyHouse = "alliance", sellHouse = "alliance", qty = 40, buyMax = 140, target = 200, profit = 2000, days = 1.2, why = "test" },
            { id = 2, type = "gap", item = 4234, buyHouse = "alliance", sellHouse = "blackwater", qty = 5, buyMax = 300, target = 500, profit = 900 } },
  prices = { [2319] = { alliance = { f = 200, m = 130, s = 40 }, blackwater = { f = 260 } }, [2316] = { alliance = { f = 1500, s = 2 } },
             [4234] = { alliance = { f = 320 }, blackwater = { f = 500 } } },
  unnamed = { 999001 } }
''')
for fn in ['Core.lua', 'Plan.lua', 'Inventory.lua', 'Book.lua', 'Ledger.lua', 'Gold.lua', 'Spot.lua', 'UI.lua']:
    L.execute(open(ADDON + fn).read())

L.execute(r'''
fire("ADDON_LOADED", "ForeverMarket"); fire("PLAYER_ENTERING_WORLD"); fire("PLAYER_LOGIN"); flush(); flush()
FM.itemName(2319); FM.itemName(2316)
-- profession window: learn recipes (9195 = Dark Leather Cloak: 8 x 2319 -> 2316)
fire("TRADE_SKILL_SHOW"); flush()

-- 1. flip: buy 20 Medium Leather at 130 (idea says <= 140), post, sell for 4000 total (200 each), cut 200
advance(10); fire("PLAYER_INTERACTION_MANAGER_FRAME_SHOW", 21); flush()
C_AuctionHouse.ConfirmCommoditiesPurchase(2319, 20); setMoney(MONEY - 2600)
fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2319)
advance(2); C_AuctionHouse.PostCommodity({id = 2319}, 2, 20, 200); setMoney(MONEY - 60)

-- 2. post a cloak that expires (deposit 81 lost); later vendor it with no recorded cost (own stock)
advance(2); C_AuctionHouse.PostItem({id = 2316}, 2, 1, 0, 1600); setMoney(MONEY - 81)
fire("AUCTION_HOUSE_CLOSED"); fire("PLAYER_INTERACTION_MANAGER_FRAME_HIDE", 21)

-- 3. buy 8 more leather (manual: no idea fits at 160), craft a cloak from them
advance(10); fire("AUCTION_HOUSE_SHOW")
C_AuctionHouse.ConfirmCommoditiesPurchase(2319, 8); setMoney(MONEY - 1280)
fire("AUCTION_HOUSE_CLOSED")
advance(5); fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast-1", 9195); fire("UNIT_SPELLCAST_SUCCEEDED", "player", "cast-1", 9195)

-- 4. a bid on Heavy Leather that you win
advance(5); fire("AUCTION_HOUSE_SHOW")
C_AuctionHouse.GetAuctionInfoByID = function(id) return { itemKey = { itemID = 4234 }, quantity = 5, buyoutAmount = 400 } end
C_AuctionHouse.PlaceBid(555, 250); setMoney(MONEY - 250)
fire("AUCTION_HOUSE_CLOSED")

-- 5. mail: leather sold, cloak expired, crafted cloak sold, bid won
advance(3600)
MAIL = {
  {sender = "Alliance Auction House", subject = "Auction successful: Item2319", money = 3860, daysLeft = 29.9,
   invoice = {"seller", "Item2319", "", 4000, 20, 60, 200, 0, 0, 0, nil}},
  {sender = "Alliance Auction House", subject = "Auction expired: Item2316", daysLeft = 29.8, items = {{2316, 1}}},
  {sender = "Alliance Auction House", subject = "Auction won: Item4234", daysLeft = 29.7, items = {{4234, 5}},
   invoice = {"buyer", "Item4234", "Seller", 250, 5, 0, 0, 0, 0, 0, 5}},
}
fire("MAIL_SHOW"); fire("MAIL_INBOX_UPDATE"); fire("MAIL_INBOX_UPDATE"); fire("MAIL_CLOSED")
-- crafted cloak sells on the AH later
advance(600)
MAIL[#MAIL + 1] = {sender = "Alliance Auction House", subject = "Auction successful: Item2316", money = 1425, daysLeft = 29.99,
   invoice = {"seller", "Item2316", "", 1500, 1, 0, 75, 0, 0, 0, 1}}
fire("MAIL_INBOX_UPDATE")

-- 6. vendor the expired cloak: own stock (gold first, bags after)
advance(60); fire("PLAYER_INTERACTION_MANAGER_FRAME_SHOW", 5); flush()
advance(1); setMoney(MONEY + 408); BAGS[0][1] = nil; fire("BAG_UPDATE_DELAYED")
fire("MERCHANT_CLOSED")

-- 7. trade with a stranger: give 2 Heavy Leather, get 900
advance(30); TRADE_PARTNER = "Randomguy"; TRADE = {gave = {{4234, 2}}, got = {}, gaveMoney = 0, gotMoney = 900}
fire("TRADE_SHOW"); fire("TRADE_PLAYER_ITEM_CHANGED", 1); fire("TRADE_MONEY_CHANGED"); fire("TRADE_ACCEPT_UPDATE", 1, 1)
fire("UI_INFO_MESSAGE", 0, "Trade complete."); setMoney(MONEY + 900); fire("TRADE_CLOSED"); flush()

-- UI: every tab, tooltip lines
for _, t in ipairs({ "plan", "sell", "pnl", "gold" }) do FM.toggle(t) end
GameTooltip.lines = {}; TOOLTIP_CB(GameTooltip, { id = 2319 })
SlashCmdList.FOREVERMARKET("status")
''')
L.execute('''
function dump(v, ind)
  ind = ind or ""
  if type(v) == "table" then
    local parts = {}
    for k, x in pairs(v) do parts[#parts + 1] = ind .. "  [" .. (type(k) == "string" and string.format("%q", k) or tostring(k)) .. "] = " .. dump(x, ind .. "  ") end
    return "{\\n" .. table.concat(parts, ",\\n") .. "\\n" .. ind .. "}"
  elseif type(v) == "string" then return string.format("%q", v) else return tostring(v) end
end
SV = "ForeverMarketDB = " .. dump(ForeverMarketDB) .. "\\n"
''')
open(os.path.join(HERE, 'mock', 'ForeverMarket_test_SV.lua'), 'w').write(L.eval('SV'))

g = L.globals()
db = g.ForeverMarketDB
trades = [dict(t) for t in db.book.trades.values()]
for t in trades:
    print(f"  #{t['id']} {t['name']:10} x{t['qty']:<3} cost {t['cost']:>6.0f} fees {t['fees'] or 0:>4} proceeds {t['proceeds']:>6.0f} "
          f"profit {t['profit']:>5} tag {t['tag']:10} via {t['channel']}")
errs = [dict(e) for e in db.errors.values()]
print('errors:', errs)
chat = list(g.chat.values())
print('chat:', *chat[-6:], sep='\n  ')
print('tooltip:', list(g.GameTooltip.lines.values()))
lots = {k: [dict(l) for l in v.values()] for k, v in db.book.lots.items()}
print('open lots:', {k: [(l['q'], l['unit'], l['tag']) for l in v] for k, v in lots.items()})
print('gold points:', len(db.gold.points), 'spots:', len(db.spot))

by = {(t['name'], t['tag']): t for t in trades}
# FIFO: the craft used 8 of the first lot (130 each); the sale took the other 12 at 130 plus 8 at 160
assert by[('Item2319', 'flip')]['cost'] == 12 * 130 + 8 * 160 and by[('Item2319', 'flip')]['profit'] == 3800 - 2840, 'flip'
cloak_craft = by[('Item2316', 'craft')]
# the expired listing's lost deposit (81) is charged to the next sale of that item
assert cloak_craft['cost'] == 8 * 130 and cloak_craft['fees'] == 81 and cloak_craft['profit'] == 1425 - 1040 - 81, cloak_craft
own = by[('Item2316', 'own stock')]
assert own['profit'] == 408, own
hl = by[('Item4234', 'gap')]
assert hl['qty'] == 2 and hl['profit'] == 900 - 2 * 50, hl
assert lots.get(4234) and lots[4234][0]['q'] == 3, lots
assert not errs, errs
print('OK')
