-- ForeverMarket 2.0: core helpers, saved data, house detection, item names, slash commands.
-- Everything is saved in WTF\Account\<account>\SavedVariables\ForeverMarket.lua on /reload or logout.

FM = FM or {}
local VERSION = 21

local function say(msg) DEFAULT_CHAT_FRAME:AddMessage("|cff33ff99ForeverMarket:|r " .. tostring(msg)) end
local function after(sec, fn) if C_Timer and C_Timer.After then C_Timer.After(sec, fn) else fn() end end
local function idFromLink(link) return link and tonumber(tostring(link):match("item:(%d+)")) end
local function now() return GetTime and GetTime() or time() end

function FM.db()
  ForeverMarketDB = ForeverMarketDB or {}
  local d = ForeverMarketDB
  if (d.version or 0) < VERSION then d.errors = {} end
  d.version = VERSION
  for _, k in ipairs({ "chars", "mail", "names", "nameToID", "errors", "settings", "spot", "gold", "scans" }) do d[k] = d[k] or {} end
  d.ledger = d.ledger or {}
  d.ledger.cash, d.ledger.events, d.ledger.owned = d.ledger.cash or {}, d.ledger.events or {}, d.ledger.owned or {}
  d.book = d.book or {}
  d.book.lots, d.book.trades, d.book.fees, d.book.seq = d.book.lots or {}, d.book.trades or {}, d.book.fees or {}, d.book.seq or 0
  if d.settings.autoOpen == nil then d.settings.autoOpen = true end
  return d
end

function FM.logError(where, err)
  local e = FM.db().errors
  e[#e + 1] = { at = time(), where = where, err = tostring(err) }
  while #e > 40 do table.remove(e, 1) end
end

function FM.guard(where, fn, ...)
  local ok, err = pcall(fn, ...)
  if not ok then FM.logError(where, err) end
  return ok, err
end

function FM.push(list, rec, max)
  list[#list + 1] = rec
  while #list > max do table.remove(list, 1) end
end

function FM.charKey()
  local name, realm = UnitName("player"), GetRealmName and GetRealmName() or ""
  return (name or "?") .. (realm ~= "" and ("-" .. realm) or "")
end

function FM.char()
  local d, k = FM.db(), FM.charKey()
  d.chars[k] = d.chars[k] or {}
  return d.chars[k]
end

local function shortName(full) return full and full:match("^([^%s%-]+)") or full end
function FM.isOwnCharacter(name)
  if not name or name == "" then return false end
  local first = shortName(name)
  for k, c in pairs(FM.db().chars) do
    if shortName(k) == first or (c.fullName and c.fullName == name) then return true end
  end
  return false
end

-- Money text -------------------------------------------------------------------------------
function FM.money(c, signed)
  if not c then return "-" end
  c = math.floor(c + 0.5)
  local neg = c < 0
  c = math.abs(c)
  local g, s, cc = math.floor(c / 10000), math.floor(c % 10000 / 100), c % 100
  local txt
  if g > 0 then txt = ("%dg %02ds"):format(g, s) elseif s > 0 then txt = ("%ds %02dc"):format(s, cc) else txt = ("%dc"):format(cc) end
  if neg then return "-" .. txt end
  return signed and ("+" .. txt) or txt
end

-- Which auction house am I at? Blackwater (neutral) in goblin towns, else my faction's.
local NEUTRAL = { ["Booty Bay"] = true, ["Gadgetzan"] = true, ["Everlook"] = true, ["Stranglethorn Vale"] = false }
function FM.house()
  local sub, zone = GetSubZoneText and GetSubZoneText() or "", GetZoneText and GetZoneText() or ""
  if NEUTRAL[sub] or NEUTRAL[zone] then return "blackwater" end
  local f = UnitFactionGroup and UnitFactionGroup("player")
  return f == "Horde" and "horde" or "alliance"
end

-- Item names: from the game cache, remembered so the pipeline can name items the API can't --------
local GetInfo = (C_Item and C_Item.GetItemInfo) or GetItemInfo
function FM.itemName(id)
  if not id then return "?" end
  local d = FM.db()
  if d.names[id] then return d.names[id].n end
  local name, _, quality, _, _, _, _, _, _, _, sellPrice, _, _, bindType = GetInfo(id)
  if name then
    d.names[id] = { n = name, q = quality, s = sellPrice, b = bindType }
    d.nameToID[name] = id
    return name
  end
  if C_Item and C_Item.RequestLoadItemDataByID then pcall(C_Item.RequestLoadItemDataByID, id) end
  return "item " .. id
end
function FM.idForName(name)
  if not name then return nil end
  local d = FM.db()
  if d.nameToID[name] then return d.nameToID[name] end
  local _, link = GetInfo(name)
  local id = idFromLink(link)
  if id then d.nameToID[name] = id end
  return id
end

-- Names the plan asks for (items the API had no data on): look them up a few at a time.
local nameQueue = {}
local function pumpNames()
  local n = 0
  while #nameQueue > 0 and n < 20 do
    FM.itemName(table.remove(nameQueue)); n = n + 1
  end
  if #nameQueue > 0 then after(1, pumpNames) end
end
function FM.queueNames(ids)
  for _, id in ipairs(ids or {}) do if not FM.db().names[id] then nameQueue[#nameQueue + 1] = id end end
  after(2, pumpNames)
end

FM.say, FM.after, FM.idFromLink, FM.now = say, after, idFromLink, now

-- Slash commands -----------------------------------------------------------------------------
SLASH_FOREVERMARKET1, SLASH_FOREVERMARKET2 = "/fm", "/forevermarket"
SlashCmdList.FOREVERMARKET = function(msg)
  msg = (msg or ""):lower()
  FM.db()
  if msg == "" or msg == "show" then if FM.toggle then FM.toggle() end
  elseif msg == "pnl" then if FM.toggle then FM.toggle("pnl") end
  elseif msg == "gold" then if FM.toggle then FM.toggle("gold") end
  elseif msg == "status" then
    local d = FM.db()
    local nl, nt = 0, #d.book.trades
    for _, lots in pairs(d.book.lots) do nl = nl + #lots end
    say(("trades %d, open lots %d, gold points %d, spot checks %d, full scans %d, errors %d. Plan: %s."):format(
      nt, nl, #(d.gold.points or {}), #d.spot, #d.scans, #d.errors, FM.planAgeText and FM.planAgeText() or "none"))
  elseif msg == "scan" then if FM.fullScan then FM.fullScan() end
  elseif msg == "auto" then
    local s = FM.db().settings; s.autoOpen = not s.autoOpen
    say("open with the auction house: " .. (s.autoOpen and "on" or "off"))
  else
    say("/fm (window), /fm scan (full AH snapshot), /fm pnl, /fm gold, /fm status, /fm auto (open with the AH)")
  end
end

local f = CreateFrame("Frame")
f:RegisterEvent("ADDON_LOADED")
f:SetScript("OnEvent", function(_, _, name) if name == "ForeverMarket" then FM.db() end end)
