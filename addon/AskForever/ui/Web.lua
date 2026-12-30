local ADDON, NS = ...

-- Acerca del addon: versión, direcciones de su guía y de las sugerencias (un addon no puede abrir el navegador, así que se copian) y lo que viene.
-- El mismo archivo vale para todos los addons. Cada uno pone lo suyo en NS.Coming = { es = { ... }, en = { ... } }: líneas de
-- cuatro palabras como mucho, sin fechas ni números.
local URL = "https://campfire.techmarc.es/"
-- El idioma elegido en el addon, si lo tiene; si no, el del juego.
local function spanish()
    local locale = type(NS.locale) == "string" and NS.locale or GetLocale and GetLocale() or "enUS"
    return locale:sub(1, 2) == "es"
end
local frame

-- Una dirección lista para copiar.
local function linkBox()
    local box = CreateFrame("EditBox", nil, frame, "InputBoxTemplate")
    box:SetHeight(22)
    box:SetAutoFocus(false)
    box:SetScript("OnEscapePressed", function() frame:Hide() end)
    box:SetScript("OnTextChanged", function(self, user) if user then self:SetText(self.link) self:HighlightText() end end)
    box:SetScript("OnMouseUp", function(self) self:SetFocus() self:HighlightText() end)
    box:SetScript("OnEditFocusLost", function(self) self:HighlightText(0, 0) end)
    box:SetScript("OnKeyDown", function(_, key)
        if key == "C" and (IsControlKeyDown() or IsMetaKeyDown()) then
            frame.hint:SetText(spanish() and "Copiado. Pégalo en tu navegador." or "Copied. Paste it in your browser.")
        end
    end)
    return box
end

local function setLink(box, link)
    box.link = link
    box:SetText(link)
    box:SetCursorPosition(0)
end

local function build()
    frame = CreateFrame("Frame", nil, UIParent, "ButtonFrameTemplate")
    frame:SetPoint("CENTER", 0, 120)
    frame:SetFrameStrata("DIALOG")
    frame:SetToplevel(true)
    frame:EnableMouse(true)
    frame:SetMovable(true)
    frame:SetClampedToScreen(true)
    frame:RegisterForDrag("LeftButton")
    frame:SetScript("OnDragStart", frame.StartMoving)
    frame:SetScript("OnDragStop", frame.StopMovingOrSizing)
    if _G.ButtonFrameTemplate_HidePortrait then _G.ButtonFrameTemplate_HidePortrait(frame) end
    if _G.ButtonFrameTemplate_HideButtonBar then _G.ButtonFrameTemplate_HideButtonBar(frame) end
    if frame.Inset then frame.Inset:Hide() end

    local logo = frame:CreateTexture(nil, "ARTWORK")
    logo:SetTexture("Interface\\AddOns\\" .. ADDON .. "\\Media\\Campfire")
    logo:SetSize(180, 90)
    logo:SetPoint("TOP", 0, -30)

    frame.text = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    frame.text:SetPoint("TOPLEFT", 22, -128)
    frame.text:SetPoint("TOPRIGHT", -22, -128)
    frame.text:SetSpacing(2)
    frame.box = linkBox()
    frame.box:SetPoint("TOPLEFT", frame.text, "BOTTOMLEFT", 10, -6)
    frame.box:SetPoint("TOPRIGHT", frame.text, "BOTTOMRIGHT", -4, -6)
    frame.comingTitle = frame:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    frame.comingTitle:SetPoint("TOP", frame.text, "BOTTOM", 0, -44)
    frame.coming = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    frame.coming:SetPoint("TOP", frame.comingTitle, "BOTTOM", 0, -8)
    frame.coming:SetSpacing(5)

    frame.ideas = linkBox()
    frame.ideas:SetPoint("BOTTOMLEFT", 32, 42)
    frame.ideas:SetPoint("BOTTOMRIGHT", -26, 42)
    frame.ask = frame:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    frame.ask:SetPoint("BOTTOM", 0, 70)

    frame.hint = frame:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
    frame.hint:SetPoint("BOTTOM", 0, 20)

    -- La caja se queda el teclado: en combate estorba.
    frame:RegisterEvent("PLAYER_REGEN_DISABLED")
    frame:SetScript("OnEvent", frame.Hide)
end

-- name: el del addon; page: su página en la web.
function NS.OpenWeb(name, page)
    if not frame then build() end
    local es = spanish()
    frame.link = URL .. page
    local version = C_AddOns and C_AddOns.GetAddOnMetadata and C_AddOns.GetAddOnMetadata(ADDON, "Version")
    if frame.SetTitle then frame:SetTitle(version and name .. " " .. version or name) end
    local coming = NS.Coming and NS.Coming[es and "es" or "en"] or {}
    frame:SetSize(400, 290 + (#coming > 0 and 48 + 18 * #coming or 0))
    frame.comingTitle:SetText(#coming > 0 and (es and "Lo que viene" or "What's coming") or "")
    frame.coming:SetText(table.concat(coming, "\n"))
    frame.text:SetText(string.format(es and "La guía con imágenes de %s, y todos nuestros addons." or "The illustrated guide to %s, and all our addons.", name))
    frame.ask:SetText(es and "¿Echas algo en falta? Pídelo aquí:" or "Missing something? Ask for it here:")
    frame.hint:SetText(es and "Pulsa Ctrl+C para copiar la dirección." or "Press Ctrl+C to copy the address.")
    frame:Show()
    setLink(frame.ideas, URL .. "ideas/" .. page)
    setLink(frame.box, frame.link)
    frame.box:SetFocus()
    frame.box:HighlightText()
    return frame
end
