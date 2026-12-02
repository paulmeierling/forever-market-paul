-- Mock of a Forever-like client: modern APIs, several classic ones missing
FRAMES = {}
local known = {}
for _, e in ipairs({"ADDON_LOADED","PLAYER_LOGIN","PLAYER_ENTERING_WORLD","GET_ITEM_INFO_RECEIVED","TRADE_SKILL_SHOW","TRADE_SKILL_UPDATE",
  "MERCHANT_SHOW","MERCHANT_UPDATE","MERCHANT_CLOSED","MAIL_SHOW","MAIL_CLOSED","MAIL_INBOX_UPDATE","MAIL_SEND_INFO_UPDATE","MAIL_SEND_SUCCESS",
  "COMMODITY_SEARCH_RESULTS_UPDATED","ITEM_SEARCH_RESULTS_UPDATED","REPLICATE_ITEM_LIST_UPDATE","OWNED_AUCTIONS_UPDATED",
  "AUCTION_HOUSE_SHOW","AUCTION_HOUSE_CLOSED","PLAYER_MONEY","BAG_UPDATE_DELAYED","BANKFRAME_OPENED","BANKFRAME_CLOSED",
  "PLAYERBANKSLOTS_CHANGED","SKILL_LINES_CHANGED","TRAINER_SHOW","TRAINER_CLOSED","TRAINER_UPDATE","TAXIMAP_OPENED","TAXIMAP_CLOSED",
  "TRADE_SHOW","TRADE_CLOSED","TRADE_PLAYER_ITEM_CHANGED","TRADE_TARGET_ITEM_CHANGED","TRADE_MONEY_CHANGED","TRADE_ACCEPT_UPDATE",
  "UI_INFO_MESSAGE","UNIT_SPELLCAST_SUCCEEDED","PLAYER_LEAVING_WORLD","PLAYER_LOGOUT","PLAYER_INTERACTION_MANAGER_FRAME_SHOW","PLAYER_INTERACTION_MANAGER_FRAME_HIDE"}) do known[e] = true end
function CreateFrame()
  local fr = {scripts = {}}
  function fr:RegisterEvent(ev) if not known[ev] then error("Attempt to register unknown event \"" .. ev .. "\"") end end
  function fr:SetScript(k, fn) self.scripts[k] = fn end
  FRAMES[#FRAMES + 1] = fr; return fr
end
function fire(ev, ...) for _, fr in ipairs(FRAMES) do if fr.scripts.OnEvent then fr.scripts.OnEvent(fr, ev, ...) end end end
function wipe(t) for k in pairs(t) do t[k] = nil end return t end
CLOCK = 1795840000; time = function() return CLOCK end
NOW = 0; function GetTime() return NOW end
chat = {}; DEFAULT_CHAT_FRAME = {AddMessage = function(_, m) chat[#chat + 1] = m end}
timers = {}; C_Timer = {After = function(s, fn) timers[#timers + 1] = fn end}
function flush() local t = timers; timers = {}; for _, fn in ipairs(t) do fn() end end
function advance(s) NOW = NOW + s; CLOCK = CLOCK + s end
function hooksecurefunc(a, b, c)
  if type(a) == "string" then local orig = _G[a]; _G[a] = function(...) local r = {orig(...)}; b(...); return unpack(r) end
  else local orig = a[b]; a[b] = function(...) local r = {orig(...)}; c(...); return unpack(r) end end
end
unpack = unpack or table.unpack
SlashCmdList = {}
ERR_TRADE_COMPLETE = "Trade complete."
Enum = { PlayerInteractionType = { TradePartner = 1, Merchant = 5, Trainer = 7, Banker = 8, MailInfo = 17, Auctioneer = 21 },
         BagIndex = { Backpack = 0, Bag_1 = 1, Bag_2 = 2, Bag_3 = 3, Bag_4 = 4, ReagentBag = 5, Bank = -1, CharacterBankTab_1 = 6, CharacterBankTab_2 = 7, AccountBankTab_1 = 12 } }
NUM_BAG_SLOTS = 4; NUM_TOTAL_EQUIPPED_BAG_SLOTS = 5
function GetBuildInfo() return "1.16.0", "60000", "Nov 1 2026", 16001 end
-- items
function GetItemInfo(id)
  return "Item" .. id, "link", 1, 20, 10, "Trade Goods", "Leather", 20, "", 0, (id == 2316) and 408 or 50, 7, 6, (id == 2316) and 2 or 0, 0, nil, true
end
C_Item = { GetItemInfo = GetItemInfo, RequestLoadItemDataByID = function() end, GetItemID = function(loc) return loc.id end }
-- player
PLAYER = "Stab"
function UnitName(u) if u == "npc" then return "Tanner Sam" end if u == "NPC" then return TRADE_PARTNER end return PLAYER end
function UnitFullName() return PLAYER end
function GetRealmName() return "" end
function GetZoneText() return "Stormwind" end
function UnitLevel() return 22 end
function UnitClass() return "Rogue", "ROGUE" end
function UnitFactionGroup() return "Alliance" end
MONEY = 114199; LOGGING_OUT = false
function GetMoney() if LOGGING_OUT then return 0 end return MONEY end
function setMoney(m) MONEY = m; fire("PLAYER_MONEY") end
-- bags (Forever-ish: bank is bag -1 with 0 slots, bank tabs 6 and 7)
BAGS = { [0] = { {itemID = 2316, stackCount = 1}, {itemID = 2316, stackCount = 1}, {itemID = 4234, stackCount = 20} }, [6] = { {itemID = 2319, stackCount = 200} }, [7] = { {itemID = 2318, stackCount = 40} } }
C_Container = {
  GetContainerNumSlots = function(b) if LOGGING_OUT then return 0 end; if b == 0 then return 16 end; if b == 6 or b == 7 then return BANK_OPEN and 98 or 0 end; return 0 end,
  GetContainerItemInfo = function(b, s) if LOGGING_OUT then return nil end; local bag = BAGS[b]; return bag and bag[s] end,
}
-- merchant: modern only
MERCH = { {name = "Fine Thread", price = 100, stackCount = 1, itemID = 2321}, {name = "Salt", price = 50, stackCount = 5, itemID = 4289}, {name = "Gray Dye", price = 1500, stackCount = 1, itemID = 4340} }
C_MerchantFrame = { GetItemInfo = function(i) return MERCH[i] end, GetNumItems = function() return #MERCH end }
function GetMerchantItemLink(i) return "|Hitem:" .. MERCH[i].itemID .. ":::|h" end
function BuyMerchantItem(i, q) end
function RepairAllItems() end
-- mail
MAIL = {}
function GetInboxNumItems() return #MAIL end
function GetInboxHeaderInfo(i) local m = MAIL[i]; return nil, nil, m.sender, m.subject, m.money or 0, m.cod or 0, m.daysLeft, m.items and #m.items > 0 end
function GetInboxInvoiceInfo(i) local m = MAIL[i]; if m.invoice then return unpack(m.invoice) end end
function GetInboxItemLink(i, a) local m = MAIL[i]; local it = m.items and m.items[a]; return it and ("|Hitem:" .. it[1] .. ":::|h") end
function GetInboxItem(i, a) local it = MAIL[i].items[a]; return "x", it[1], 0, it[2], 1, true end
SENDITEMS = {}
function GetSendMailItem(i) local it = SENDITEMS[i]; if it then return "x", it[1], 0, it[2] end end
function GetSendMailMoney() return SENDMONEY or 0 end
function GetSendMailCOD() return 0 end
function SendMail(to, subject, body) end
-- auction house
AuctionHouseFrame = { IsShown = function() return true end }
C_AuctionHouse = {
  GetNumCommoditySearchResults = function() return 2 end,
  GetCommoditySearchResultInfo = function(id, i) return ({{unitPrice = 129, quantity = 112, numOwnerItems = 0}, {unitPrice = 130, quantity = 1318, numOwnerItems = 0}})[i] end,
  PostCommodity = function() end, PostItem = function() end, CancelAuction = function() end,
  ConfirmCommoditiesPurchase = function() end, PlaceBid = function() end,
  GetNumOwnedAuctions = function() return 1 end,
  GetOwnedAuctionInfo = function(i) return {auctionID = 991, itemKey = {itemID = 2316}, quantity = 1, buyoutAmount = 515, status = 0, timeLeftSeconds = 40000} end,
}
-- tradeskill: modern only
C_TradeSkillUI = {
  GetAllRecipeIDs = function() return {3817, 9195} end,
  GetRecipeInfo = function(id) return {name = id == 3817 and "Cured Medium Hide" or "Dark Leather Cloak", learned = true, relativeDifficulty = 1, numSkillUps = 1} end,
  GetRecipeSchematic = function(id) if id == 3817 then return {outputItemID = 4233, quantityMin = 1, quantityMax = 1, reagentSlotSchematics = {{quantityRequired = 1, reagents = {{itemID = 4232}}}}} end
    return {outputItemID = 2316, quantityMin = 1, quantityMax = 1, reagentSlotSchematics = {{quantityRequired = 8, reagents = {{itemID = 2319}}}}} end,
  GetBaseProfessionInfo = function() return {professionName = "Leatherworking", skillLevel = 107, maxSkillLevel = 150, professionID = 165} end,
  CraftRecipe = function() end,
}
-- trade window
TRADE_PARTNER = "Pierpoint"
TRADE = { gave = {}, got = {}, gaveMoney = 0, gotMoney = 0 }
function GetTradePlayerItemLink(i) local it = TRADE.gave[i]; return it and ("|Hitem:" .. it[1] .. ":::|h") end
function GetTradeTargetItemLink(i) local it = TRADE.got[i]; return it and ("|Hitem:" .. it[1] .. ":::|h") end
function GetTradePlayerItemInfo(i) local it = TRADE.gave[i]; return "x", 0, it and it[2] end
function GetTradeTargetItemInfo(i) local it = TRADE.got[i]; return "x", 0, it and it[2] end
function GetPlayerTradeMoney() return TRADE.gaveMoney end
function GetTargetTradeMoney() return TRADE.gotMoney end
-- trainer (Forever order: name, status, icon)
function GetNumTrainerServices() return 1 end
function GetTrainerServiceInfo(i) return "Dark Leather Boots", "available", 132539 end
function GetTrainerServiceSkillReq(i) return "Leatherworking", 35, true end
function GetTrainerServiceCost(i) return 450 end
function GetTrainerServiceItemLink(i) return "|Hitem:252425:::|h" end
function BuyTrainerService(i) end
