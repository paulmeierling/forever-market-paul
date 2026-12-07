-- ForeverMarket: the window. Tabs: Plan (ideas for the house you're at), Sell (what to do with your bags),
-- P&L (wins and losses by strategy, recent trades, open positions), Gold (account gold over time).
-- Opens next to the auction house (toggle with /fm auto), or any time with /fm.

local money = FM.money
local ROWS, ROW_H = 16, 18
local GREEN, RED, GREY, GOLD = "|cff3fd34f", "|cffff5a4a", "|cff9d9d9d", "|cffffd100"

local function color(c) if not c then return GREY .. "-|r" end; return (c >= 0 and GREEN or RED) .. money(c, true) .. "|r" end
local function pct(x) return x and ("%d%%"):format(math.floor(x * 100 + 0.5)) or "-" end
local HOUSE_NAME = { alliance = "Alliance", horde = "Horde", blackwater = "Booty Bay" }
local TYPE_NAME = { vendor = "Vendor", flip = "Flip", gap = "Gap", craft = "Craft" }

-- frame ------------------------------------------------------------------------------------------------
local W, H = 560, 470
local frame = CreateFrame("Frame", "ForeverMarketFrame", UIParent, BackdropTemplateMixin and "BackdropTemplate" or nil)
frame:SetSize(W, H)
frame:SetPoint("CENTER")
frame:SetFrameStrata("HIGH")
frame:SetMovable(true); frame:EnableMouse(true); frame:RegisterForDrag("LeftButton")
frame:SetScript("OnDragStart", frame.StartMoving); frame:SetScript("OnDragStop", frame.StopMovingOrSizing)
frame:SetClampedToScreen(true)
if frame.SetBackdrop then
  frame:SetBackdrop({ bgFile = "Interface\\DialogFrame\\UI-DialogBox-Background-Dark", edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border",
                      tile = true, tileSize = 16, edgeSize = 14, insets = { left = 3, right = 3, top = 3, bottom = 3 } })
  frame:SetBackdropColor(0.05, 0.05, 0.07, 0.96)
end
frame:Hide()
tinsert(UISpecialFrames, "ForeverMarketFrame")

local title = frame:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
title:SetPoint("TOPLEFT", 12, -10); title:SetText("ForeverMarket")
local badge = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
badge:SetPoint("TOPRIGHT", -34, -14)
local closeBtn = CreateFrame("Button", nil, frame, "UIPanelCloseButton")
closeBtn:SetPoint("TOPRIGHT", -2, -2)

local sub = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
sub:SetPoint("TOPLEFT", 12, -58); sub:SetPoint("RIGHT", -12, 0); sub:SetJustifyH("LEFT")

local footer = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
footer:SetPoint("BOTTOMLEFT", 12, 10); footer:SetPoint("RIGHT", -12, 0); footer:SetJustifyH("LEFT")

-- tabs
local tabs, current = {}, "plan"
local function makeTab(key, label, x)
  local b = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
  b:SetSize(84, 22); b:SetPoint("TOPLEFT", x, -32); b:SetText(label)
  b:SetScript("OnClick", function() current = key; FM.refresh() end)
  tabs[key] = b
end
makeTab("plan", "Plan", 10); makeTab("sell", "Sell", 96); makeTab("pnl", "P&L", 182); makeTab("gold", "Gold", 268)
local scanBtn = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
scanBtn:SetSize(84, 22); scanBtn:SetPoint("TOPLEFT", 354, -32); scanBtn:SetText("Full scan")
scanBtn:SetScript("OnClick", function() if FM.fullScan then FM.fullScan() end end)

-- period selector for P&L
local period = 30
local periodBtns = {}
for i, p in ipairs({ { 7, "7d" }, { 30, "30d" }, { nil, "All" } }) do
  local b = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
  b:SetSize(44, 20); b:SetPoint("TOPRIGHT", -12 - (3 - i) * 46, -33); b:SetText(p[2])
  b:SetScript("OnClick", function() period = p[1]; FM.refresh() end)
  periodBtns[#periodBtns + 1] = b
end

-- rows: columns of font strings, scroll with the mouse wheel
local cols = {}
local rows, offset, data = {}, 0, {}
local header = CreateFrame("Frame", nil, frame)
header:SetPoint("TOPLEFT", 10, -76); header:SetSize(W - 20, ROW_H)
local function setColumns(spec)
  cols = spec
  for _, r in ipairs(rows) do for i = 1, 9 do r.fs[i]:SetText("") end end
  for i = 1, 9 do header.fs[i]:SetText("") end
  for i, c in ipairs(spec) do
    for _, r in ipairs({ header, unpack(rows) }) do
      local fs = r.fs[i]
      fs:ClearAllPoints(); fs:SetPoint("LEFT", c.x, 0); fs:SetWidth(c.w); fs:SetJustifyH(c.right and "RIGHT" or "LEFT")
    end
    header.fs[i]:SetText(GOLD .. c.label .. "|r")
  end
end
header.fs = {}
for i = 1, 9 do header.fs[i] = header:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall"); header.fs[i]:SetWordWrap(false) end
for r = 1, ROWS do
  local row = CreateFrame("Button", nil, frame)
  row:SetSize(W - 20, ROW_H); row:SetPoint("TOPLEFT", 10, -76 - r * ROW_H)
  row.hl = row:CreateTexture(nil, "HIGHLIGHT"); row.hl:SetAllPoints(); row.hl:SetColorTexture(1, 1, 1, 0.08)
  row.fs = {}
  for i = 1, 9 do row.fs[i] = row:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall"); row.fs[i]:SetWordWrap(false) end
  row:SetScript("OnClick", function(self) if self.onClick then self.onClick() end end)
  row:SetScript("OnEnter", function(self)
    if self.item then GameTooltip:SetOwner(self, "ANCHOR_RIGHT"); GameTooltip:SetItemByID(self.item)
      if self.note then GameTooltip:AddLine(self.note, 1, 1, 1, true) end; GameTooltip:Show() end
  end)
  row:SetScript("OnLeave", function() GameTooltip:Hide() end)
  rows[r] = row
end
frame:EnableMouseWheel(true)
frame:SetScript("OnMouseWheel", function(_, d) offset = math.max(0, math.min(math.max(0, #data - ROWS), offset - d * 3)); FM.draw() end)

-- gold chart (Gold tab)
local chart = CreateFrame("Frame", nil, frame)
chart:SetPoint("BOTTOMLEFT", 14, 40); chart:SetSize(W - 28, 150)
chart.bars, chart.labels = {}, {}
for i = 1, 30 do
  local t = chart:CreateTexture(nil, "ARTWORK"); t:SetColorTexture(1, 0.82, 0, 0.8); chart.bars[i] = t
end
chart.min = chart:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall"); chart.min:SetPoint("BOTTOMLEFT", 0, -14)
chart.max = chart:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall"); chart.max:SetPoint("TOPLEFT", 0, 14)
chart:Hide()

-- live check: what the search you just ran means for the idea
local live = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
live:SetPoint("BOTTOMLEFT", 12, 26); live:SetPoint("RIGHT", -12, 0); live:SetJustifyH("LEFT")

-- drawing -------------------------------------------------------------------------------------------------
function FM.draw()
  for r = 1, ROWS do
    local row, d = rows[r], data[r + offset]
    for i = 1, 9 do row.fs[i]:SetText(d and d.cells[i] or "") end
    row.item, row.note, row.onClick = d and d.item, d and d.note, d and d.onClick
    row:EnableMouse(d ~= nil)
  end
end

local function searchAH(item)
  local name = FM.itemName(item)
  local ok = false
  if AuctionHouseFrame and AuctionHouseFrame:IsShown() and AuctionHouseFrame.SearchBar then
    ok = pcall(function()
      if AuctionHouseFrame.SetDisplayMode and AuctionHouseFrameDisplayMode then AuctionHouseFrame:SetDisplayMode(AuctionHouseFrameDisplayMode.Buy) end
      AuctionHouseFrame.SearchBar.SearchBox:SetText(name)
      AuctionHouseFrame.SearchBar:StartSearch()
    end)
  end
  if not ok then FM.say("search the auction house for: " .. name) end
end

local function planRows()
  local house = FM.house()
  local list = FM.ideasFor(house)
  setColumns({ { label = "Type", x = 0, w = 40 }, { label = "Item", x = 42, w = 150 }, { label = "Buy at most", x = 194, w = 70, right = true },
               { label = "Qty", x = 266, w = 30, right = true }, { label = "Sell in", x = 302, w = 62 }, { label = "Target", x = 366, w = 62, right = true },
               { label = "Profit", x = 430, w = 64, right = true }, { label = "Days", x = 498, w = 40, right = true } })
  local out = {}
  for _, i in ipairs(list) do
    out[#out + 1] = { item = i.item, note = i.why, onClick = function() FM.selected = i; searchAH(i.item) end,
      cells = { TYPE_NAME[i.type] or i.type, FM.itemName(i.item), i.buyMax and money(i.buyMax) or "-", tostring(i.qty or ""),
                HOUSE_NAME[i.sellHouse] or i.sellHouse, money(i.target), color(i.profit), i.days and ("%.1f"):format(i.days) or "-" } }
  end
  local p = FM.plan()
  sub:SetText(("At the %s auction house. %d ideas here%s. Click an idea to search it."):format(HOUSE_NAME[house] or house, #out,
    p and p.bankroll and (", sized for a bankroll of " .. money(p.bankroll)) or ""))
  if #out == 0 then out[1] = { cells = { "", p and "No ideas for this house right now." or "No plan loaded: the pipeline writes TradePlan.lua, then /reload." } } end
  return out
end

local function sellRows()
  local house, c = FM.house(), FM.char()
  setColumns({ { label = "Item", x = 0, w = 160 }, { label = "Qty", x = 162, w = 34, right = true }, { label = "Here", x = 200, w = 66, right = true },
               { label = "Best house", x = 272, w = 70 }, { label = "Best", x = 344, w = 66, right = true }, { label = "Vendor", x = 412, w = 56, right = true },
               { label = "Your cost", x = 470, w = 66, right = true } })
  local out, lots = {}, FM.db().book.lots
  for id, q in pairs(c.bags or {}) do
    local prices = FM.price(id)
    local n = FM.db().names[id]
    local vendor = n and n.s or 0
    local here = prices and prices[house] and prices[house].f
    local best, bestH = nil, nil
    for h, x in pairs(prices or {}) do
      local net = x.f and x.f * (h == "blackwater" and 0.85 or 0.95)
      if net and (h ~= "horde" or (FM.plan() and FM.plan().reachHorde)) and (not best or net > best) then best, bestH = net, h end
    end
    if here or vendor > 0 then
      local cost
      for _, l in ipairs(lots[id] or {}) do cost = (cost or 0) + l.q * l.unit end
      local lotQ = 0; for _, l in ipairs(lots[id] or {}) do lotQ = lotQ + l.q end
      local value = math.max((best or 0), vendor) * q
      local action = (best and best > vendor * 1.1) and HOUSE_NAME[bestH] or "Vendor"
      out[#out + 1] = { item = id, value = value,
        note = ("Sell %s. Net per unit after the cut: %s"):format(action, money(best or vendor)),
        cells = { FM.itemName(id), tostring(q), here and money(here) or "-", best and (HOUSE_NAME[bestH] or bestH) or "Vendor",
                  best and money(best) or "-", vendor > 0 and money(vendor) or "-", cost and money(cost / math.max(1, lotQ)) or GREY .. "none|r" } }
    end
  end
  table.sort(out, function(a, b) return a.value > b.value end)
  sub:SetText("Your bags on this character: best place to sell each item (net of the AH cut) against the vendor price.")
  if #out == 0 then out[1] = { cells = { "Nothing with a known price in your bags." } } end
  return out
end

local function pnlRows()
  local by, total = FM.bookStats(period)
  setColumns({ { label = "Strategy", x = 0, w = 90 }, { label = "Trades", x = 92, w = 44, right = true }, { label = "Win rate", x = 140, w = 56, right = true },
               { label = "Profit", x = 200, w = 76, right = true }, { label = "Invested", x = 280, w = 76, right = true },
               { label = "ROI", x = 360, w = 48, right = true }, { label = "Avg hold", x = 412, w = 60, right = true } })
  local out = {}
  local keys = {}
  for k in pairs(by) do keys[#keys + 1] = k end
  table.sort(keys, function(a, b) return by[a].profit > by[b].profit end)
  local function line(name, s, note)
    local decided = s.wins + s.losses
    return { note = note, cells = { name, tostring(s.n), decided > 0 and pct(s.wins / decided) or "-", color(s.profit), money(s.cost),
                                    s.cost > 0 and pct(s.profit / s.cost) or "-", s.holdN > 0 and ("%.1fd"):format(s.hold / s.holdN / 86400) or "-" } }
  end
  for _, k in ipairs(keys) do
    out[#out + 1] = line(k == "own stock" and "Own stock" or (TYPE_NAME[k] or k), by[k],
      k == "own stock" and "Sales of items with no recorded cost (looted, farmed, or bought before tracking). Not counted in the total." or nil)
  end
  out[#out + 1] = line(GOLD .. "Total|r", total, "All trades except own stock.")
  local open, ocost, ovalue = FM.bookOpen()
  out[#out + 1] = { cells = { "" } }
  out[#out + 1] = { note = "Items you bought or crafted and still hold, valued at the plan's fair value after the 5% cut.",
    cells = { GOLD .. "Open|r", tostring(#open), "", color(ovalue - ocost), money(ocost), ocost > 0 and pct((ovalue - ocost) / ocost) or "-", "unrealized" } }
  out[#out + 1] = { cells = { "" } }
  out[#out + 1] = { cells = { GOLD .. "Recent trades|r" } }
  local trades = FM.db().book.trades
  for i = #trades, math.max(1, #trades - 40), -1 do
    local t = trades[i]
    out[#out + 1] = { item = t.item,
      note = ("%s x%s: cost %s, fees %s, received %s (%s), held %s"):format(t.name or "?", t.qty, money(t.cost), money(t.fees or 0),
        money(t.proceeds), t.channel or "?", t.hold and ("%.1f days"):format(t.hold / 86400) or "-"),
      cells = { date("%m-%d", t.at), (t.name or "?") .. (t.qty > 1 and (" x" .. t.qty) or ""), "", color(t.profit), money((t.cost or 0) + (t.fees or 0)),
                t.roi and pct(t.roi) or "-", TYPE_NAME[t.tag] or t.tag } }
  end
  sub:SetText(("Closed trades over %s. A win is a sale above its cost plus fees. Hover a row for details."):format(period and (period .. " days") or "all time"))
  return out
end

local function goldRows()
  setColumns({ { label = "Character", x = 0, w = 200 }, { label = "Gold", x = 204, w = 90, right = true }, { label = "Updated", x = 300, w = 120 } })
  local out = {}
  for k, c in pairs(FM.db().chars) do
    if c.money then out[#out + 1] = { v = c.money, cells = { k, money(c.money), c.moneyAt and date("%m-%d %H:%M", c.moneyAt) or "" } } end
  end
  table.sort(out, function(a, b) return a.v > b.v end)
  local _, total = FM.bookStats(30)
  sub:SetText(("Account gold %s. Change: day %s, week %s, month %s. Trading profit this month: %s."):format(money(FM.goldNow()),
    color(FM.goldChange(1)), color(FM.goldChange(7)), color(FM.goldChange(30)), color(total.profit)))
  -- chart: 30 daily closes
  local s = FM.goldSeries(30)
  local lo, hi
  for _, x in ipairs(s) do if x.v then lo = math.min(lo or x.v, x.v); hi = math.max(hi or x.v, x.v) end end
  local bw = (chart:GetWidth() - 30) / 30
  for i, x in ipairs(s) do
    local b = chart.bars[i]
    b:ClearAllPoints()
    local h = (x.v and hi and hi > lo) and (8 + (x.v - lo) / (hi - lo) * 130) or (x.v and 70 or 1)
    b:SetPoint("BOTTOMLEFT", (i - 1) * (bw + 1), 0); b:SetSize(bw, h)
  end
  chart.min:SetText(lo and ("low " .. money(lo)) or ""); chart.max:SetText(hi and ("high " .. money(hi) .. "   (last 30 days, daily close)") or "")
  return out
end

function FM.refresh()
  if not frame:IsShown() then return end
  for k, b in pairs(tabs) do if k == current then b:LockHighlight() else b:UnlockHighlight() end end
  for _, b in ipairs(periodBtns) do b:SetShown(current == "pnl") end
  scanBtn:SetShown(current == "plan")
  chart:SetShown(current == "gold")
  live:SetShown(current == "plan")
  local age = FM.planAgeText()
  badge:SetText((FM.planStale() and RED or GREEN) .. "Plan " .. age .. "|r")
  offset = 0
  local ok, res = pcall(({ plan = planRows, sell = sellRows, pnl = pnlRows, gold = goldRows })[current])
  if ok then data = res else data = { { cells = { RED .. "error: " .. tostring(res) .. "|r" } } }; FM.logError("ui " .. current, res) end
  if current == "gold" then while #data > 6 do table.remove(data) end end
  footer:SetText(GREY .. "/fm toggles  |  /fm auto: open with the AH  |  data saves on /reload or logout|r")
  FM.draw()
end

function FM.toggle(tab)
  if tab then current = tab; frame:Show(); FM.refresh(); return end
  if frame:IsShown() then frame:Hide() else frame:Show(); FM.refresh() end
end

-- live check after a search ----------------------------------------------------------------------------------
function FM.onSpot(item, rows, kind)
  local idea
  for _, i in ipairs(FM.ideasForItem(item)) do if i.buyHouse == FM.house() then idea = i; break end end
  if not idea or not idea.buyMax then
    local fair = FM.fair(item, FM.house())
    live:SetText(fair and (("%s: cheapest %s, fair value here %s."):format(FM.itemName(item), money(rows[1] and rows[1].unit), money(fair))) or "")
    return
  end
  local q, cost = 0, 0
  for _, r in ipairs(rows) do
    if r.unit <= idea.buyMax and q < (idea.qty or 1) then
      local take = math.min(r.qty or 1, (idea.qty or 1) - q)
      q, cost = q + take, cost + take * r.unit
    end
  end
  local cut = idea.sellHouse == "blackwater" and 0.85 or 0.95
  local profit = q * idea.target * cut - cost
  if q > 0 then
    live:SetText(("%sLive:|r %s of %s at or under %s now, cost %s, expected profit %s selling in %s at %s."):format(GREEN, q, idea.qty or 1,
      money(idea.buyMax), money(cost), color(profit), HOUSE_NAME[idea.sellHouse] or idea.sellHouse, money(idea.target)))
  else
    live:SetText(("%sLive:|r nothing at or under %s any more (cheapest %s). The idea has gone."):format(RED, money(idea.buyMax), money(rows[1] and rows[1].unit)))
  end
end

-- opening the auction house ------------------------------------------------------------------------------------
local lastOpen = 0
function FM.onAuctionOpen()
  if GetTime() - lastOpen < 5 then return end
  lastOpen = GetTime()
  local house = FM.house()
  local ideas = FM.ideasFor(house)
  local msg = ("%s auction house: %d ideas (plan %s)."):format(HOUSE_NAME[house] or house, #ideas, FM.planAgeText())
  if ideas[1] then msg = msg .. (" Top: %s %s, profit %s."):format(TYPE_NAME[ideas[1].type] or ideas[1].type, FM.itemName(ideas[1].item), money(ideas[1].profit)) end
  if FM.planStale() then msg = msg .. " " .. RED .. "Plan is stale: /reload after the pipeline runs.|r" end
  FM.say(msg)
  if FM.db().settings.autoOpen then
    current = "plan"
    frame:ClearAllPoints()
    if AuctionHouseFrame and AuctionHouseFrame:IsShown() then frame:SetPoint("TOPLEFT", AuctionHouseFrame, "TOPRIGHT", 4, 0) else frame:SetPoint("CENTER") end
    frame:Show(); FM.refresh()
  end
end
local hider = CreateFrame("Frame")
for _, ev in ipairs({ "AUCTION_HOUSE_CLOSED", "PLAYER_INTERACTION_MANAGER_FRAME_HIDE" }) do pcall(hider.RegisterEvent, hider, ev) end
hider:SetScript("OnEvent", function(_, ev, t)
  if ev == "AUCTION_HOUSE_CLOSED" or (Enum and Enum.PlayerInteractionType and t == Enum.PlayerInteractionType.Auctioneer) then
    if FM.db().settings.autoOpen and current == "plan" then frame:Hide() end
  end
end)

function FM.onTrade(t)
  if frame:IsShown() and current == "pnl" then FM.refresh() end
  if t.tag ~= "own stock" then
    FM.say(("trade closed: %s x%d, %s (%s)."):format(t.name or "?", math.floor(t.qty), color(t.profit), TYPE_NAME[t.tag] or t.tag))
  end
end

-- tooltips -------------------------------------------------------------------------------------------------------
local function addLines(tt, item)
  if not item then return end
  local prices = FM.price(item)
  if prices then
    local parts = {}
    for _, h in ipairs({ "alliance", "blackwater", "horde" }) do
      local x = prices[h]
      if x and x.f then parts[#parts + 1] = ("%s %s%s"):format(HOUSE_NAME[h], money(x.f), x.s and ("|cff9d9d9d (%s/day)|r"):format(x.s) or "") end
    end
    if #parts > 0 then tt:AddLine("|cff33ff99FM fair:|r " .. table.concat(parts, ", "), 1, 1, 1, true) end
  end
  for _, i in ipairs(FM.ideasForItem(item)) do
    tt:AddLine(("|cff33ff99FM idea:|r %s: buy in %s up to %s, sell in %s at %s (%s)"):format(TYPE_NAME[i.type] or i.type, HOUSE_NAME[i.buyHouse] or i.buyHouse,
      money(i.buyMax), HOUSE_NAME[i.sellHouse] or i.sellHouse, money(i.target), money(i.profit, true)), 1, 1, 1, true)
    break
  end
  local lots = FM.db().book.lots[item]
  if lots and #lots > 0 then
    local q, c = 0, 0
    for _, l in ipairs(lots) do q, c = q + l.q, c + l.q * l.unit end
    tt:AddLine(("|cff33ff99FM your cost:|r %s each (%s held)"):format(money(c / q), q), 1, 1, 1)
  end
end
if TooltipDataProcessor and Enum and Enum.TooltipDataType and Enum.TooltipDataType.Item then
  TooltipDataProcessor.AddTooltipPostCall(Enum.TooltipDataType.Item, function(tt, d)
    if tt == GameTooltip or tt == ItemRefTooltip then FM.guard("tooltip", addLines, tt, d and d.id) end
  end)
elseif GameTooltip and GameTooltip.HookScript then
  GameTooltip:HookScript("OnTooltipSetItem", function(tt)
    local _, link = tt:GetItem(); FM.guard("tooltip", addLines, tt, FM.idFromLink(link))
  end)
end
