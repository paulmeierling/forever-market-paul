-- ForeverMarket: full auction house snapshot (/fm scan) for checking the Blizzard API data.
-- Asks the game for every listing at the AH you're standing at (the same call Auctionator's full scan uses),
-- then saves one compact line per item with the exact time and house:
--   scans[i] = { at, house, auctions, items, d = { [itemID] = "min,qty,n,p10,p25,p50,rawMin,rawQty" } }
-- rawMin/rawQty: the buyout and stack size of the cheapest listing exactly as the game reported it, so the
-- pipeline can tell whether the game's buyout is per stack or per unit.

local MAX_SCANS = 4
local waiting, requestedAt = false, 0

local function summarise()
  local AH = C_AuctionHouse
  local n = AH.GetNumReplicateItems and AH.GetNumReplicateItems() or 0
  if n == 0 then return nil end
  local per = {}
  for i = 0, n - 1 do
    local _, _, count, _, _, _, _, _, _, buyout, _, _, _, _, _, _, itemID = AH.GetReplicateItemInfo(i)
    if itemID and buyout and buyout > 0 then
      count = (count and count > 0) and count or 1
      local p = per[itemID]
      if not p then p = { n = 0, qty = 0, lv = {} }; per[itemID] = p end
      p.n, p.qty = p.n + 1, p.qty + count
      p.lv[#p.lv + 1] = { buyout / count, count, buyout }
    end
  end
  local d, items = {}, 0
  for id, p in pairs(per) do
    table.sort(p.lv, function(a, b) return a[1] < b[1] end)
    local function q(frac)
      local need, run = p.qty * frac, 0
      for _, x in ipairs(p.lv) do run = run + x[2]; if run >= need then return x[1] end end
      return p.lv[#p.lv][1]
    end
    local first = p.lv[1]
    d[id] = ("%d,%d,%d,%d,%d,%d,%d,%d"):format(math.floor(first[1] + .5), p.qty, p.n, math.floor(q(.1) + .5),
      math.floor(q(.25) + .5), math.floor(q(.5) + .5), first[3], first[2])
    items = items + 1
  end
  return d, n, items
end

local function onReplicate()
  if not waiting then return end
  local ok, d, n, items = pcall(summarise)
  if not ok then FM.logError("full scan", d); FM.say("the full scan failed to read: " .. tostring(d)); waiting = false; return end
  if not d or items == 0 then return end            -- data still arriving; the event fires again
  waiting = false
  local scans = FM.db().scans
  scans[#scans + 1] = { at = time(), house = FM.house(), auctions = n, items = items, took = GetTime() - requestedAt, d = d }
  while #scans > MAX_SCANS do table.remove(scans, 1) end
  FM.say(("full scan saved: %d listings, %d items at the %s auction house. /reload to write it to disk."):format(n, items, FM.house()))
end

function FM.fullScan()
  local AH = C_AuctionHouse
  if not (AH and AH.ReplicateItems) then FM.say("this game client doesn't offer a full scan to addons."); return end
  if not (AuctionHouseFrame and AuctionHouseFrame:IsShown()) then FM.say("open the auction house first."); return end
  local ok, err = pcall(AH.ReplicateItems)
  if not ok then FM.logError("full scan request", err); FM.say("the game refused the full scan (it allows one every 15 minutes)."); return end
  waiting, requestedAt = true, GetTime()
  FM.say("full scan requested: the game sends every listing, which takes up to a minute. Keep the AH open.")
end

local f = CreateFrame("Frame")
pcall(f.RegisterEvent, f, "REPLICATE_ITEM_LIST_UPDATE")
f:SetScript("OnEvent", function() FM.after(2, onReplicate) end)
