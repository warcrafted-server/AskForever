local _, ns = ...

ns.UI = ns.UI or {}

local Theme = ns.UI.Theme
local colors = Theme.colors

local MAX_HISTORY_LINES = 200
local MIN_WINDOW_WIDTH = 420
local MIN_WINDOW_HEIGHT = 340
local MAX_WINDOW_WIDTH = 1100
local MAX_WINDOW_HEIGHT = 900

local mainFrame
local historyPanel
local history
local editBox
local summaryText
local sentThisOpening = false
local pendingNewConv = false
local hiddenAt = 0
local NEW_CONV_AFTER = 120

local function AddHistory(text, color)
    history:AddMessage(text, color[1], color[2], color[3])
end

local function SavePosition(frame)
    local point, _, relPoint, x, y = frame:GetPoint(1)
    if not point then
        return
    end
    if type(AskForeverDB) ~= 'table' then
        AskForeverDB = {}
    end
    if type(AskForeverDB.window) ~= 'table' then
        AskForeverDB.window = {}
    end
    AskForeverDB.window.point = point
    AskForeverDB.window.relPoint = relPoint
    AskForeverDB.window.x = x
    AskForeverDB.window.y = y
end

local function SaveSize(frame)
    if type(AskForeverDB) ~= 'table' then
        AskForeverDB = {}
    end
    if type(AskForeverDB.window) ~= 'table' then
        AskForeverDB.window = {}
    end
    AskForeverDB.window.w = frame:GetWidth()
    AskForeverDB.window.h = frame:GetHeight()
end

local function RestoreSize(frame)
    local saved = type(AskForeverDB) == 'table' and AskForeverDB.window
    if type(saved) ~= 'table' then
        return
    end
    local width, height = saved.w, saved.h
    if type(width) == 'number' and width == width and width >= MIN_WINDOW_WIDTH
        and width <= MAX_WINDOW_WIDTH and type(height) == 'number' and height == height
        and height >= MIN_WINDOW_HEIGHT and height <= MAX_WINDOW_HEIGHT then
        frame:SetSize(width, height)
    end
end

local function RestorePosition(frame)
    frame:ClearAllPoints()
    local saved = type(AskForeverDB) == 'table' and AskForeverDB.window
    if type(saved) == 'table' and saved.point then
        frame:SetPoint(saved.point, UIParent, saved.relPoint or saved.point, saved.x or 0, saved.y or 0)
    else
        frame:SetPoint('CENTER', UIParent, 'CENTER', 0, 0)
    end
end

local function Protected(fn, ...)
    if type(fn) ~= 'function' then
        return nil
    end
    local ok, result = pcall(fn, ...)
    if ok then
        return result
    end
    return nil
end

local function BuildSummary()
    local level = Protected(UnitLevel, 'player')
    local race = Protected(UnitRace, 'player')
    local class = Protected(UnitClass, 'player')
    local zone = Protected(GetRealZoneText)
    if zone == nil or zone == '' then
        zone = Protected(GetZoneText)
    end
    local text = ns.L.CTX_SUMMARY:format(
        level and tostring(level) or '',
        race or '',
        class or '',
        zone or ''
    )
    text = text:gsub('%s+', ' '):gsub('^%s*·%s*', ''):gsub('%s*·%s*$', ''):gsub('^%s+', '')
    return text
end

local function ConversationNumber()
    if type(AskForeverDB) ~= 'table' then
        AskForeverDB = {}
    end
    if type(AskForeverDB.transport) ~= 'table' then
        AskForeverDB.transport = {}
    end
    local conv = AskForeverDB.transport.conv
    if type(conv) ~= 'number' or conv ~= math.floor(conv) then
        conv = 1
        AskForeverDB.transport.conv = conv
    end
    return conv
end

local function AdvanceConversation()
    local nextConv = ConversationNumber() + 1
    if nextConv > 65535 then
        nextConv = 1
    end
    AskForeverDB.transport.conv = nextConv
end

local function SendQuestion(text)
    local question = (text or ''):match('^%s*(.-)%s*$')
    if question == '' then
        return
    end
    AddHistory(question, colors.title)
    AddHistory(ns.L.PROMPT_READY, colors.textDim)
    ns.UI.lastQuestion = question
    editBox:SetText('')
    editBox:ClearFocus()

    local inCombat = InCombatLockdown()
    local wx, wy, ww, wh = ns.UI.GetChatRect()
    local extra
    if wx ~= nil then
        extra = { wx = wx, wy = wy, ww = ww, wh = wh }
    end
    local accepted = ns.Transport.Send(question, nil, ConversationNumber(), nil, extra)
    if accepted then
        sentThisOpening = true
        AddHistory(inCombat and ns.L.QUEUED_COMBAT or ns.L.SENT_STRIP, colors.textDim)
    else
        AddHistory(ns.L.SEND_FAILED, colors.missing)
    end
end

local function CopyPrompt()
    local question = ns.UI.lastQuestion
    if not question then
        AddHistory(ns.L.NO_QUESTION, colors.missing)
        return
    end
    local ctx = ns.Context.Collect()
    local prompt = ns.Prompt.Build(question, ctx)
    ns.UI.ShowCopyBox(prompt)
end

local function EnsureMainFrame()
    if mainFrame then
        return mainFrame
    end

    mainFrame = ns.UI.CreateWindow('AskForeverMainFrame', 480, 400, ns.L.WINDOW_TITLE)
    ns.UI.AddSpecialFrame('AskForeverMainFrame')
    local body = mainFrame.body

    if type(mainFrame.SetResizable) == 'function' then
        pcall(mainFrame.SetResizable, mainFrame, true)
    end
    local resizeBoundsSet = false
    if type(mainFrame.SetResizeBounds) == 'function' then
        resizeBoundsSet = pcall(mainFrame.SetResizeBounds, mainFrame, MIN_WINDOW_WIDTH,
                                MIN_WINDOW_HEIGHT, MAX_WINDOW_WIDTH, MAX_WINDOW_HEIGHT)
    end
    if not resizeBoundsSet then
        if type(mainFrame.SetMinResize) == 'function' then
            pcall(mainFrame.SetMinResize, mainFrame, MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
        end
        if type(mainFrame.SetMaxResize) == 'function' then
            pcall(mainFrame.SetMaxResize, mainFrame, MAX_WINDOW_WIDTH, MAX_WINDOW_HEIGHT)
        end
    end

    -- Texturas de flecha del juego: la fuente por defecto no tiene los caracteres ▲/▼.
    local function CreateScrollButton(direction, amount, tip)
        local base = 'Interface\\Buttons\\UI-ScrollBar-Scroll' .. direction .. 'Button-'
        local button = CreateFrame('Button', nil, body)
        button:SetSize(26, 26)
        button:SetNormalTexture(base .. 'Up')
        button:SetPushedTexture(base .. 'Down')
        button:SetDisabledTexture(base .. 'Disabled')
        button:SetHighlightTexture(base .. 'Highlight', 'ADD')
        button:SetScript('OnClick', function()
            if ns.Transport and type(ns.Transport.SendUi) == 'function' then
                ns.Transport.SendUi('scroll', amount)
            end
        end)
        button:SetScript('OnEnter', function(self)
            GameTooltip:SetOwner(self, 'ANCHOR_TOP')
            GameTooltip:SetText(tip)
            GameTooltip:AddLine('Addon: AskForever', 0.5, 0.75, 1)
            GameTooltip:Show()
        end)
        button:SetScript('OnLeave', function()
            GameTooltip:Hide()
        end)
        return button
    end

    local scrollDownButton = CreateScrollButton('Down', 6, ns.L.SCROLL_DOWN_TIP)
    scrollDownButton:SetPoint('TOPRIGHT', body, 'TOPRIGHT', -4, -2)
    local scrollUpButton = CreateScrollButton('Up', -6, ns.L.SCROLL_UP_TIP)
    scrollUpButton:SetPoint('TOPRIGHT', scrollDownButton, 'TOPLEFT', -2, 0)

    summaryText = ns.UI.CreateText(body, Theme.font.small, colors.textDim)
    summaryText:SetPoint('TOPLEFT', body, 'TOPLEFT', 10, -8)
    summaryText:SetPoint('TOPRIGHT', scrollDownButton, 'TOPLEFT', -4, 0)
    summaryText:SetJustifyH('LEFT')
    summaryText:SetText('')

    historyPanel = ns.UI.CreatePanel(body)
    historyPanel:SetPoint('TOPLEFT', body, 'TOPLEFT', 8, -32)
    historyPanel:SetPoint('BOTTOMRIGHT', body, 'BOTTOMRIGHT', -8, 92)

    history = CreateFrame('ScrollingMessageFrame', nil, historyPanel)
    history:SetPoint('TOPLEFT', historyPanel, 'TOPLEFT', 8, -8)
    history:SetPoint('BOTTOMRIGHT', historyPanel, 'BOTTOMRIGHT', -8, 8)
    history:SetFontObject(ChatFontNormal or Theme.font.body)
    history:SetJustifyH('LEFT')
    history:SetFading(false)
    history:SetMaxLines(MAX_HISTORY_LINES)
    history:EnableMouse(true)
    history:EnableMouseWheel(true)
    local function OnChatMouseWheel(_, delta)
        if delta > 0 then
            history:ScrollUp()
        else
            history:ScrollDown()
        end
        if ns.Transport and type(ns.Transport.SendUi) == 'function' then
            ns.Transport.SendUi('scroll', -delta * 3)
        end
    end
    history:SetScript('OnMouseWheel', OnChatMouseWheel)
    historyPanel:EnableMouse(true)
    historyPanel:EnableMouseWheel(true)
    historyPanel:SetScript('OnMouseWheel', OnChatMouseWheel)

    editBox = ns.UI.CreateInput(body)
    editBox:SetPoint('BOTTOMLEFT', body, 'BOTTOMLEFT', 8, 60)
    editBox:SetPoint('BOTTOMRIGHT', body, 'BOTTOMRIGHT', -96, 60)
    editBox:SetHeight(24)
    editBox:SetMaxLetters(500)
    editBox:SetScript('OnEnterPressed', function(self)
        SendQuestion(self:GetText())
    end)
    editBox:SetScript('OnEscapePressed', function(self)
        self:ClearFocus()
    end)

    local sendButton = ns.UI.CreateButton(body, ns.L.SEND, 80, 24, function()
        SendQuestion(editBox:GetText())
    end)
    sendButton:SetPoint('BOTTOMRIGHT', body, 'BOTTOMRIGHT', -8, 60)

    local copyButton = ns.UI.CreateButton(body, ns.L.COPY_PROMPT, 150, 24, CopyPrompt)
    copyButton:SetPoint('BOTTOMLEFT', body, 'BOTTOMLEFT', 8, 16)
    if copyButton.GetFontString then
        local label = copyButton:GetFontString()
        if label then
            label:SetTextColor(colors.title[1], colors.title[2], colors.title[3])
        end
    end

    local reportButton
    if ns.DevReport and type(ns.DevReport.Attach) == 'function' then
        local ok, button = pcall(ns.DevReport.Attach, body, editBox, AddHistory, colors,
                                 ConversationNumber)
        if ok then
            reportButton = button
        end
    end

    local helpButton = ns.UI.CreateButton(body, ns.L.HELP_BUTTON, 24, 24, function()
        if type(ns.UI.ShowHelp) == 'function' then
            ns.UI.ShowHelp()
        end
    end)
    helpButton:SetPoint('BOTTOMRIGHT', body, 'BOTTOMRIGHT', -8, 16)
    helpButton:SetScript('OnEnter', function(self)
        GameTooltip:SetOwner(self, 'ANCHOR_TOP')
        GameTooltip:SetText(ns.L.HELP_BUTTON_TIP)
        GameTooltip:AddLine('Addon: AskForever', 0.5, 0.75, 1)
        GameTooltip:Show()
    end)
    helpButton:SetScript('OnLeave', function()
        GameTooltip:Hide()
    end)

    local newButton = ns.UI.CreateButton(body, '+', 24, 24, function()
        ns.UI.NewConversation()
    end)
    newButton:SetPoint('RIGHT', helpButton, 'LEFT', -4, 0)
    newButton:SetScript('OnEnter', function(self)
        GameTooltip:SetOwner(self, 'ANCHOR_TOP')
        GameTooltip:SetText(ns.L.MENU_NEW)
        GameTooltip:AddLine(ns.L.NEW_TIP, 0.8, 0.8, 0.8, true)
        GameTooltip:AddLine('Addon: AskForever', 0.5, 0.75, 1)
        GameTooltip:Show()
    end)
    newButton:SetScript('OnLeave', function()
        GameTooltip:Hide()
    end)

    if reportButton then
        reportButton:ClearAllPoints()
        reportButton:SetPoint('BOTTOMRIGHT', newButton, 'BOTTOMLEFT', -8, 0)
    end

    local sizeGrip = CreateFrame('Button', nil, mainFrame)
    sizeGrip:SetSize(16, 16)
    sizeGrip:SetPoint('BOTTOMRIGHT', mainFrame, 'BOTTOMRIGHT', -4, 4)
    sizeGrip:SetNormalTexture('Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Up')
    sizeGrip:SetPushedTexture('Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Down')
    sizeGrip:SetHighlightTexture('Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Highlight', 'ADD')
    sizeGrip:SetScript('OnMouseDown', function()
        mainFrame:StartSizing('BOTTOMRIGHT')
    end)
    sizeGrip:SetScript('OnMouseUp', function()
        mainFrame:StopMovingOrSizing()
        SaveSize(mainFrame)
        if mainFrame.onMoveStop then
            mainFrame.onMoveStop()
        end
    end)

    local note = ns.UI.CreateText(body, Theme.font.small, colors.textDim)
    note:SetPoint('LEFT', copyButton, 'RIGHT', 10, 0)
    if reportButton then
        note:SetPoint('RIGHT', reportButton, 'LEFT', -10, 0)
    else
        note:SetPoint('RIGHT', newButton, 'LEFT', -10, 0)
    end
    note:SetJustifyH('LEFT')
    note:SetText(ns.L.OFFLINE_NOTE)

    mainFrame:SetScript('OnShow', function()
        -- Otras ventanas (talentos, mochila…) cierran esta al abrirse: si se reabre
        -- enseguida, la conversación sigue y no se pierden las respuestas.
        if pendingNewConv and (GetTime() - hiddenAt) > NEW_CONV_AFTER then
            AdvanceConversation()
        end
        pendingNewConv = false
        sentThisOpening = false
        ConversationNumber()
        summaryText:SetText(BuildSummary())
        editBox:SetFocus()
        if ns.Transport and type(ns.Transport.SendUi) == 'function' then
            ns.Transport.SendUi('open')
        end
    end)
    mainFrame:SetScript('OnHide', function()
        editBox:ClearFocus()
        if sentThisOpening then
            pendingNewConv = true
            hiddenAt = GetTime()
            sentThisOpening = false
        end
        if ns.Transport and type(ns.Transport.SendUi) == 'function' then
            ns.Transport.SendUi('close')
        end
    end)
    mainFrame.onMoveStop = function()
        SavePosition(mainFrame)
        if ns.Transport and type(ns.Transport.SendUi) == 'function' then
            ns.Transport.SendUi('move')
        end
    end

    RestoreSize(mainFrame)
    RestorePosition(mainFrame)
    return mainFrame
end

function ns.UI.GetChatRect()
    if not mainFrame or not historyPanel then
        return nil
    end
    local shownOk, shown = pcall(mainFrame.IsShown, mainFrame)
    if not shownOk or not shown then
        return nil
    end
    local panelOk, left, top, width, height, scale = pcall(function()
        return historyPanel:GetLeft(), historyPanel:GetTop(),
               historyPanel:GetWidth(), historyPanel:GetHeight(),
               historyPanel:GetEffectiveScale()
    end)
    if not panelOk then
        return nil
    end
    if type(left) ~= 'number' or type(top) ~= 'number'
        or type(width) ~= 'number' or type(height) ~= 'number'
        or type(scale) ~= 'number' then
        return nil
    end
    if left ~= left or top ~= top or width ~= width or height ~= height or scale ~= scale then
        return nil
    end
    if width <= 0 or height <= 0 or scale <= 0 then
        return nil
    end
    if type(GetPhysicalScreenSize) ~= 'function' then
        return nil
    end
    local sizeOk, physW, physH = pcall(GetPhysicalScreenSize)
    if not sizeOk or type(physW) ~= 'number' or type(physH) ~= 'number' then
        return nil
    end
    if physW <= 0 or physH <= 0 or physW ~= physW or physH ~= physH then
        return nil
    end

    local unitsToPx = (physH / 768) * scale
    local wx = math.floor(left * unitsToPx + 0.5)
    local wy = math.floor(physH - top * unitsToPx + 0.5)
    local ww = math.floor(width * unitsToPx + 0.5)
    local wh = math.floor(height * unitsToPx + 0.5)
    if wx < 0 or wy < 0 or ww <= 0 or wh <= 0 then
        return nil
    end
    return wx, wy, ww, wh
end

-- AskForever App pinta las respuestas por encima del juego: una ventana que cruce ese recuadro
-- quedaría tapada. Se ponen al lado y, si no caben, las respuestas se esconden mientras tanto.
local satellites = {}
local wasCovered = false

local function Bounds(frame)
    local left, bottom, width, height = frame:GetRect()
    local scale = frame:GetEffectiveScale()
    if type(left) ~= 'number' or type(width) ~= 'number' or type(scale) ~= 'number' then
        return nil
    end
    return left * scale, bottom * scale, (left + width) * scale, (bottom + height) * scale
end

local function Crosses(a, b)
    local aLeft, aBottom, aRight, aTop = Bounds(a)
    local bLeft, bBottom, bRight, bTop = Bounds(b)
    if not aLeft or not bLeft then
        return false
    end
    return aLeft < bRight and bLeft < aRight and aBottom < bTop and bBottom < aTop
end

function ns.UI.IsChatCovered()
    wasCovered = false
    if not mainFrame or not historyPanel or not mainFrame:IsShown() then
        return false
    end
    for _, frame in ipairs(satellites) do
        if frame:IsShown() and Crosses(frame, historyPanel) then
            wasCovered = true
        end
    end
    return wasCovered
end

local function RefreshCover()
    if not mainFrame or not mainFrame:IsShown() then
        return
    end
    local before = wasCovered
    if ns.UI.IsChatCovered() ~= before then
        ns.Transport.SendUi('move')
    end
end

local function MoveBeside(frame)
    if not mainFrame or not mainFrame:IsShown() or not Crosses(frame, mainFrame) then
        return
    end
    local left, _, right = Bounds(mainFrame)
    local _, _, screenRight = Bounds(UIParent)
    local width = frame:GetWidth() * frame:GetEffectiveScale()
    if not left or not screenRight then
        return
    end
    if right + width <= screenRight then
        frame:ClearAllPoints()
        frame:SetPoint('TOPLEFT', mainFrame, 'TOPRIGHT', 0, 0)
    elseif left - width >= 0 then
        frame:ClearAllPoints()
        frame:SetPoint('TOPRIGHT', mainFrame, 'TOPLEFT', 0, 0)
    end
end

function ns.UI.KeepClearOfChat(frame)
    for _, known in ipairs(satellites) do
        if known == frame then
            return
        end
    end
    satellites[#satellites + 1] = frame
    local function OnShow()
        pcall(MoveBeside, frame)
        pcall(RefreshCover)
    end
    frame:HookScript('OnShow', OnShow)
    frame:HookScript('OnHide', function()
        pcall(RefreshCover)
    end)
    frame:HookScript('OnDragStop', function()
        pcall(RefreshCover)
    end)
    frame.onMoveStop = function()
        pcall(RefreshCover)
    end
    if frame:IsShown() then
        OnShow()
    end
end

function ns.UI.ShowMain()
    EnsureMainFrame():Show()
end

function ns.UI.NewConversation()
    local frame = EnsureMainFrame()
    AdvanceConversation()
    pendingNewConv = false
    sentThisOpening = false
    ns.UI.lastQuestion = nil
    history:Clear()
    if not frame:IsShown() then
        frame:Show()
        return
    end
    editBox:SetFocus()
    ns.Transport.SendUi('open')
end

function ns.UI.ToggleMain()
    local frame = EnsureMainFrame()
    if frame:IsShown() then
        frame:Hide()
    else
        frame:Show()
    end
end

function ns.UI.ResetPosition()
    if type(AskForeverDB) == 'table' then
        AskForeverDB.window = nil
    end
    if mainFrame then
        mainFrame:ClearAllPoints()
        mainFrame:SetPoint('CENTER', UIParent, 'CENTER', 0, 0)
    end
end
