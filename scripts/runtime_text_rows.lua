local labels = {}
local ready = false

function OnDestroy()
    for _, control in ipairs(labels) do
        if control.alive then game.DestroyClientUIControl(control) end
    end
    labels = {}
    ready = false
end

function OnStart()
    if ready then return end
    local cellX, cellY = MOUNT.width / MOUNT.grid_width, MOUNT.height / MOUNT.grid_height
    local ok, detail = pcall(function()
        for _, row in ipairs(DATA.tiles) do
            local control = game.InstantiateClientUIControl(MOUNT.template_index, script.object)
            assert(control and control.alive, "无法创建文本框，请核对文本模板索引和剩余控件数。")
            labels[#labels + 1] = control
            layoutTextRow(control, row, cellX, cellY, MOUNT.width, MOUNT.height)
            control:SetActive(true)
            control:SetVisible(true)
        end
    end)
    if not ok then OnDestroy(); error(detail, 0) end
    ready = true
    print("已创建 " .. #labels .. " 个图元文本框。")
end
