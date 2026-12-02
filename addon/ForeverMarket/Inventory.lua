-- ForeverMarket: what each character has and can do: gold, bags, bank, level, faction, professions, known recipes.

local idFromLink, guard = FM.idFromLink, FM.guard

local function numSlots(bag)
  local f = (C_Container and C_Container.GetContainerNumSlots) or GetContainerNumSlots
  local ok, n = pcall(f, bag)
  return ok and n or 0
end
local function slotItem(bag, slot)
  local C = C_Container
  if C and C.GetContainerItemInfo then
    local info = C.GetContainerItemInfo(bag, slot)
    if info then return info.itemID or idFromLink(info.hyperlink), info.stackCount end
  elseif GetContainerItemInfo then
    local _, c, _, _, _, _, link = GetContainerItemInfo(bag, slot)
    return idFromLink(link), c
  end
end
local function countBags(bags)
  local out, slots = {}, 0
  for _, bag in ipairs(bags) do
    local n = numSlots(bag)
    slots = slots + n
    for slot = 1, n do
      local id, count = slotItem(bag, slot)
      if id then out[id] = (out[id] or 0) + (count or 1) end
    end
  end
  return out, slots
end
local function carriedBagIDs()
  local ids = {}
  for b = 0, (NUM_TOTAL_EQUIPPED_BAG_SLOTS or NUM_BAG_SLOTS or 4) do ids[#ids + 1] = b end
  return ids
end
local function bankBagIDs()
  local ids, seen, carried = {}, {}, {}
  for _, b in ipairs(carriedBagIDs()) do carried[b] = true end
  local function add(b) if b and not seen[b] and not carried[b] then seen[b] = true; ids[#ids + 1] = b end end
  if Enum and Enum.BagIndex then
    for name, b in pairs(Enum.BagIndex) do
      if type(name) == "string" and (name:find("Bank") or name:find("Reagent")) and not name:find("Account") then add(b) end
    end
  end
  add(BANK_CONTAINER or -1)
  for b = -3, 30 do add(b) end
  return ids
end

function FM.captureBags()
  local items, slots = countBags(carriedBagIDs())
  if slots == 0 then return end           -- the game reports empty bags while logging out
  local c = FM.char()
  c.bags, c.bagsAt = items, time()
end
function FM.captureBank()
  local items, any = {}, false
  for _, b in ipairs(bankBagIDs()) do
    if numSlots(b) > 0 then
      any = true
      for id, q in pairs((countBags({ b }))) do items[id] = (items[id] or 0) + q end
    end
  end
  if any then local c = FM.char(); c.bank, c.bankAt = items, time() end
end

local function setSkill(name, rank, maxRank)
  if not name or not rank then return end
  local c = FM.char()
  c.skills = c.skills or {}
  c.skills[name] = { rank = rank, max = maxRank, at = time() }
end
function FM.captureCharacter()
  local c = FM.char()
  c.level = UnitLevel("player")
  local _, class = UnitClass("player"); c.class = class
  c.faction = UnitFactionGroup and UnitFactionGroup("player")
  if UnitFullName then c.fullName = c.fullName or UnitFullName("player") end
  if not FM.leaving and GetMoney() then c.money, c.moneyAt = GetMoney(), time() end
  if GetProfessions and GetProfessionInfo then
    for _, idx in ipairs({ GetProfessions() }) do
      if idx then local name, _, rank, maxRank = GetProfessionInfo(idx); setSkill(name, rank, maxRank) end
    end
  end
  if GetNumSkillLines and GetSkillLineInfo then
    for i = 1, GetNumSkillLines() do
      local name, isHeader, _, rank, _, _, maxRank = GetSkillLineInfo(i)
      if name and not isHeader then setSkill(name, rank, maxRank) end
    end
  end
end

-- known recipes (modern profession window), used for crafting ideas and to book crafts -----------------
local recipeIndex
function FM.captureRecipes()
  local T = C_TradeSkillUI
  if not (T and T.GetAllRecipeIDs) then return end
  local info = T.GetBaseProfessionInfo and T.GetBaseProfessionInfo()
  local prof = (info and info.professionName) or "Unknown"
  local rank, maxRank = info and info.skillLevel, info and info.maxSkillLevel
  if not rank and T.GetTradeSkillLine then local n, r, m = T.GetTradeSkillLine(); if n then prof, rank, maxRank = n, r, m end end
  setSkill(prof, rank, maxRank)
  local out = {}
  for _, recipeID in ipairs(T.GetAllRecipeIDs() or {}) do
    local ri = T.GetRecipeInfo(recipeID)
    if ri and ri.learned then
      local rec = { name = ri.name, recipeID = recipeID, reagents = {}, difficulty = ri.relativeDifficulty }
      local schem = T.GetRecipeSchematic and T.GetRecipeSchematic(recipeID, false)
      if schem then
        rec.itemID, rec.minMade, rec.maxMade = schem.outputItemID, schem.quantityMin, schem.quantityMax
        for _, slot in ipairs(schem.reagentSlotSchematics or {}) do
          local r = slot.reagents and slot.reagents[1]
          if r and r.itemID then rec.reagents[#rec.reagents + 1] = { itemID = r.itemID, count = slot.quantityRequired } end
        end
      end
      out[#out + 1] = rec
    end
  end
  if #out > 0 then
    local c = FM.char()
    c.recipes = c.recipes or {}
    c.recipes[prof] = { at = time(), skill = rank, max = maxRank, list = out }
    recipeIndex = nil
  end
end
function FM.recipeFor(spellID)
  if not recipeIndex then
    recipeIndex = {}
    for _, c in pairs(FM.db().chars) do
      for _, p in pairs(c.recipes or {}) do
        for _, r in ipairs(p.list or {}) do recipeIndex[r.recipeID] = r end
      end
    end
  end
  return recipeIndex[spellID]
end

-- events ----------------------------------------------------------------------------------------------
local f = CreateFrame("Frame")
local H = {
  PLAYER_LOGIN = function() FM.after(3, function() guard("character", FM.captureCharacter); guard("bags", FM.captureBags) end) end,
  BAG_UPDATE_DELAYED = function() guard("bags", FM.captureBags) end,
  BANKFRAME_OPENED = function() FM.after(1, function() guard("bank", FM.captureBank) end) end,
  PLAYERBANKSLOTS_CHANGED = function() guard("bank", FM.captureBank) end,
  SKILL_LINES_CHANGED = function() guard("character", FM.captureCharacter) end,
  TRADE_SKILL_SHOW = function() FM.after(0.5, function() guard("recipes", FM.captureRecipes) end) end,
  TRADE_SKILL_LIST_UPDATE = function() FM.after(0.5, function() guard("recipes", FM.captureRecipes) end) end,
}
if Enum and Enum.PlayerInteractionType and Enum.PlayerInteractionType.Banker then
  local banker = Enum.PlayerInteractionType.Banker
  H.PLAYER_INTERACTION_MANAGER_FRAME_SHOW = function(t) if t == banker then H.BANKFRAME_OPENED() end end
end
for ev in pairs(H) do pcall(f.RegisterEvent, f, ev) end
f:SetScript("OnEvent", function(_, ev, ...) local h = H[ev]; if h then h(...) end end)
