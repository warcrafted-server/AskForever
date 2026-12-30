local ADDON, NS = ...

-- Avisa de que hay una versión nueva. Un addon no puede mirar en internet: las copias se dicen su versión unas a otras con
-- mensajes ocultos, en la hermandad y en el grupo. Solo viajan el nombre del addon y su versión, nunca en combate ni dentro
-- de estancias.
-- El mismo archivo vale para todos los addons: guarda lo suyo en <Addon>DB.updates y pone un punto en <Addon>MinimapButton,
-- o en el botón que devuelva NS.UpdateButton().
local Updates = {}
NS.Updates = Updates

local PREFIX = "CampfireVer"          -- el mismo en todos nuestros addons; cada uno solo lee lo de su nombre
local NAME = (ADDON:gsub("Dev$", ""))
local FIRST_MIN, FIRST_MAX = 15, 45   -- segundos tras entrar; al azar, para que varios addons no hablen a la vez
local REPLY_MIN, REPLY_MAX = 3, 12    -- al azar, para que conteste uno solo
local GAP, REPLY_GAP = 120, 20        -- segundos entre dos mensajes por el mismo canal
local ROUND = 600                     -- segundos entre dos anuncios
local FORGET = 14 * 24 * 60 * 60      -- una versión que nadie menciona en este tiempo se olvida

local TEXTS = {
    en = { "A new version is available: %s", "Tell me about new versions",
        "Compares your version with your guild's and your group's, and tells you when there is a newer one." },
    es = { "Hay una versión nueva: %s", "Avisar de versiones nuevas",
        "Compara tu versión con la de tu hermandad y tu grupo, y te avisa si hay una más nueva." },
    de = { "Neue Version verfügbar: %s", "Neue Versionen melden",
        "Vergleicht deine Version mit der deiner Gilde und Gruppe und meldet, wenn es eine neuere gibt." },
    fr = { "Nouvelle version disponible : %s", "Signaler les nouveautés",
        "Compare votre version à celle de votre guilde et de votre groupe, et vous prévient s'il y en a une plus récente." },
    it = { "È disponibile una nuova versione: %s", "Avvisa di nuove versioni",
        "Confronta la tua versione con quella della tua gilda e del tuo gruppo e ti avvisa se ce n'è una più recente." },
    pt = { "Há uma nova versão: %s", "Avisar de novas versões",
        "Compara a sua versão com a da sua guilda e do seu grupo e avisa se há uma mais nova." },
    ru = { "Доступна новая версия: %s", "Сообщать о новых версиях",
        "Сравнивает вашу версию с версией у гильдии и группы и сообщает, когда появляется более новая." },
    ko = { "새 버전이 있습니다: %s", "새 버전 알림",
        "길드원 및 파티원의 버전과 비교하여 더 새로운 버전이 있으면 알려 줍니다." },
    zhCN = { "有新版本：%s", "提示新版本", "与公会和队伍成员的版本比较，有更新的版本时提醒你。" },
    zhTW = { "有新版本：%s", "提示新版本", "與公會和隊伍成員的版本比較，有更新的版本時提醒你。" },
}

local own                             -- { mayor, menor, parche }; nil en las copias de desarrollo
local lastSent, lastEqual, refused, replying = {}, {}, {}, {}
local groupSize = 0
local dotted, dot                     -- el botón que lleva el punto, y el punto

-- El idioma elegido en el addon, si lo tiene; si no, el del juego.
local function texts()
    local locale = type(NS.locale) == "string" and NS.locale or GetLocale and GetLocale() or "enUS"
    return TEXTS[locale] or TEXTS[locale:sub(1, 2)] or TEXTS.en
end

local function parse(text)
    if type(text) ~= "string" then return nil end
    local a, b, c = text:match("^v?(%d%d?%d?)%.(%d%d?%d?)%.(%d%d?%d?)$")
    if not a then return nil end
    return { tonumber(a), tonumber(b), tonumber(c) }
end

local function compare(a, b)
    for i = 1, 3 do
        if a[i] ~= b[i] then return a[i] < b[i] and -1 or 1 end
    end
    return 0
end

local function toText(version) return table.concat(version, ".") end

local function store()
    local db = _G[NAME .. "DB"]
    if type(db) ~= "table" then return nil end
    if type(db.updates) ~= "table" then db.updates = {} end
    return db.updates
end

-- La versión más nueva que llevan otros jugadores, o nil.
function Updates.Available()
    local known = store()
    if not own or not known or known.off or not known.version then return nil end
    local version = parse(known.version)
    if not version or compare(version, own) <= 0 or time() - (tonumber(known.at) or 0) > FORGET then
        known.version, known.at = nil, nil
        return nil
    end
    return known.version
end

-- El aviso ya escrito, o nil si no hay versión nueva.
function Updates.Line()
    local version = Updates.Available()
    return version and texts()[1]:format(version)
end

-- Nombre y ayuda de su casilla en las opciones.
function Updates.Option() return texts()[2], texts()[3] end

-- El botón puede crearse después de entrar: se busca cada vez.
local function refresh()
    local button
    if NS.UpdateButton then button = NS.UpdateButton() else button = _G[NAME .. "MinimapButton"] end
    if button and button ~= dotted then
        dotted = button
        dot = button:CreateTexture(nil, "OVERLAY", nil, 7)
        dot:SetTexture("Interface\\AddOns\\" .. ADDON .. "\\Media\\Update")
        if button:GetWidth() < 28 then
            dot:SetSize(12, 12)
            dot:SetPoint("CENTER", button, "BOTTOMRIGHT", -2, 3)
        else
            -- A la izquierda si a la derecha ya hay un contador.
            dot:SetSize(16, 16)
            dot:SetPoint("CENTER", button, button.badgeDot and "BOTTOMLEFT" or "BOTTOMRIGHT", button.badgeDot and 5 or -5, 7)
        end
        button:HookScript("OnEnter", function(self)
            local line = Updates.Line()
            if line and GameTooltip:IsOwned(self) then
                GameTooltip:AddLine(line, 0.25, 1, 0.25, true)
                GameTooltip:Show()
            end
        end)
    end
    if dot then dot:SetShown(Updates.Available() ~= nil) end
end

function Updates.IsEnabled()
    local known = store()
    return not (known and known.off)
end

function Updates.SetEnabled(value)
    local known = store()
    if not known then return end
    known.off = not value or nil
    refresh()
end

local function blocked()
    return InCombatLockdown() or IsInInstance()
        or (C_ChatInfo.InChatMessagingLockdown and C_ChatInfo.InChatMessagingLockdown())
end

local function groupChannel()
    if not IsInGroup() then return nil end
    return IsInRaid() and "RAID" or "PARTY"
end

local function send(channel, gap)
    if not own or not channel or refused[channel] or not Updates.IsEnabled() or blocked() then return end
    if channel == "GUILD" and not IsInGuild() then return end
    if channel ~= "GUILD" and groupChannel() ~= channel then return end
    local now = GetTime()
    if lastSent[channel] and now - lastSent[channel] < (gap or GAP) then return end
    lastSent[channel] = now
    local ok, result = pcall(C_ChatInfo.SendAddonMessage, PREFIX, NAME .. " " .. toText(own), channel)
    local results = Enum and Enum.SendAddonMessageResult
    if not ok or (results and result == results.InvalidChatType) then refused[channel] = true end
end

local function announce()
    send("GUILD")
    send(groupChannel())
    refresh()
end

local function reply(channel)
    if replying[channel] then return end
    replying[channel] = true
    local heard = GetTime()
    C_Timer.After(math.random(REPLY_MIN, REPLY_MAX), function()
        replying[channel] = nil
        if lastEqual[channel] and lastEqual[channel] >= heard then return end
        send(channel, REPLY_GAP)
    end)
end

local function onMessage(prefix, text, channel)
    if issecretvalue and (issecretvalue(prefix) or issecretvalue(text) or issecretvalue(channel)) then return end
    if prefix ~= PREFIX or type(text) ~= "string" then return end
    local name, number = text:match("^(%S+) (%S+)$")
    local version = name == NAME and parse(number)
    if not version then return end
    local order = compare(version, own)
    if order >= 0 then lastEqual[channel] = GetTime() end
    if order < 0 then
        if channel == "GUILD" or channel == groupChannel() then reply(channel) end
        return
    end
    -- Cualquiera puede mandar un número inventado: un salto imposible no cuenta.
    if order == 0 or version[1] > own[1] + 1 then return end
    local saved = store()
    if not saved then return end
    local known = parse(Updates.Available())
    if known and compare(version, known) < 0 then return end
    saved.version, saved.at = toText(version), time()
    refresh()
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_LOGIN")
frame:SetScript("OnEvent", function(self, event, ...)
    if event == "CHAT_MSG_ADDON" then
        onMessage(...)
    elseif event == "GROUP_ROSTER_UPDATE" then
        local size = GetNumGroupMembers() or 0
        if size > groupSize then
            C_Timer.After(math.random(REPLY_MIN, REPLY_MAX), function() send(groupChannel()) end)
        end
        groupSize = size
    elseif event == "PLAYER_LOGIN" then
        self:UnregisterEvent("PLAYER_LOGIN")
        local get = C_AddOns and C_AddOns.GetAddOnMetadata
        -- La copia de desarrollo no participa: anunciaría versiones que nadie puede descargar.
        own = ADDON == NAME and get and parse(get(ADDON, "Version")) or nil
        if not own or not (C_ChatInfo and C_ChatInfo.SendAddonMessage and C_ChatInfo.RegisterAddonMessagePrefix) then
            own = nil
            return
        end
        C_ChatInfo.RegisterAddonMessagePrefix(PREFIX)
        groupSize = GetNumGroupMembers() or 0
        self:RegisterEvent("CHAT_MSG_ADDON")
        self:RegisterEvent("GROUP_ROSTER_UPDATE")
        C_Timer.After(3, refresh)
        C_Timer.After(math.random(FIRST_MIN, FIRST_MAX), function()
            announce()
            C_Timer.NewTicker(ROUND, announce)
        end)
    end
end)
