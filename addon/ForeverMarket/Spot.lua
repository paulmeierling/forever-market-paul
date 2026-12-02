-- ForeverMarket: spot checks for the API data. Whenever you search an item at the auction house, save what the
-- game showed (cheapest unit price, quantity, number of listings, the raw first rows) with the house and time.
-- The pipeline compares these with the API snapshot from the same hour.

local MAX_SPOTS, ROWS = 800, 6

local function save(item, kind, rows)
  if not item or #rows == 0 then return end
  local qty, min = 0, nil
  for _, r in ipairs(rows) do
    qty = qty + (r.qty or 1)
    if r.unit and (not min or r.unit < min) then min = r.unit end
  end
  local raw = {}
  for i = 1, math.min(ROWS, #rows) do raw[i] = rows[i] end
  FM.push(FM.db().spot, { at = time(), house = FM.house(), item = item, kind = kind, min = min, qty = qty, n = #rows, rows = raw }, MAX_SPOTS)
  if FM.onSpot then FM.guard("live check", FM.onSpot, item, rows, kind) end
end

local function commodity(itemID)
  local AH = C_AuctionHouse
  if not (AH and AH.GetNumCommoditySearchResults) then return end
  local rows = {}
  for i = 1, AH.GetNumCommoditySearchResults(itemID) do
    local r = AH.GetCommoditySearchResultInfo(itemID, i)
    if r and r.unitPrice then rows[#rows + 1] = { unit = r.unitPrice, qty = r.quantity or 1, mine = (r.numOwnerItems or 0) > 0 } end
  end
  save(itemID, "commodity", rows)
end

local function items(itemKey)
  local AH = C_AuctionHouse
  if not (AH and AH.GetNumItemSearchResults and itemKey) then return end
  local rows = {}
  for i = 1, AH.GetNumItemSearchResults(itemKey) do
    local r = AH.GetItemSearchResultInfo(itemKey, i)
    if r and r.buyoutAmount then
      -- keep the raw buyout too: whether it is per unit or per stack is one of the things being checked
      rows[#rows + 1] = { unit = r.buyoutAmount, raw = r.buyoutAmount, qty = r.quantity or 1, mine = r.containsOwnerItem }
    end
  end
  table.sort(rows, function(a, b) return a.unit < b.unit end)
  save(itemKey.itemID, "item", rows)
end

local f = CreateFrame("Frame")
local H = {
  COMMODITY_SEARCH_RESULTS_UPDATED = function(itemID) FM.guard("spot (commodity)", commodity, itemID) end,
  ITEM_SEARCH_RESULTS_UPDATED = function(itemKey) FM.guard("spot (item)", items, itemKey) end,
}
for ev in pairs(H) do pcall(f.RegisterEvent, f, ev) end
f:SetScript("OnEvent", function(_, ev, ...) local h = H[ev]; if h then h(...) end end)
