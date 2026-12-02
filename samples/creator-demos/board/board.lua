local FIRST_PLAYER = "X"

local lines = {
    {1, 2, 3}, {4, 5, 6}, {7, 8, 9},
    {1, 4, 7}, {2, 5, 8}, {3, 6, 9},
    {1, 5, 9}, {3, 5, 7},
}
local paper, ink, tile, winningTile, cross, circle
local marks, status = {}, nil
local cells, player, moves, finished

local function create(template, name, x, y, width, height)
    local control = assert(game.InstantiateClientUIControl(template, script.object))
    control.name = name
    control:SetAnchorMin(0.5, 0.5)
    control:SetAnchorMax(0.5, 0.5)
    control:SetPivot(0.5, 0.5)
    control:SetSizeDelta(width, height)
    control:SetAnchoredPosition(x, y)
    control:SetActive(true)
    control:SetVisible(true)
    return control
end

local function label(name, x, y, width, height, content, size, foreground, background)
    local control = create(BOARD_TEMPLATES.BoardLabel, name, x, y, width, height)
    control.horizontalAlignment = Enum.TextHorizontalAlignment.Middle
    control.verticalAlignment = Enum.TextVerticalAlignment.Middle
    control.adaptiveFontSize = false
    control.enableOutline = false
    control.fontSize = size
    control.text = content
    control.fontColor = foreground
    control.bgColor = background
    return control
end

local function button(name, x, y, width, height, action)
    local area = create(BOARD_TEMPLATES.BoardHit, name, x, y, width, height)
    area.raycastTarget = true
    area:AddCursorEventListener(Enum.CursorEventType.CursorClick, action)
end

local function restart()
    cells, player, moves, finished = {}, FIRST_PLAYER, 0, false
    for _, mark in ipairs(marks) do
        mark.text = ""
        mark.bgColor = tile
    end
    status.text = "轮到 " .. player
end

local function place(index)
    if finished or cells[index] then return end
    moves = moves + 1
    cells[index] = player
    marks[index].text = player
    marks[index].fontColor = player == "X" and cross or circle
    for _, line in ipairs(lines) do
        if cells[line[1]] == player and cells[line[2]] == player and cells[line[3]] == player then
            finished = true
            for _, cell in ipairs(line) do marks[cell].bgColor = winningTile end
            status.text = player .. " 获胜"
            print("三子连线：" .. player)
            return
        end
    end
    if moves == 9 then
        finished = true
        status.text = "平局"
    else
        player = player == "X" and "O" or "X"
        status.text = "轮到 " .. player
    end
end

function OnStart()
    assert(FIRST_PLAYER == "X" or FIRST_PLAYER == "O", "先手应为 X 或 O")
    script.object.showCursor = true
    paper = Color.FromRGBA(244, 240, 228, 255)
    ink = Color.FromRGBA(34, 56, 52, 255)
    tile = Color.FromRGBA(225, 222, 208, 255)
    winningTile = Color.FromRGBA(196, 222, 202, 255)
    cross = Color.FromRGBA(21, 92, 82, 255)
    circle = Color.FromRGBA(163, 65, 41, 255)

    label("Board", 0, 0, 620, 740, "", 32, ink, paper)
    label("Title", 0, 304, 460, 84, "井字棋", 48, ink, paper)
    status = label("Status", 0, 235, 460, 60, "", 30, ink, paper)
    for i = 1, 9 do
        local x = ((i - 1) % 3 - 1) * 150
        local y = (1 - math.floor((i - 1) / 3)) * 150 - 12
        marks[i] = label("Mark" .. i, x, y, 142, 142, "", 92, ink, tile)
        button("Cell" .. i, x, y, 142, 142, function() place(i) end)
    end
    label("RestartLabel", 0, -302, 240, 64, "再来一局", 28, paper, ink)
    button("Restart", 0, -302, 240, 64, restart)
    restart()
end
