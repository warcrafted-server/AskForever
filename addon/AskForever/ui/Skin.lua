local ADDON, ns = ...

ns.UI = ns.UI or {}

-- Aspecto de la ventana de profesiones del juego: fondo, marco metálico y la ilustración del oficio,
-- con los mismos atlas que usa Blizzard (leídos de su ventana con /al uidump).
local Skin = {}
ns.UI.Skin = Skin

local BACKGROUND = "Profession-Background-Template2"
local CORNERS = {
    TOPLEFT = "UI-Frame-Metal-CornerTopLeft", TOPRIGHT = "UI-Frame-Metal-CornerTopRight",
    BOTTOMLEFT = "UI-Frame-Metal-CornerBottomLeft", BOTTOMRIGHT = "UI-Frame-Metal-CornerBottomRight",
}
local CARD_ALPHA = 1
-- Ranura de los componentes de la ventana de profesiones: el icono va dentro y el marco lo rebasa.
local SLOT_FRAME = "Professions-Slot-Frame"
-- En el juego el marco mide 40 px sobre un icono de 39: apenas lo rebasa.
local SLOT_OUTSET = 1
local SLOT_BG = "Professions-Slot-bg"
-- Altura del pie del panel (botones y filete): la ilustración queda justo encima.
local CARD_BOTTOM = 64
local CARDS = {
    [164] = "blacksmithing", [165] = "leatherworking", [171] = "alchemy", [185] = "cooking",
    [186] = "mining", [197] = "tailoring", [202] = "engineering", [333] = "enchanting",
    [356] = "fishing", [393] = "skinning", [182] = "herbalism", [129] = "firstaid",
}
-- Panel de lista de la ventana de profesiones: fondo y marco interior.
local LIST_BACKGROUND = "Professions-background-summarylist"
local INNER = {
    { "UI-Frame-InnerTopLeft", "TOPLEFT" }, { "UI-Frame-InnerTopRight", "TOPRIGHT" },
    { "UI-Frame-InnerBotLeftCorner", "BOTTOMLEFT" }, { "UI-Frame-InnerBotRight", "BOTTOMRIGHT" },
}

local function hasAtlas(name)
    if type(name) ~= "string" then return false end
    if type(C_Texture) ~= "table" or type(C_Texture.GetAtlasInfo) ~= "function" then return false end
    local ok, info = pcall(C_Texture.GetAtlasInfo, name)
    return ok and info ~= nil
end

local function atlasTexture(frame, layer, name, useSize, subLevel)
    if not hasAtlas(name) then return nil end
    local texture = frame:CreateTexture(nil, layer, nil, subLevel)
    texture:SetAtlas(name, useSize)
    return texture
end

-- Fondo y marco metálico del juego sobre un marco ya creado. Devuelve false si el cliente no
-- tiene esos atlas: el llamante se queda con su fondo liso.
-- El atlas de fondo es el de dos columnas de la ventana original y trae una franja oscura en el centro:
-- se usa solo la parte izquierda, que es lisa, estirada sobre todo el marco.
local BACKGROUND_SHARE = 0.4
-- Margen del fondo bajo el marco metálico. Con la plantilla del juego el metal va desplazado hacia
-- fuera y basta el margen de Blizzard; con las piezas sueltas hay que meterlo más.
local BACKGROUND_INSET = 2
local MANUAL_INSET = 10
-- Plantilla del juego del marco metálico sin retrato (la de ButtonFrameTemplateNoPortrait).
local NINE_SLICE_LAYOUT = "ButtonFrameTemplateNoPortrait"

local function cropLeft(texture)
    if type(C_Texture) ~= "table" or type(C_Texture.GetAtlasInfo) ~= "function" then return end
    local ok, info = pcall(C_Texture.GetAtlasInfo, BACKGROUND)
    if not (ok and type(info) == "table" and info.leftTexCoord and info.rightTexCoord) then return end
    local right = info.leftTexCoord + (info.rightTexCoord - info.leftTexCoord) * BACKGROUND_SHARE
    texture:SetTexCoord(info.leftTexCoord, right, info.topTexCoord, info.bottomTexCoord)
end

local function paintBackground(frame, inset)
    inset = inset or BACKGROUND_INSET
    local background = atlasTexture(frame, "BACKGROUND", BACKGROUND)
    if not background then return nil end
    cropLeft(background)
    background:SetPoint("TOPLEFT", frame, "TOPLEFT", inset, -inset)
    background:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -inset, inset)
    return background
end

-- Solo el fondo, para piezas pequeñas como la pestaña plegada.
function Skin.Background(frame)
    if not frame or type(frame.CreateTexture) ~= "function" then return false end
    return paintBackground(frame, 0) ~= nil
end

-- Marco con la plantilla NineSlice del juego: trae los desplazamientos exactos de cada pieza, que
-- van hacia fuera del rectángulo porque el filo del metal está en el lado interior de la textura.
local function nineSliceBorder(frame)
    local util = _G.NineSliceUtil
    if type(util) ~= "table" or type(util.ApplyLayoutByName) ~= "function" then return nil end
    local layouts = _G.NineSliceLayouts
    if type(layouts) == "table" and layouts[NINE_SLICE_LAYOUT] == nil then return nil end
    local ok, border = pcall(CreateFrame, "Frame", nil, frame, "NineSlicePanelTemplate")
    if not (ok and border) then ok, border = pcall(CreateFrame, "Frame", nil, frame) end
    if not (ok and border) then return nil end
    border:SetAllPoints(frame)
    if border.SetFrameLevel and frame.GetFrameLevel then border:SetFrameLevel(frame:GetFrameLevel()) end
    if not pcall(util.ApplyLayoutByName, border, NINE_SLICE_LAYOUT) then
        border:Hide()
        return nil
    end
    return border
end

-- Respaldo con las piezas sueltas, encadenadas de esquina a esquina.
local function manualBorder(frame)
    local corners = {}
    for point, name in pairs(CORNERS) do
        local corner = atlasTexture(frame, "BORDER", name, true, 1)
        if corner then
            corner:SetPoint(point, frame, point, 0, 0)
            corners[point] = corner
        end
    end
    local function edge(atlas, from, fromPoint, to, toPoint)
        local a, b = corners[from], corners[to]
        if not (a and b) then return end
        local texture = atlasTexture(frame, "BORDER", atlas, true, 0)
        if not texture then return end
        texture:ClearAllPoints()
        texture:SetPoint(fromPoint[1], a, fromPoint[2], 0, 0)
        texture:SetPoint(toPoint[1], b, toPoint[2], 0, 0)
    end
    edge("_UI-Frame-Metal-EdgeTop", "TOPLEFT", { "TOPLEFT", "TOPRIGHT" }, "TOPRIGHT", { "TOPRIGHT", "TOPLEFT" })
    edge("_UI-Frame-Metal-EdgeBottom", "BOTTOMLEFT", { "BOTTOMLEFT", "BOTTOMRIGHT" }, "BOTTOMRIGHT", { "BOTTOMRIGHT", "BOTTOMLEFT" })
    edge("!UI-Frame-Metal-EdgeLeft", "TOPLEFT", { "TOPLEFT", "BOTTOMLEFT" }, "BOTTOMLEFT", { "BOTTOMLEFT", "TOPLEFT" })
    edge("!UI-Frame-Metal-EdgeRight", "TOPRIGHT", { "TOPRIGHT", "BOTTOMRIGHT" }, "BOTTOMRIGHT", { "BOTTOMRIGHT", "TOPRIGHT" })
end

function Skin.Frame(frame)
    if not frame or type(frame.CreateTexture) ~= "function" then return false end
    if frame.askForeverSkin then return true end
    if not hasAtlas(BACKGROUND) then return false end
    local border = nineSliceBorder(frame)
    local background = paintBackground(frame, border and BACKGROUND_INSET or MANUAL_INSET)
    frame.askForeverSkin = { background = background, border = border, method = border and "nineslice" or "manual" }
    if not border then manualBorder(frame) end
    return true
end

local function innerFrame(panel)
    local corners = {}
    local created = {}
    for _, piece in ipairs(INNER) do
        local texture = atlasTexture(panel, "BORDER", piece[1], true)
        if not texture then
            for index = 1, #created do created[index]:Hide() end
            return false
        end
        texture:SetPoint(piece[2], panel, piece[2], 0, 0)
        corners[piece[2]] = texture
        created[#created + 1] = texture
    end
    local function edge(atlas, a, ap, b, bp)
        local texture = atlasTexture(panel, "BORDER", atlas, true)
        if not texture then return end
        texture:SetPoint(ap[1], corners[a], ap[2], 0, 0)
        texture:SetPoint(bp[1], corners[b], bp[2], 0, 0)
        created[#created + 1] = texture
    end
    edge("_UI-Frame-InnerTopTile", "TOPLEFT", { "TOPLEFT", "TOPRIGHT" }, "TOPRIGHT", { "TOPRIGHT", "TOPLEFT" })
    edge("_UI-Frame-InnerBotTile", "BOTTOMLEFT", { "BOTTOMLEFT", "BOTTOMRIGHT" }, "BOTTOMRIGHT", { "BOTTOMRIGHT", "BOTTOMLEFT" })
    edge("!UI-Frame-InnerLeftTile", "TOPLEFT", { "TOPLEFT", "BOTTOMLEFT" }, "BOTTOMLEFT", { "BOTTOMLEFT", "TOPLEFT" })
    edge("!UI-Frame-InnerRightTile", "TOPRIGHT", { "TOPRIGHT", "BOTTOMRIGHT" }, "BOTTOMRIGHT", { "BOTTOMRIGHT", "TOPRIGHT" })
    return true
end

-- Panel interior con el fondo de la lista de recetas y el marco interior del juego. Si faltan
-- esos atlas, queda el backdrop con la paleta marrón.
function Skin.Panel(frame)
    if not frame or type(frame.CreateTexture) ~= "function" then return false end
    if frame.askForeverPanel ~= nil then return frame.askForeverPanel == true end
    local background = atlasTexture(frame, "BACKGROUND", LIST_BACKGROUND)
    if background and innerFrame(frame) then
        background:SetPoint("TOPLEFT", frame, "TOPLEFT", 2, -2)
        background:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", -2, 2)
        frame.askForeverPanel = true
        frame.askForeverPanelBackground = background
        return true
    end
    if background then background:Hide() end
    local Theme = ns.UI and ns.UI.Theme
    local palette = Theme and Theme.colors or {}
    local panelBg = palette.panelBg or { 0.05, 0.035, 0.02, 1 }
    local panelBorder = palette.panelBorder or { 0.45, 0.35, 0.22, 1 }
    if Theme and Theme.backdrop and type(frame.SetBackdrop) == "function" then
        frame:SetBackdrop(Theme.backdrop)
        if type(frame.SetBackdropColor) == "function" then
            frame:SetBackdropColor(panelBg[1], panelBg[2], panelBg[3], 1)
        end
        if type(frame.SetBackdropBorderColor) == "function" then
            frame:SetBackdropBorderColor(panelBorder[1], panelBorder[2], panelBorder[3], 1)
        end
    else
        local fallback = frame:CreateTexture(nil, "BACKGROUND")
        fallback:SetAllPoints(frame)
        fallback:SetColorTexture(panelBg[1], panelBg[2], panelBg[3], 0.9)
        frame.askForeverPanelBackground = fallback
    end
    frame.askForeverPanel = false
    return false
end

-- Atlas de la ilustración de un oficio, o nil si el cliente no la tiene.
function Skin.CardAtlas(profession)
    local suffix = CARDS[profession]
    if not suffix then return nil end
    for _, candidate in ipairs({ "Profession-background-card-" .. suffix, "Profession-overview-card-generic-" .. suffix }) do
        if hasAtlas(candidate) then return candidate end
    end
    return nil
end

-- Ilustración propia del oficio (la mesa de peletería, el botiquín…) al pie del marco.
function Skin.Card(frame, profession, fallbackProfession)
    if not (frame and frame.askForeverSkin) then return end
    local card = frame.askForeverSkin.card
    local suffix = CARDS[profession] or CARDS[fallbackProfession]
    local name
    if suffix then
        for _, candidate in ipairs({ "Profession-background-card-" .. suffix, "Profession-overview-card-generic-" .. suffix }) do
            if hasAtlas(candidate) then name = candidate; break end
        end
    end
    if not name then
        if card then card:Hide() end
        return
    end
    if not card then
        card = frame:CreateTexture(nil, "BACKGROUND", nil, 1)
        card:SetAlpha(CARD_ALPHA)
        frame.askForeverSkin.card = card
    end
    -- Proporción del atlas para que no se deforme ni se corte, y por encima del pie con los botones.
    local ratio = 1
    if type(C_Texture) == "table" and type(C_Texture.GetAtlasInfo) == "function" then
        local ok, info = pcall(C_Texture.GetAtlasInfo, name)
        if ok and type(info) == "table" and info.width and info.height and info.width > 0 then
            ratio = info.height / info.width
        end
    end
    local width = math.max(1, (frame:GetWidth() or 0) - 2 * MANUAL_INSET)
    card:ClearAllPoints()
    card:SetPoint("BOTTOM", frame, "BOTTOM", 0, CARD_BOTTOM)
    card:SetAtlas(name)
    card:SetSize(width, width * ratio)
    card:SetAlpha(CARD_ALPHA)
    card.atlasName = name
    card:Show()
end

-- Marco de ranura del juego alrededor de un icono. Devuelve false si el cliente no lo tiene.
function Skin.SlotFrame(frame)
    if not frame or type(frame.CreateTexture) ~= "function" then return false end
    if frame.askForeverSlot then return true end
    local slot = atlasTexture(frame, "OVERLAY", SLOT_FRAME)
    if not slot then return false end
    slot:SetPoint("TOPLEFT", frame, "TOPLEFT", -SLOT_OUTSET, SLOT_OUTSET)
    slot:SetPoint("BOTTOMRIGHT", frame, "BOTTOMRIGHT", SLOT_OUTSET, -SLOT_OUTSET)
    local back = atlasTexture(frame, "BACKGROUND", SLOT_BG)
    if back then back:SetAllPoints(frame) end
    frame.askForeverSlot = slot
    return true
end

-- Botón de cerrar del juego (la X de la esquina del marco), o nil si el cliente no tiene su plantilla.
function Skin.CloseButton(parent, onClick)
    local ok, button = pcall(CreateFrame, "Button", nil, parent, "UIPanelCloseButton")
    if not (ok and button) then return nil end
    button:SetScript("OnClick", onClick)
    return button
end
