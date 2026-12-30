local _, ns = ...

ns.UI = ns.UI or {}

function ns.UI.OpenMenu(owner)
    if type(MenuUtil) ~= 'table' or type(MenuUtil.CreateContextMenu) ~= 'function' then
        ns.UI.ToggleMain()
        return
    end
    MenuUtil.CreateContextMenu(owner, function(_, root)
        root:CreateTitle('AskForever')
        root:CreateButton(ns.L.MENU_OPEN, function() ns.UI.ShowMain() end)
        root:CreateButton(ns.L.MENU_NEW, function() ns.UI.NewConversation() end)
        root:CreateButton(ns.L.HELP_BUTTON_TIP, function() ns.UI.ShowHelp() end)
        root:CreateButton(ns.L.MENU_OPTIONS, function() ns.UI.OpenOptions() end)
        root:CreateButton(ns.L.MENU_ABOUT, function() ns.UI.ShowAbout() end)
    end)
end
