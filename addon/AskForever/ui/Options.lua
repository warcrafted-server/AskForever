local _, ns = ...

ns.UI = ns.UI or {}

ns.Coming = {
    es = { 'Más guías de clase', 'Qué hace cada objeto', 'Elegir tu IA' },
    en = { 'More class guides', 'What each item does', 'Choose your AI' },
}

local category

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

function ns.UI.ShowAbout()
    ns.UI.KeepClearOfChat(ns.OpenWeb('AskForever', 'askforever'))
end

function ns.UI.OpenOptions()
    if not category then
        return
    end
    -- El juego prohíbe abrir sus opciones en combate.
    if InCombatLockdown() then
        print('AskForever: ' .. ns.L.OPTIONS_COMBAT)
        return
    end
    Settings.OpenToCategory(category:GetID())
end

local function CloseSettings()
    if SettingsPanel and SettingsPanel:IsShown() and not InCombatLockdown() then
        HideUIPanel(SettingsPanel)
    end
end

local function AddButton(layout, label, text, tip, onClick)
    layout:AddInitializer(CreateSettingsButtonInitializer(label, text, onClick, tip, true))
end

local function AddCheckbox(key, label, tip, get, set)
    local setting = Settings.RegisterProxySetting(category, 'AskForever_' .. key, 'boolean', label, true, get, set)
    Settings.CreateCheckbox(category, setting, tip)
end

local function Register()
    if category or type(Settings) ~= 'table' or type(Settings.RegisterVerticalLayoutCategory) ~= 'function' then
        return
    end
    local L = ns.L
    local layout
    category, layout = Settings.RegisterVerticalLayoutCategory('AskForever')
    AddButton(layout, L.MENU_ABOUT, L.OPTIONS_ABOUT_BUTTON, L.OPTIONS_ABOUT_TIP, ns.UI.ShowAbout)
    AddButton(layout, L.OPTIONS_OPEN, L.OPTIONS_OPEN_BUTTON, L.OPTIONS_OPEN_TIP, function()
        CloseSettings()
        ns.UI.ShowMain()
    end)
    AddButton(layout, L.OPTIONS_HELP, L.OPTIONS_HELP_BUTTON, L.OPTIONS_HELP_TIP, function()
        CloseSettings()
        ns.UI.ShowHelp()
    end)
    AddCheckbox('minimap', L.OPTIONS_MINIMAP, L.OPTIONS_MINIMAP_TIP, MinimapShown, SetMinimapShown)
    local label, tip = ns.Updates.Option()
    AddCheckbox('updates', label, tip, ns.Updates.IsEnabled, ns.Updates.SetEnabled)
    Settings.RegisterAddOnCategory(category)
end

local loginFrame = CreateFrame('Frame')
loginFrame:RegisterEvent('PLAYER_LOGIN')
loginFrame:SetScript('OnEvent', function(self)
    self:UnregisterEvent('PLAYER_LOGIN')
    Register()
end)
