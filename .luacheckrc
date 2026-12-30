std = 'lua51'
max_line_length = 120

globals = {
    'AskForeverDB',
    'AskForever_Toggle',
    'BINDING_HEADER_ASKFOREVER',
    'BINDING_NAME_ASKFOREVER_TOGGLE',
    'SLASH_ASKFOREVER1',
    'SLASH_ASKFOREVER2',
    'SLASH_ASKFOREVERDISPLAY1',
    'SlashCmdList',
}

read_globals = {
    'CreateSettingsButtonInitializer',
    'DEFAULT_CHAT_FRAME',
    'HideUIPanel',
    'IsControlKeyDown',
    'IsMetaKeyDown',
    'MenuUtil',
    'Settings',
    'SettingsPanel',
    'AskForeverSlotData',
    'bit',
    'ButtonFrameTemplate_HideButtonBar',
    'C_AddOns',
    'C_CVar',
    'C_Map',
    'C_Timer',
    'C_QuestLog',
    'ChatFontNormal',
    'GetTime',
    'ConsoleGetAllCommands',
    'CreateFrame',
    'date',
    'GameFontHighlightSmall',
    'GameFontNormalLarge',
    'GameTooltip',
    'GetAddOnInfo',
    'GetAddOnMetadata',
    'GetCVar',
    'GetCursorPosition',
    'GetLocale',
    'GetNumQuestLogEntries',
    'GetPhysicalScreenSize',
    'GetQuestLogTitle',
    'GetRealZoneText',
    'GetSubZoneText',
    'GetZoneText',
    'InCombatLockdown',
    'IsAddOnLoaded',
    'LoadAddOn',
    'Minimap',
    'UIParent',
    'UISpecialFrames',
    'UnitClass',
    'UnitFactionGroup',
    'UnitLevel',
    'UnitRace',
}

exclude_files = { 'build/', 'companion/' }

-- Módulos comunes a todos los addons y textos traducidos: no se parten las líneas aquí.
files['addon/AskForever/ui/Web.lua'] = { max_line_length = false }
files['addon/AskForever/locales'] = { max_line_length = false }
