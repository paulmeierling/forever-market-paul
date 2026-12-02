-- ForeverMarket: the trade book. Every acquisition opens a lot with its cost; every sale closes lots
-- first-in-first-out and becomes a trade with a win or loss:
--   profit = proceeds after the AH cut - cost of the lots sold - deposits lost on earlier failed listings
-- Lots are account-wide: moving items between your own characters doesn't change their cost.
-- Saved: ForeverMarketDB.book.lots (open positions), .trades (closed, kept forever), .fees (lost deposits per item).

local MAX_TRADES = 50000

local function B() return FM.db().book end

local function nextID()
  local b = B()
  b.seq = (b.seq or 0) + 1
  return b.seq
end

-- open a lot ------------------------------------------------------------------------------------
-- src: ah, vendor, craft, trade, bid; tag: strategy (flip, gap, vendor, craft, manual); idea: plan idea id
function FM.bookAcquire(item, qty, unit, src, tag, idea, extra)
  if not item or not qty or qty <= 0 then return end
  local lots = B().lots
  lots[item] = lots[item] or {}
  local lot = { q = qty, unit = unit or 0, at = time(), src = src, tag = tag or "manual", idea = idea,
                house = FM.house(), char = FM.charKey() }
  if extra then for k, v in pairs(extra) do lot[k] = v end end
  table.insert(lots[item], lot)
  FM.itemName(item)
  return lot
end

-- take qty from the oldest lots; returns cost, qty covered, weighted hold seconds, tag counts, lots used
local function consume(item, qty)
  local lots = B().lots[item] or {}
  local cost, got, holdSum, tags, used = 0, 0, 0, {}, {}
  while qty > got and #lots > 0 do
    local l = lots[1]
    local take = math.min(l.q, qty - got)
    cost = cost + take * l.unit
    holdSum = holdSum + take * (time() - (l.at or time()))
    tags[l.tag or "manual"] = (tags[l.tag or "manual"] or 0) + take
    used[#used + 1] = { q = take, unit = l.unit, src = l.src, tag = l.tag, idea = l.idea, at = l.at }
    got = got + take
    l.q = l.q - take
    if l.q <= 0 then table.remove(lots, 1) end
  end
  if #lots == 0 then B().lots[item] = nil end
  return cost, got, holdSum, tags, used
end

local function topTag(tags)
  local best, n = "manual", -1
  for t, q in pairs(tags) do if q > n then best, n = t, q end end
  return best
end

local function record(t)
  t.id = nextID()
  t.at = t.at or time()
  t.name = FM.itemName(t.item)
  t.profit = math.floor((t.proceeds or 0) - (t.cost or 0) - (t.fees or 0) + 0.5)
  local base = (t.cost or 0) + (t.fees or 0)
  t.roi = base > 0 and math.floor(t.profit / base * 1000 + 0.5) / 1000 or nil
  t.char = FM.charKey()
  FM.push(B().trades, t, MAX_TRADES)
  if FM.onTrade then FM.guard("trade ui", FM.onTrade, t) end
  return t
end

-- close lots: a sale on the AH, to a vendor or in a trade -----------------------------------------
-- proceeds: what you received for these units, after the AH cut. cut: the cut itself (for the record).
function FM.bookDispose(item, qty, proceeds, channel, cut, extra)
  if not item or not qty or qty <= 0 then return end
  local fees = B().fees[item] or 0
  B().fees[item] = nil
  local cost, covered, holdSum, tags, used = consume(item, qty)
  local out = {}
  if covered > 0 then
    local share = covered / qty
    local t = { item = item, qty = covered, cost = cost, fees = fees, proceeds = proceeds * share,
                cut = cut and cut * share, channel = channel, tag = topTag(tags), hold = holdSum / covered,
                lots = used, house = FM.house() }
    if extra then for k, v in pairs(extra) do t[k] = v end end
    out[#out + 1] = record(t)
    fees = 0
  end
  if covered < qty then
    -- units with no recorded cost: looted, farmed or bought before tracking began
    local n = qty - covered
    local t = { item = item, qty = n, cost = 0, fees = fees, proceeds = proceeds * n / qty, cut = cut and cut * n / qty,
                channel = channel, tag = "own stock", hold = nil, house = FM.house(), noBasis = true }
    if extra then for k, v in pairs(extra) do t[k] = v end end
    out[#out + 1] = record(t)
  end
  return out
end

-- a deposit you won't get back (expired or cancelled listing): charged to the next sale of that item
function FM.bookLostDeposit(item, amount)
  if not item or not amount or amount <= 0 then return end
  local f = B().fees
  f[item] = (f[item] or 0) + amount
end

-- crafting: reagent lots become the cost of the product lot ---------------------------------------
-- reagents without a recorded cost are valued at the plan's fair value (or 0) and flagged
function FM.bookCraft(outItem, made, reagents, tag)
  local cost, unpriced = 0, {}
  for _, r in ipairs(reagents or {}) do
    local id, n = r.itemID, r.count or 1
    local c, got = consume(id, n)
    cost = cost + c
    if got < n then
      local fair = FM.fair(id, FM.house())
      if fair then cost = cost + fair * (n - got) else unpriced[#unpriced + 1] = id end
    end
  end
  made = (made and made > 0) and made or 1
  if outItem then
    FM.bookAcquire(outItem, made, cost / made, "craft", tag or "craft", nil, #unpriced > 0 and { unpriced = unpriced } or nil)
  end
end

-- summaries for the window and chat ----------------------------------------------------------------
function FM.bookStats(days)
  local since = days and (time() - days * 86400) or 0
  local by, total = {}, { n = 0, wins = 0, losses = 0, profit = 0, cost = 0, proceeds = 0, hold = 0, holdN = 0 }
  for _, t in ipairs(B().trades) do
    if (t.at or 0) >= since then
      local s = by[t.tag] or { n = 0, wins = 0, losses = 0, profit = 0, cost = 0, proceeds = 0, hold = 0, holdN = 0 }
      by[t.tag] = s
      for _, x in ipairs({ s, t.tag ~= "own stock" and total or nil }) do
        x.n = x.n + 1
        if t.profit > 0 then x.wins = x.wins + 1 elseif t.profit < 0 then x.losses = x.losses + 1 end
        x.profit, x.cost, x.proceeds = x.profit + t.profit, x.cost + (t.cost or 0) + (t.fees or 0), x.proceeds + (t.proceeds or 0)
        if t.hold then x.hold, x.holdN = x.hold + t.hold, x.holdN + 1 end
      end
    end
  end
  return by, total
end

-- open positions valued at the plan's fair value (best house you can reach)
function FM.bookOpen()
  local out, cost, value = {}, 0, 0
  for item, lots in pairs(B().lots) do
    local q, c = 0, 0
    for _, l in ipairs(lots) do q, c = q + l.q, c + l.q * l.unit end
    local fair = FM.fair(item, "alliance") or FM.fair(item, "blackwater")
    out[#out + 1] = { item = item, qty = q, cost = c, value = fair and fair * q * 0.95, oldest = lots[1] and lots[1].at }
    cost = cost + c
    if fair then value = value + fair * q * 0.95 end
  end
  table.sort(out, function(a, b) return a.cost > b.cost end)
  return out, cost, value
end
