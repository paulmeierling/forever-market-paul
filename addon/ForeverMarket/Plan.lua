-- ForeverMarket: the trade plan written by the forever-market pipeline (TradePlan.lua, loaded at login/reload).
-- ForeverTradePlan = { generated, bankroll, ideas = { {id, type, item, buyHouse, sellHouse, qty, buyMax, target, profit, days, why, conf} },
--                      prices = { [itemID] = { alliance = { f = fair, m = min, s = soldPerDay }, ... } }, unnamed = { ids } }

local byItem, byReagent

local function index()
  byItem, byReagent = {}, {}
  local p = ForeverTradePlan
  if not p then return end
  for _, i in ipairs(p.ideas or {}) do
    byItem[i.item] = byItem[i.item] or {}
    table.insert(byItem[i.item], i)
    for _, r in ipairs(i.reagents or {}) do byReagent[r] = i end
  end
end

function FM.plan() if not byItem then index() end; return ForeverTradePlan end

function FM.planAge()
  local p = ForeverTradePlan
  return p and p.generated and (time() - p.generated) or nil
end

function FM.planAgeText()
  local a = FM.planAge()
  if not a then return "no plan loaded" end
  if a < 3600 then return ("%d min old"):format(math.floor(a / 60)) end
  if a < 86400 then return ("%.1f hours old"):format(a / 3600) end
  return ("%.1f days old"):format(a / 86400)
end

function FM.planStale() local a = FM.planAge(); return not a or a > 2 * 3600 end

function FM.ideasFor(house)
  FM.plan()
  local out = {}
  for _, i in ipairs((ForeverTradePlan or {}).ideas or {}) do
    if i.buyHouse == house or (i.type == "craft" and i.sellHouse == house) then out[#out + 1] = i end
  end
  return out
end

-- The idea (if any) that a purchase of this item here fits: used to tag trades with a strategy.
function FM.ideaForBuy(item, house, unit)
  FM.plan()
  for _, i in ipairs(byItem[item] or {}) do
    if i.buyHouse == house and (not i.buyMax or not unit or unit <= i.buyMax * 1.05) then return i end
  end
  local r = byReagent[item]
  if r and r.buyHouse == house then return r, "craft" end
end

function FM.ideasForItem(item) FM.plan(); return byItem[item] or {} end

function FM.price(item, house)
  local p = ForeverTradePlan
  local t = p and p.prices and p.prices[item]
  if not t then return nil end
  return house and t[house] or t
end

function FM.fair(item, house)
  local x = FM.price(item, house)
  return x and x.f
end

local f = CreateFrame("Frame")
f:RegisterEvent("PLAYER_LOGIN")
f:SetScript("OnEvent", function()
  index()
  if ForeverTradePlan and ForeverTradePlan.unnamed then FM.queueNames(ForeverTradePlan.unnamed) end
end)
