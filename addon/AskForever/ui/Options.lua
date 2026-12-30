local _, ns = ...

ns.UI = ns.UI or {}

local ADDON_LINE = 'Addon: AskForever'
local PANEL_NAME = 'AskForever'
local PAD_LEFT = 20
local PAD_TOP = 20
local ROW_STEP = 32

local panel
local minimapCheck
local updatesCheck

-- Uniframe guarda el icono si lo ha recogido; nil significa que manda la opción del addon.
local function SharedMinimap(shown)
    local api = _G.Uniframe
    local ask = type(api) == 'table' and api.MinimapButton
    local button = _G.AskForeverMinimapButton
    if type(ask) ~= 'function' or not button then
        return nil
    end
    local ok, result
    if shown == nil then
        ok, result = pcall(ask, button)
    else
        ok, result = pcall(ask, button, shown)
    end
    if ok then
        return result
    end
    return nil
end

local function MinimapShown()
    local shared = SharedMinimap()
    if shared ~= nil then
        return shared == true
    end
    local minimap = type(AskForeverDB) == 'table' and AskForeverDB.minimap
    return not (type(minimap) == 'table' and minimap.hide == true)
end

local function SetMinimapShown(shown)
    if SharedMinimap(shown) ~= nil then
        return
    end
    if type(ns.UI.SetMinimapShown) == 'function' then
        ns.UI.SetMinimapShown(shown)
    end
end

local function UpdatesEnabled()
    local updates = ns.Updates
    if updates and type(updates.IsEnabled) == 'function' then
        return updates.IsEnabled() == true
    end
    return true
end

local function SetUpdatesEnabled(shown)
    local updates = ns.Updates
    if updates and type(updates.SetEnabled) == 'function' then
        updates.SetEnabled(shown)
    end
end

local function ShowOptionTip(owner, label, tip)
    if not GameTooltip then
        return
    end
    GameTooltip:SetOwner(owner, 'ANCHOR_RIGHT')
    GameTooltip:SetText(label)
    if type(tip) == 'string' and tip ~= '' then
        GameTooltip:AddLine(tip, 0.8, 0.8, 0.8, true)
    end
    GameTooltip:AddLine(ADDON_LINE, 0.5, 0.75, 1)
    GameTooltip:Show()
end

local function CreateCheck(parent, label, tip, y, onToggle)
    local check = CreateFrame('CheckButton', nil, parent, 'UICheckButtonTemplate')
    check:SetSize(24, 24)
    check:SetPoint('TOPLEFT', parent, 'TOPLEFT', PAD_LEFT, y)

    local text = check:CreateFontString(nil, 'ARTWORK', 'GameFontHighlight')
    text:SetPoint('LEFT', check, 'RIGHT', 4, 0)
    text:SetText(label)

    check:SetScript('OnClick', function(self)
        onToggle(self:GetChecked() == true)
    end)
    check:SetScript('OnEnter', function(self)
        ShowOptionTip(self, label, tip)
    end)
    check:SetScript('OnLeave', function()
        if GameTooltip then
            GameTooltip:Hide()
        end
    end)
    return check
end

-- El estado se lee al abrir el panel, no al cargar el addon: Uniframe puede no haber recogido el botón todavía.
local function Refresh()
    if minimapCheck then
        minimapCheck:SetChecked(MinimapShown())
    end
    if updatesCheck then
        updatesCheck:SetChecked(UpdatesEnabled())
    end
end

local function Build()
    local frame = CreateFrame('Frame', nil, UIParent)
    frame:SetSize(600, 400)

    local y = -PAD_TOP
    minimapCheck = CreateCheck(frame, ns.L.OPTIONS_MINIMAP, ns.L.OPTIONS_MINIMAP_TIP, y, SetMinimapShown)
    y = y - ROW_STEP

    local updates = ns.Updates
    if updates and type(updates.Option) == 'function' then
        local label, tip = updates.Option()
        updatesCheck = CreateCheck(frame, label, tip, y, SetUpdatesEnabled)
    end

    frame:Hide()
    return frame
end

local function Register()
    if panel then
        return
    end
    local api = _G.Settings
    if type(api) ~= 'table'
        or type(api.RegisterCanvasLayoutCategory) ~= 'function'
        or type(api.RegisterAddOnCategory) ~= 'function' then
        return
    end

    local frame = Build()
    local ok, category = pcall(api.RegisterCanvasLayoutCategory, frame, PANEL_NAME)
    if not ok or not category then
        frame:Hide()
        minimapCheck, updatesCheck = nil, nil
        return
    end
    panel = frame
    pcall(api.RegisterAddOnCategory, category)
    frame:SetScript('OnShow', Refresh)
end

local loginFrame = CreateFrame('Frame')
loginFrame:RegisterEvent('PLAYER_LOGIN')
loginFrame:SetScript('OnEvent', function(self, event)
    if event ~= 'PLAYER_LOGIN' then
        return
    end
    self:UnregisterEvent('PLAYER_LOGIN')
    Register()
end)
