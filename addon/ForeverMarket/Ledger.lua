-- ForeverMarket: money ledger and trade capture (ported from Forever Item Export 1.6, feeding the trade book).
--   ledger.cash    every gold change with what caused it (auction, vendor, mail, trade, trainer, repair, taxi...)
--   ledger.events  vendor buys and sales, auction posts/cancels/buys, trades, crafts, mail sent
--   ledger.owned   your active auctions; ledger.posts deposits of listings still out; ledger.bids open bids
--   mail           auction invoices and mail received (deduplicated)

local say, idFromLink, guard, now = FM.say, FM.idFromLink, FM.guard, FM.now
local MAX_CASH, MAX_EVENTS = 30000, 30000
local PENDING_WINDOW, CLOSE_GRACE = 4, 3

local function L()
  local l = FM.db().ledger
  l.posts, l.bids = l.posts or {}, l.bids or {}
  return l
end

local function event(kind, rec)
  rec.kind, rec.at, rec.character, rec.house = kind, time(), FM.charKey(), FM.house()
  FM.push(L().events, rec, MAX_EVENTS)
  return rec
end

-- which window is open --------------------------------------------------------------------------
local context, lastContext, lastClosedAt = nil, nil, 0
local function open(ctx) context = ctx end
local function close(ctx) if context == ctx then lastContext, lastClosedAt, context = ctx, now(), nil end end
local function currentContext()
  if context then return context end
  if lastContext and now() - lastClosedAt <= CLOSE_GRACE then return lastContext end
  return "other"
end
FM.context = currentContext

-- actions waiting for the gold change they cause -----------------------------------------------------
local pending = {}
local function expect(kind, detail) pending[#pending + 1] = { kind = kind, detail = detail, at = now() } end
local function takePending(sign)
  local t = now()
  for i = 1, #pending do
    local p = pending[i]
    if p and t - p.at <= PENDING_WINDOW and ((sign < 0 and p.kind ~= "trade_in") or (sign > 0 and p.kind == "trade_in")) then
      table.remove(pending, i); return p
    end
  end
  for i = #pending, 1, -1 do if t - pending[i].at > PENDING_WINDOW then table.remove(pending, i) end end
end

local function tagFor(item, unit)
  local idea, kind = FM.ideaForBuy(item, FM.house(), unit)
  if idea then return kind or idea.type, idea.id end
  return "manual", nil
end

-- bags (for vendor sales) ------------------------------------------------------------------------
local function carriedCounts()
  local out, C = {}, C_Container
  local slotsF = (C and C.GetContainerNumSlots) or GetContainerNumSlots
  for bag = 0, (NUM_TOTAL_EQUIPPED_BAG_SLOTS or NUM_BAG_SLOTS or 4) do
    local ok, n = pcall(slotsF, bag)
    for slot = 1, (ok and n or 0) do
      local id, count
      if C and C.GetContainerItemInfo then
        local info = C.GetContainerItemInfo(bag, slot)
        if info then id, count = info.itemID, info.stackCount end
      elseif GetContainerItemInfo then
        local _, c, _, _, _, _, link = GetContainerItemInfo(bag, slot)
        id, count = idFromLink(link), c
      end
      if id then out[id] = (out[id] or 0) + (count or 1) end
    end
  end
  return out
end
local bagSnap, saleWaiting
local function bagsLost(before, after)
  local lost = {}
  for id, q in pairs(before or {}) do
    local d = q - ((after or {})[id] or 0)
    if d > 0 then lost[#lost + 1] = { itemID = id, count = d } end
  end
  return lost
end

local function recordVendorSale(gold, lost)
  local items, totalValue = {}, 0
  for _, x in ipairs(lost) do
    FM.itemName(x.itemID)
    local n = FM.db().names[x.itemID]
    local v = (n and n.s or 0) * x.count
    items[#items + 1] = { itemID = x.itemID, count = x.count, value = v }
    totalValue = totalValue + v
  end
  event("vendor_sell", { gold = gold, items = items })
  for _, x in ipairs(items) do
    local share = totalValue > 0 and gold * x.value / totalValue or gold / #items
    FM.bookDispose(x.itemID, x.count, share, "vendor", 0)
  end
end

-- money -------------------------------------------------------------------------------------------
local lastMoney
FM.leaving = false
local function onMoney()
  if FM.leaving then return end
  local m = GetMoney()
  if not m then return end
  if not lastMoney then lastMoney = m; return end
  local delta = m - lastMoney
  lastMoney = m
  if delta == 0 then return end
  local ctx = currentContext()
  local p = takePending(delta)
  local rec = { at = time(), character = FM.charKey(), delta = delta, balance = m, context = ctx, house = FM.house() }
  if p then
    rec.action = p.kind
    local d = p.detail
    if p.kind == "vendor_buy" and d then
      d.paid = -delta
      local tag, idea = tagFor(d.itemID, -delta / math.max(1, d.count or 1))
      FM.bookAcquire(d.itemID, d.count, -delta / math.max(1, d.count or 1), "vendor", tag, idea)
    elseif p.kind == "ah_post" and d then
      d.deposit = -delta
      local posts = L().posts
      if d.itemID then
        posts[d.itemID] = posts[d.itemID] or {}
        table.insert(posts[d.itemID], { dep = -delta, at = time(), unit = d.unitPrice, count = d.count, name = d.name })
      end
    elseif p.kind == "ah_buy" and d then
      d.paid = -delta
      local unit = -delta / math.max(1, d.count or 1)
      local tag, idea = tagFor(d.itemID, unit)
      d.tag = tag
      FM.bookAcquire(d.itemID, d.count or 1, unit, "ah", tag, idea)
    end
  elseif ctx == "merchant" and delta > 0 then
    local after = carriedCounts()
    local lost = bagsLost(bagSnap, after)
    bagSnap = after
    if #lost > 0 then guard("vendor sell", recordVendorSale, delta, lost); rec.action = "vendor_sell"
    else saleWaiting = { gold = delta, at = now(), cash = rec } end
  elseif ctx == "merchant" then
    rec.action = "vendor_other"
  end
  FM.push(L().cash, rec, MAX_CASH)
  if FM.goldChanged then FM.goldChanged() end
end

-- vendor buys ---------------------------------------------------------------------------------------
local function merchantInfo(i)
  if C_MerchantFrame and C_MerchantFrame.GetItemInfo then
    local t = C_MerchantFrame.GetItemInfo(i)
    if t then return t.name, t.price, t.stackCount end
  end
  if GetMerchantItemInfo then local name, _, price, q = GetMerchantItemInfo(i); return name, price, q end
end
local function onBuyMerchant(index, quantity)
  local name, price, stack = merchantInfo(index)
  local id = idFromLink(GetMerchantItemLink and GetMerchantItemLink(index))
  stack = (stack and stack > 0) and stack or 1
  quantity = quantity or stack
  local rec = event("vendor_buy", { itemID = id, name = name, count = quantity, expected = price and math.floor(price / stack * quantity + 0.5) })
  expect("vendor_buy", rec)
end

-- auction house --------------------------------------------------------------------------------------
local function itemIDFromLocation(loc)
  if loc and C_Item and C_Item.GetItemID then
    local ok, id = pcall(C_Item.GetItemID, loc)
    if ok then return id end
  end
end
local function rememberName(loc, id)
  if not (loc and id and C_Item and C_Item.GetItemName) then return nil end
  local ok, name = pcall(C_Item.GetItemName, loc)
  if ok and name then FM.db().nameToID[name] = id end
  return ok and name or nil
end

local function onPostCommodity(loc, duration, quantity, unitPrice)
  local id = itemIDFromLocation(loc)
  rememberName(loc, id)
  expect("ah_post", event("ah_post", { itemID = id, count = quantity, unitPrice = unitPrice, duration = duration, commodity = true }))
end
local function onPostItem(loc, duration, quantity, bid, buyout)
  -- Forever: buyout passed to PostItem is per unit, even for stacks
  local id = itemIDFromLocation(loc)
  local name = rememberName(loc, id)
  local q = (quantity and quantity > 0) and quantity or 1
  expect("ah_post", event("ah_post", { itemID = id, name = name, count = q, unitPrice = buyout, bid = bid, duration = duration }))
end
local function onCancel(auctionID)
  local o = L().owned[tostring(auctionID)]
  local rec = event("ah_cancel", { auctionID = auctionID, itemID = o and o.itemID, count = o and o.count, unitPrice = o and o.unitPrice })
  expect("ah_cancel", rec)
  local posts = o and L().posts[o.itemID]
  if posts and #posts > 0 then
    local p = table.remove(posts, 1)
    FM.bookLostDeposit(o.itemID, p.dep)
    rec.depositLost = p.dep
  end
end
local function onConfirmCommodities(itemID, quantity)
  expect("ah_buy", event("ah_buy", { itemID = itemID, count = quantity, commodity = true }))
end
local function onPlaceBid(auctionID, amount)
  local id, q, buyout
  if C_AuctionHouse and C_AuctionHouse.GetAuctionInfoByID then
    local ok, info = pcall(C_AuctionHouse.GetAuctionInfoByID, auctionID)
    if ok and info then id, q, buyout = info.itemKey and info.itemKey.itemID, info.quantity, info.buyoutAmount end
  end
  q = q or 1
  if buyout and amount and amount < buyout then
    -- a bid, not a buyout: the item is only yours if you win; booked when the "won" invoice arrives
    local rec = event("ah_bid", { auctionID = auctionID, itemID = id, count = q, amount = amount })
    if id then L().bids[id] = L().bids[id] or {}; table.insert(L().bids[id], { amount = amount, count = q, at = time() }) end
    expect("ah_bid", rec)
  else
    expect("ah_buy", event("ah_buy", { auctionID = auctionID, itemID = id, count = q, bidOrBuyout = amount }))
  end
end
local function captureOwned()
  local AH = C_AuctionHouse
  if not (AH and AH.GetNumOwnedAuctions) then return end
  local owned, me = {}, FM.charKey()
  for i = 1, AH.GetNumOwnedAuctions() do
    local a = AH.GetOwnedAuctionInfo(i)
    if a and a.auctionID then
      owned[tostring(a.auctionID)] = { itemID = a.itemKey and a.itemKey.itemID, count = a.quantity or 1, unitPrice = a.buyoutAmount,
                                       status = a.status, timeLeft = a.timeLeftSeconds, seenAt = time(), character = me, house = FM.house() }
    end
  end
  local l = L()
  for k, v in pairs(l.owned) do if v.character == me and v.house == FM.house() and not owned[k] then l.owned[k] = nil end end
  for k, v in pairs(owned) do l.owned[k] = v end
end

-- mail: auction invoices are where sales show up ---------------------------------------------------------
local AH_SUBJECT = { "^Auction successful", "^Auction won", "^Auction expired", "^Auction cancelled", "^Outbid", "^Sale Pending" }
local function isAuctionMail(sender, subject)
  if sender and sender:find("Auction House") then return true end
  for _, p in ipairs(AH_SUBJECT) do if subject and subject:find(p) then return true end end
end
local function attachments(i)
  local list = {}
  for a = 1, (ATTACHMENTS_MAX_RECEIVE or 16) do
    local id = idFromLink(GetInboxItemLink and GetInboxItemLink(i, a))
    if id then
      local count = GetInboxItem and select(4, GetInboxItem(i, a)) or 1
      list[#list + 1] = { itemID = id, count = count or 1 }
    end
  end
  return list
end

local function idForInvoice(rec)
  local id = FM.idForName(rec.item)
  if id then return id end
  local each = rec.price and rec.count and rec.count > 0 and rec.price / rec.count
  for itemID, posts in pairs(L().posts) do         -- a listing of ours with this exact name, else this exact price
    for _, p in ipairs(posts) do if p.name and p.name == rec.item then return itemID end end
  end
  for itemID, posts in pairs(L().posts) do
    for _, p in ipairs(posts) do if each and p.unit and math.abs(p.unit - each) < 1 then return itemID end end
  end
end

local function bookInvoice(rec, sender)
  local id = idForInvoice(rec)
  if id and rec.item then FM.db().nameToID[rec.item] = id end
  rec.itemID = id
  if rec.kind == "seller" and id then
    local cut = rec.ahCut or 0
    local posts = L().posts[id]
    if posts and #posts > 0 then          -- the deposit of the listing that sold came back
      local hit = 1
      for i, p in ipairs(posts) do if p.dep == rec.deposit then hit = i; break end end
      table.remove(posts, hit)
    end
    FM.bookDispose(id, rec.count or 1, (rec.price or 0) - cut, "ah", cut, { invoiceHouse = rec.house })
  elseif rec.kind == "buyer" and id then
    local bids = L().bids[id]
    if bids and #bids > 0 then            -- a bid you won (buyouts were booked when you paid)
      local b = table.remove(bids, 1)
      local tag, idea = tagFor(id, (rec.price or b.amount) / math.max(1, rec.count or b.count))
      FM.bookAcquire(id, rec.count or b.count, (rec.price or b.amount) / math.max(1, rec.count or b.count), "bid", tag, idea)
    end
  end
end

local function captureMail()
  if not GetInboxNumItems then return end
  local d, who, t = FM.db(), FM.charKey(), time()
  for i = 1, GetInboxNumItems() do
    local _, _, sender, subject, money, cod, daysLeft, hasItem = GetInboxHeaderInfo(i)
    local life = math.max(30, math.ceil(daysLeft or 30))
    local arrived = daysLeft and math.floor((t - (life - daysLeft) * 86400) / 3600) * 3600 or 0
    local rec
    local invoiceType, itemName, otherPlayer, bid, buyout, deposit, consignment, _, _, _, count
    if GetInboxInvoiceInfo then
      invoiceType, itemName, otherPlayer, bid, buyout, deposit, consignment, _, _, _, count = GetInboxInvoiceInfo(i)
    end
    if invoiceType then
      -- price is the total for the stack; Forever puts the stack count in the buyout field
      local n = count or ((buyout and buyout > 0 and buyout < 1000 and buyout ~= bid) and buyout) or 1
      rec = { kind = invoiceType, item = itemName, count = n, price = bid, deposit = deposit, ahCut = consignment, money = money, other = otherPlayer }
    elseif isAuctionMail(sender, subject) then
      local items = attachments(i)
      if #items > 0 or (money and money > 0) then rec = { kind = "ah_return", subject = subject, items = items, money = money } end
    else
      local items = hasItem and attachments(i) or {}
      if #items > 0 or (money and money > 0) or (cod and cod > 0) then
        rec = { kind = FM.isOwnCharacter(sender) and "transfer_in" or "mail_in", from = sender, subject = subject, items = items, money = money, cod = cod }
      end
    end
    if rec then
      rec.arrivedAt, rec.character, rec.house = arrived, who, FM.house()
      local itemKey = rec.item or ""
      for _, it in ipairs(rec.items or {}) do itemKey = itemKey .. it.itemID .. "x" .. (it.count or 1) .. "," end
      local key = table.concat({ who, rec.kind, itemKey, tostring(rec.count or ""), tostring(rec.price or rec.money or ""), tostring(sender or ""), tostring(arrived) }, "|")
      if not d.mail[key] then
        rec.firstSeen = t
        d.mail[key] = rec
        if invoiceType then guard("book invoice", bookInvoice, rec, sender)
        elseif rec.kind == "ah_return" and subject and subject:find("^Auction expired") then
          for _, it in ipairs(rec.items) do
            local posts = L().posts[it.itemID]
            if posts and #posts > 0 then FM.bookLostDeposit(it.itemID, table.remove(posts, 1).dep) end
          end
        end
      end
    end
  end
end

-- trades with other players ---------------------------------------------------------------------------
local trade, tradeDone
local SLOTS = MAX_TRADABLE_ITEMS or 6
local function tradeSide(linkF, infoF)
  local items = {}
  for i = 1, SLOTS do
    local id = idFromLink(linkF and linkF(i))
    if id then
      local name, _, count = nil, nil, 1
      if infoF then name, _, count = infoF(i) end
      items[#items + 1] = { itemID = id, name = name, count = count or 1 }
    end
  end
  return items
end
local function refreshTrade()
  if not trade then return end
  trade.gave = tradeSide(GetTradePlayerItemLink, GetTradePlayerItemInfo)
  trade.got = tradeSide(GetTradeTargetItemLink, GetTradeTargetItemInfo)
  trade.gaveMoney = GetPlayerTradeMoney and GetPlayerTradeMoney() or 0
  trade.gotMoney = GetTargetTradeMoney and GetTargetTradeMoney() or 0
  if not trade.partner or trade.partner == "" then trade.partner = UnitName("NPC") end
end
local function finishTrade(confirmed)
  if not trade or tradeDone then return end
  tradeDone = true
  local t = trade
  local internal = FM.isOwnCharacter(t.partner)
  local rec = event("trade", { partner = t.partner, internal = internal, gave = t.gave, got = t.got, gaveMoney = t.gaveMoney, gotMoney = t.gotMoney, confirmed = confirmed })
  local net = (t.gotMoney or 0) - (t.gaveMoney or 0)
  if net ~= 0 then expect(net > 0 and "trade_in" or "trade", rec) end
  if internal or not confirmed then return end
  local nGot, nGave = 0, 0
  for _, x in ipairs(t.got or {}) do nGot = nGot + x.count end
  for _, x in ipairs(t.gave or {}) do nGave = nGave + x.count end
  for _, x in ipairs(t.got or {}) do
    FM.bookAcquire(x.itemID, x.count, nGot > 0 and (t.gaveMoney or 0) / nGot or 0, "trade", "manual", nil, { partner = t.partner })
  end
  for _, x in ipairs(t.gave or {}) do
    FM.bookDispose(x.itemID, x.count, nGave > 0 and (t.gotMoney or 0) * x.count / nGave or 0, "trade", 0, { partner = t.partner })
  end
end

-- crafts ------------------------------------------------------------------------------------------------
local seenCasts = {}
local function onSpell(unit, castGUID, spellID)
  if unit ~= "player" or not spellID or not FM.recipeFor then return end
  local r = FM.recipeFor(spellID)
  if not r then return end
  if castGUID then if seenCasts[castGUID] then return end; seenCasts[castGUID] = true end
  local made = (r.minMade and r.minMade == r.maxMade) and r.minMade or (r.minMade and r.maxMade and (r.minMade + r.maxMade) / 2) or 1
  event("craft", { recipeID = spellID, name = r.name, itemID = r.itemID, made = made, reagents = r.reagents })
  local idea = r.itemID and FM.ideasForItem(r.itemID)[1]
  FM.bookCraft(r.itemID, made, r.reagents, (idea and idea.type == "craft") and "craft" or "craft")
end

-- sent mail ------------------------------------------------------------------------------------------------
local sendState
local function refreshSend()
  local items = {}
  if GetSendMailItem then
    for i = 1, (ATTACHMENTS_MAX_SEND or 12) do
      local name, itemID, _, count = GetSendMailItem(i)
      if itemID then items[#items + 1] = { itemID = itemID, name = name, count = count or 1 } end
    end
  end
  sendState = { items = items, money = GetSendMailMoney and GetSendMailMoney() or 0, cod = GetSendMailCOD and GetSendMailCOD() or 0 }
end
local function onSendSuccess()
  if not sendState then return end
  local s = sendState; sendState = nil
  expect("mail_out", event(FM.isOwnCharacter(s.to) and "transfer_out" or "mail_out", { to = s.to, items = s.items, money = s.money, cod = s.cod }))
end

-- hooks ---------------------------------------------------------------------------------------------------
local function hook(tbl, name, fn, label)
  if tbl and type(tbl[name]) == "function" and hooksecurefunc then hooksecurefunc(tbl, name, function(...) guard(label, fn, ...) end) end
end
local function hookGlobal(name, fn, label)
  if type(_G[name]) == "function" and hooksecurefunc then hooksecurefunc(name, function(...) guard(label, fn, ...) end) end
end
hookGlobal("BuyMerchantItem", onBuyMerchant, "vendor buy")
hookGlobal("RepairAllItems", function() event("repair", {}); expect("repair", nil) end, "repair")
hookGlobal("BuyTrainerService", function(i)
  expect("training", event("training", { name = GetTrainerServiceInfo and GetTrainerServiceInfo(i), expected = GetTrainerServiceCost and GetTrainerServiceCost(i) }))
end, "training")
hookGlobal("SendMail", function(to, subject) refreshSend(); if sendState then sendState.to, sendState.subject = to, subject end end, "send mail")
if C_AuctionHouse then
  hook(C_AuctionHouse, "PostCommodity", onPostCommodity, "auction post")
  hook(C_AuctionHouse, "PostItem", onPostItem, "auction post")
  hook(C_AuctionHouse, "CancelAuction", onCancel, "auction cancel")
  hook(C_AuctionHouse, "ConfirmCommoditiesPurchase", onConfirmCommodities, "auction buy")
  hook(C_AuctionHouse, "PlaceBid", onPlaceBid, "auction buy")
end

-- events ----------------------------------------------------------------------------------------------------
local f = CreateFrame("Frame")
local H = {
  PLAYER_LOGIN = function() FM.after(3, function() lastMoney = GetMoney() end) end,
  PLAYER_ENTERING_WORLD = function() FM.leaving = false; lastMoney = GetMoney() end,
  PLAYER_LEAVING_WORLD = function() FM.leaving = true end,
  PLAYER_LOGOUT = function() FM.leaving = true end,
  PLAYER_MONEY = function() guard("ledger money", onMoney) end,
  MERCHANT_SHOW = function() open("merchant"); bagSnap = carriedCounts() end,
  MERCHANT_CLOSED = function() close("merchant") end,
  AUCTION_HOUSE_SHOW = function() open("auction"); if FM.onAuctionOpen then FM.after(0.3, FM.onAuctionOpen) end end,
  AUCTION_HOUSE_CLOSED = function() close("auction") end,
  MAIL_SHOW = function() open("mail") end,
  MAIL_CLOSED = function() close("mail") end,
  MAIL_INBOX_UPDATE = function() guard("mail", captureMail) end,
  TRAINER_SHOW = function() open("trainer") end,
  TRAINER_CLOSED = function() close("trainer") end,
  BANKFRAME_OPENED = function() open("bank") end,
  BANKFRAME_CLOSED = function() close("bank") end,
  TAXIMAP_OPENED = function() open("taxi") end,
  TAXIMAP_CLOSED = function() close("taxi") end,
  BAG_UPDATE_DELAYED = function()
    if context == "merchant" then
      local after = carriedCounts()
      if saleWaiting and now() - saleWaiting.at <= PENDING_WINDOW then
        local lost = bagsLost(bagSnap, after)
        if #lost > 0 then guard("vendor sell", recordVendorSale, saleWaiting.gold, lost); saleWaiting.cash.action = "vendor_sell" end
        saleWaiting = nil
      end
      bagSnap = after
    end
  end,
  OWNED_AUCTIONS_UPDATED = function() guard("owned auctions", captureOwned) end,
  TRADE_SHOW = function() open("trade"); tradeDone = false; trade = { partner = UnitName("NPC"), startedAt = time() } end,
  TRADE_PLAYER_ITEM_CHANGED = function() guard("trade", refreshTrade) end,
  TRADE_TARGET_ITEM_CHANGED = function() guard("trade", refreshTrade) end,
  TRADE_MONEY_CHANGED = function() guard("trade", refreshTrade) end,
  TRADE_ACCEPT_UPDATE = function(me, them) guard("trade", refreshTrade); if trade then trade.bothAccepted = (me == 1 and them == 1) end end,
  UI_INFO_MESSAGE = function(a, b)
    local msg = type(b) == "string" and b or a
    if ERR_TRADE_COMPLETE and msg == ERR_TRADE_COMPLETE then guard("trade", finishTrade, true) end
  end,
  TRADE_CLOSED = function()
    FM.after(1, function()
      if trade and trade.bothAccepted and not tradeDone then guard("trade", finishTrade, false) end
      trade = nil
    end)
    close("trade")
  end,
  UNIT_SPELLCAST_SUCCEEDED = function(unit, castGUID, spellID) guard("craft", onSpell, unit, castGUID, spellID) end,
  MAIL_SEND_INFO_UPDATE = function() guard("send mail", refreshSend) end,
  MAIL_SEND_SUCCESS = function() guard("send mail", onSendSuccess) end,
}
local CTX = { Merchant = "merchant", Auctioneer = "auction", MailInfo = "mail", Trainer = "trainer", Banker = "bank", TaxiNode = "taxi" }
local ctxByType = {}
if Enum and Enum.PlayerInteractionType then
  for name, ctx in pairs(CTX) do local t = Enum.PlayerInteractionType[name]; if t then ctxByType[t] = ctx end end
end
H.PLAYER_INTERACTION_MANAGER_FRAME_SHOW = function(t)
  local ctx = ctxByType[t]
  if ctx then open(ctx); if ctx == "merchant" then bagSnap = carriedCounts() end end
  if ctx == "auction" and FM.onAuctionOpen then FM.after(0.3, FM.onAuctionOpen) end
  if ctx == "mail" then FM.after(0.5, function() guard("mail", captureMail) end) end
end
H.PLAYER_INTERACTION_MANAGER_FRAME_HIDE = function(t) local ctx = ctxByType[t]; if ctx then close(ctx) end end

for ev in pairs(H) do pcall(f.RegisterEvent, f, ev) end
f:SetScript("OnEvent", function(_, ev, ...) local h = H[ev]; if h then h(...) end end)

FM._test = { captureMail = captureMail, onMoney = onMoney, finishTrade = finishTrade, setTrade = function(t) trade, tradeDone = t, false end,
             expect = expect, onPostCommodity = onPostCommodity, onPostItem = onPostItem, onConfirmCommodities = onConfirmCommodities,
             onPlaceBid = onPlaceBid, onCancel = onCancel, onSpell = onSpell, setContext = open, recordVendorSale = recordVendorSale }
