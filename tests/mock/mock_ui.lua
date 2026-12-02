-- Universal UI stub: any frame method works and returns something sensible; scripts are kept so tests can fire them.
local function stub(name)
  local o = { scripts = {}, shown = false, text = "", children = {} }
  local mt = {}
  mt.__index = function(t, k)
    if k == "SetScript" then return function(self, s, fn) self.scripts[s] = fn end end
    if k == "HookScript" then return function(self, s, fn) self.scripts[s] = fn end end
    if k == "Show" then return function(self) self.shown = true end end
    if k == "Hide" then return function(self) self.shown = false end end
    if k == "SetShown" then return function(self, v) self.shown = v and true or false end end
    if k == "IsShown" then return function(self) return self.shown end end
    if k == "SetText" then return function(self, v) self.text = v end end
    if k == "GetText" then return function(self) return self.text end end
    if k == "GetWidth" then return function() return 500 end end
    if k == "RegisterEvent" then return function(self, ev) REGISTERED = REGISTERED or {}; if not KNOWN_EVENT(ev) then error("Attempt to register unknown event \"" .. ev .. "\"") end end end
    if k == "CreateFontString" or k == "CreateTexture" then return function() return stub() end end
    return function() end
  end
  return setmetatable(o, mt)
end
local baseCreate = CreateFrame
function CreateFrame(kind, name)
  local f = stub(name)
  FRAMES[#FRAMES + 1] = f
  if name then _G[name] = f end
  return f
end
UIParent = stub()
UISpecialFrames = {}
tinsert = table.insert
BackdropTemplateMixin = {}
GameTooltip = stub(); ItemRefTooltip = stub()
GameTooltip.lines = {}
GameTooltip.AddLine = function(self, l) self.lines[#self.lines + 1] = l end
TooltipDataProcessor = { AddTooltipPostCall = function(_, fn) TOOLTIP_CB = fn end }
Enum.TooltipDataType = { Item = 0 }
function date(fmt, t) return os.date(fmt, t) end
function GetSubZoneText() return SUBZONE or "" end
