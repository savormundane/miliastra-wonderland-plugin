-- Generated data and the mount settings are local to the assembled script.
local tiles = {}
local started = false
local tracks = {}
local elapsed = 0

local function show(visible)
    for _, tile in ipairs(tiles) do
        if tile.alive then
            tile:SetVisible(visible)
        end
    end
end

function OnDestroy()
    if MOUNT.motion then script:EnableUpdate(false) end
    for _, tile in ipairs(tiles) do
        if tile.alive then
            game.DestroyClientUIControl(tile)
        end
    end
    tiles = {}
    for _, track in ipairs(tracks) do
        if track.group and track.group.alive then game.DestroyClientUIControl(track.group) end
    end
    tracks = {}
end

function OnStart()
    if started then
        return
    end
    started = true
    local textCount, hasText = 0, false
    local ok, detail = pcall(function()
        for layerIndex, layer in ipairs(LAYERS) do
            local scale = math.min(MOUNT.width / layer.w, MOUNT.height / layer.h)
            local sx = MOUNT.stretch and MOUNT.width / layer.w or scale
            local sy = MOUNT.stretch and MOUNT.height / layer.h or scale
            local keys = MOUNT.motion and MOUNT.motion.tracks[layerIndex]
            local track
            if keys and #keys > 0 then
                track = {keys = keys, index = 1, parts = {}, sx = sx, sy = sy, dx = 0, dy = 0}
                tracks[#tracks + 1] = track
                if MOUNT.motion.container_template_index and #(layer.rects or layer.shapes or layer.tiles) > 0 then
                    local group = game.InstantiateClientUIControl(MOUNT.motion.container_template_index, script.object)
                    assert(group and group.alive, "无法创建动画图层。请核对空容器模板索引和剩余控件预算。")
                    track.group = group
                    group:SetAnchorMin(0.5, 0.5)
                    group:SetAnchorMax(0.5, 0.5)
                    group:SetPivot(0.5, 0.5)
                    group:SetSizeDelta(MOUNT.width, MOUNT.height)
                    group:SetAnchoredPosition(0, 0)
                    group:SetVisible(true)
                    group:SetActive(true)
                end
            end
            local parent = track and track.group or script.object
            if layer.tiles then
                hasText = true
                for _, row in ipairs(layer.tiles) do
                    local label = game.InstantiateClientUIControl(MOUNT.textbox_template_index, parent)
                    assert(label and label.alive, "无法创建文本框，请核对文本模板索引和剩余控件数。")
                    tiles[#tiles + 1] = label
                    local width, height = layer.w * sx, layer.h * sy
                    local px, py = layoutTextRow(label, row, width / layer.grid_width, height / layer.grid_height, width, height)
                    if track and not track.group then
                        track.parts[#track.parts + 1] = {tile = label, x = px, y = py}
                    end
                    label:SetActive(true)
                    textCount = textCount + 1
                end
            end
            local colors = {}
            for i, rgba in ipairs(layer.palette or {}) do
                colors[i] = Color.FromRGBA(table.unpack(rgba))
            end
            for _, primitive in ipairs(layer.shapes or layer.rects or {}) do
                -- A pixel rectangle counts from its corner, a shape from its middle.
                local x, y, w, h, index, image, rotation
                if layer.shapes then
                    image, x, y, w, h, rotation, index = table.unpack(primitive)
                else
                    x, y, w, h, index = table.unpack(primitive)
                    x, y = x + w / 2, y + h / 2
                end
                local tile = game.InstantiateClientUIControl(MOUNT.template_index, parent)
                assert(tile and tile.alive, "无法创建图片图元。请核对图片模板索引和关卡控件预算。")
                tiles[#tiles + 1] = tile
                tile:SetVisible(false)
                tile:SetAnchorMin(0.5, 0.5)
                tile:SetAnchorMax(0.5, 0.5)
                tile:SetPivot(0.5, 0.5)
                tile:SetSizeDelta(w * sx, h * sy)
                if image then
                    tile:SetImage(Enum.ImageSource.StaticReference, image)
                    tile:SetLocalRotation(0, 0, rotation)
                end
                local px = (x - layer.w / 2) * sx
                local py = (layer.h / 2 - y) * sy
                tile:SetAnchoredPosition(px, py)
                if track and not track.group then
                    track.parts[#track.parts + 1] = {tile = tile, x = px, y = py}
                end
                tile.imageColor = colors[index]
                tile:SetActive(true)
            end
        end
    end)
    if not ok then
        OnDestroy()
        error(detail, 0)
    end
    show(true)
    if MOUNT.motion then script:EnableUpdate(true) end
    if hasText then
        print("已创建 " .. textCount .. " 个图元文本框、" .. (#tiles - textCount) .. " 个图片控件。")
    else
        print("已创建 " .. #tiles .. " 个图片控件。")
    end
end

function OnUpdate(dt)
    local motion = MOUNT.motion
    if not motion then return end
    elapsed = elapsed + dt
    if motion.loop then
        elapsed = elapsed % motion.duration
    else
        elapsed = math.min(elapsed, motion.duration)
    end
    for _, track in ipairs(tracks) do
        local keys = track.keys
        local i = track.index
        if elapsed < keys[i][1] then i = 1 end
        while i < #keys and elapsed >= keys[i + 1][1] do i = i + 1 end
        track.index = i
        local dx, dy = keys[i][2], keys[i][3]
        if i < #keys then
            local nextKey = keys[i + 1]
            local t = (elapsed - keys[i][1]) / (nextKey[1] - keys[i][1])
            dx = dx + (nextKey[2] - dx) * t
            dy = dy + (nextKey[3] - dy) * t
        end
        if dx ~= track.dx or dy ~= track.dy then
            if track.group then
                track.group:SetAnchoredPosition(dx * track.sx, -dy * track.sy)
            else
                for _, part in ipairs(track.parts) do
                    if part.tile.alive then
                        part.tile:SetAnchoredPosition(part.x + dx * track.sx, part.y - dy * track.sy)
                    end
                end
            end
            track.dx, track.dy = dx, dy
        end
    end
    if not motion.loop and elapsed == motion.duration then script:EnableUpdate(false) end
end

function OnEnable()
    show(true)
    if started and MOUNT.motion and (MOUNT.motion.loop or elapsed < MOUNT.motion.duration) then
        script:EnableUpdate(true)
    end
end

function OnDisable()
    show(false)
    if MOUNT.motion then script:EnableUpdate(false) end
end
