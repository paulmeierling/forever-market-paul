-- ForeverMarket: gold history across all your characters.
-- gold.points: { at, total, chars = { [name] = gold } } every time gold changes (at most one point per 10 minutes;
-- the latest point in a 10-minute window is updated in place). Points older than 45 days are folded into
-- gold.daily (one closing value per day), so the file stays small and the full history is kept.

local WINDOW, KEEP_DAYS = 600, 45

local function G()
  local g = FM.db().gold
  g.points, g.daily = g.points or {}, g.daily or {}
  return g
end

local function accountTotal()
  local total, chars = 0, {}
  for k, c in pairs(FM.db().chars) do
    if c.money then total = total + c.money; chars[k] = c.money end
  end
  return total, chars
end

function FM.goldChanged()
  if FM.leaving then return end
  local m = GetMoney()
  if not m then return end
  local c = FM.char()
  c.money, c.moneyAt = m, time()
  local total, chars = accountTotal()
  local pts, t = G().points, time()
  local last = pts[#pts]
  if last and t - last.at < WINDOW then last.at, last.total, last.chars = t, total, chars
  else pts[#pts + 1] = { at = t, total = total, chars = chars } end
end

local function fold()
  local g, cutoff = G(), time() - KEEP_DAYS * 86400
  while g.points[1] and g.points[1].at < cutoff do
    local p = table.remove(g.points, 1)
    g.daily[date("%Y-%m-%d", p.at)] = p.total     -- last point of the day wins: the day's close
  end
end

-- series for the chart: one value per day (close), oldest first
function FM.goldSeries(days)
  local g, byDay = G(), {}
  for d, v in pairs(g.daily) do byDay[d] = v end
  for _, p in ipairs(g.points) do byDay[date("%Y-%m-%d", p.at)] = p.total end
  local out, t = {}, time()
  local lastV
  for i = days - 1, 0, -1 do
    local d = date("%Y-%m-%d", t - i * 86400)
    if byDay[d] then lastV = byDay[d] end
    out[#out + 1] = { day = d, v = byDay[d] or lastV }
  end
  return out
end

function FM.goldNow() return (accountTotal()) end

-- change since n days ago (from the series)
function FM.goldChange(days)
  local s = FM.goldSeries(days + 1)
  local first
  for _, x in ipairs(s) do if x.v then first = x.v; break end end
  return first and (FM.goldNow() - first) or nil
end

local f = CreateFrame("Frame")
f:RegisterEvent("PLAYER_LOGIN")
f:SetScript("OnEvent", function() FM.after(4, function() FM.guard("gold", fold); FM.guard("gold", FM.goldChanged) end) end)
