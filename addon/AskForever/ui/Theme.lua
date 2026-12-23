local ADDON, ns = ...

ns.UI = ns.UI or {}

local function hex(value)
    return {
        tonumber(value:sub(1, 2), 16) / 255,
        tonumber(value:sub(3, 4), 16) / 255,
        tonumber(value:sub(5, 6), 16) / 255,
        1,
    }
end

local function font(name, fallback)
    return _G[name] or _G[fallback]
end

-- Aspecto de la ventana de profesiones del juego: fondos marrones, bordes de bronce y títulos en dorado.
ns.UI.Theme = {
    colors = {
        windowBg = hex('1a120a'),
        barBg = hex('291c0f'),
        panelBg = hex('0d0905'),
        highlightBg = hex('422e17'),
        windowBorder = hex('9e804d'),
        panelBorder = hex('735938'),
        title = hex('ffd100'),
        sectionLabel = hex('ffd100'),
        text = hex('ffffff'),
        textDim = hex('b8b8b8'),
        ok = hex('7fe08a'),
        missing = hex('ff6b62'),
        amber = hex('f2d43a'),
        orange = hex('ff8a3d'),
        primaryBg = hex('6b1d12'),
        primaryBorder = hex('b8914a'),
    },
    font = {
        title = font('GameFontNormalLarge', 'GameFontNormal'),
        body = font('GameFontHighlight', 'GameFontNormal'),
        small = font('GameFontHighlightSmall', 'GameFontNormalSmall'),
    },
    backdrop = {
        bgFile = 'Interface\\Buttons\\WHITE8X8',
        edgeFile = 'Interface\\Buttons\\WHITE8X8',
        edgeSize = 1,
    },
    icon = 'Interface\\AddOns\\' .. ADDON .. '\\Media\\Icon',
}
