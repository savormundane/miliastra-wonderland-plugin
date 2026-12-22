-- 月亮棋：你和「少女」轮流把月亮放上夜空，自己的三轮月亮先连成一线就赢。
-- 每方夜空里最多三轮月亮；升起第四轮时，自己最早升起的那轮先落下，再判定连线。
-- 一局下满 MAX_MOVES 手仍无人连线，算平局。

local MAX_MOONS = 3       -- 每方同时在夜空中的月亮上限
local MAX_MOVES = 30      -- 一局最多的手数，到了还没人连线就平局
local THINK_SECONDS = 0.7 -- 少女落子前停顿的秒数

local GOLD, SILVER = 1, 2 -- 你执金月，少女执银月
local LINES = {
    {1, 2, 3}, {4, 5, 6}, {7, 8, 9},
    {1, 4, 7}, {2, 5, 8}, {3, 6, 9},
    {1, 5, 9}, {3, 5, 7},
}
local WEIGHT = {2, 1, 2, 1, 3, 1, 2, 1, 2}

-- 界面按 1600×900 设计，按屏幕大小等比缩放；背景铺满整块屏幕。
local DESIGN_W, DESIGN_H = 1600, 900

local C = {}
local cells, order, turn, moves, finished, round, thinking
local score = {0, 0, 0}
local ui = {tiles = {}, halos = {}, moons = {}, shades = {}, ghosts = {}, notes = {}, slots = {}}
local fades = {}
local unit = 1

local function rgba(r, g, b, a) return Color(r, g, b, a or 255) end

-- 宿主容器铺满屏幕，并挡住键盘和鼠标，免得操作穿透到后面的角色
local function fillScreen(host)
    host:SetAnchorMin(0, 0)
    host:SetAnchorMax(1, 1)
    host:SetPivot(0.5, 0.5)
    host:SetSizeDelta(0, 0)
    host:SetAnchoredPosition(0, 0)
    host:SetLocalScale(1, 1, 1)
    host:SetLocalRotation(0, 0, 0)
    host:SetVisible(true)
    host.showCursor = true
    host.disableKeyEventPassthrough = true
    host.disableCursorEventPassthrough = true
end

local function create(template, name)
    local control = assert(game.InstantiateClientUIControl(template, script.object))
    control.name = name
    control:SetActive(true)
    control:SetVisible(true)
    return control
end

-- 按设计坐标摆放：以屏幕中心为原点，长度乘以缩放比例
local function place(control, x, y, width, height)
    control:SetAnchorMin(0.5, 0.5)
    control:SetAnchorMax(0.5, 0.5)
    control:SetPivot(0.5, 0.5)
    control:SetSizeDelta(width * unit, height * unit)
    control:SetAnchoredPosition(x * unit, y * unit)
    return control
end

-- 按屏幕比例摆放：left/bottom/right/top 是 0～1 的比例，用于铺满屏幕的背景
local function stretch(control, left, bottom, right, top)
    control:SetAnchorMin(left, bottom)
    control:SetAnchorMax(right, top)
    control:SetPivot(0.5, 0.5)
    control:SetSizeDelta(0, 0)
    control:SetAnchoredPosition(0, 0)
    return control
end

local function paint(control, content, size, foreground, background, align)
    control.horizontalAlignment = align or Enum.TextHorizontalAlignment.Middle
    control.verticalAlignment = Enum.TextVerticalAlignment.Middle
    control.adaptiveFontSize = false
    control.enableOutline = false
    control.fontSize = math.max(1, math.floor(size * unit + 0.5))
    control.text = content
    control.fontColor = foreground
    control.bgColor = background or C.clear
    return control
end

local function label(name, x, y, width, height, content, size, foreground, background, align)
    return paint(place(create(MOON_TEMPLATES.MoonLabel, name), x, y, width, height), content, size, foreground, background, align)
end

local function fill(name, left, bottom, right, top, color)
    return paint(stretch(create(MOON_TEMPLATES.MoonLabel, name), left, bottom, right, top), "", 10, C.clear, color)
end

local function button(name, x, y, width, height, action)
    local area = place(create(MOON_TEMPLATES.MoonHit, name), x, y, width, height)
    area.raycastTarget = true
    area:AddCursorEventListener(Enum.CursorEventType.CursorClick, action)
    return area
end

local function sideName(side) return side == GOLD and "你" or "少女" end

-- 规则本身，界面和少女的推演共用

local function other(side) return side == GOLD and SILVER or GOLD end

local function lineOf(board, side)
    for _, line in ipairs(LINES) do
        if board[line[1]] == side and board[line[2]] == side and board[line[3]] == side then return line end
    end
end

-- 放一轮月亮：满了先落下最早的一轮。返回落下的格子（没有则为 nil）。
local function put(board, queues, side, index)
    local fallen
    if #queues[side] >= MAX_MOONS then
        fallen = table.remove(queues[side], 1)
        board[fallen] = nil
    end
    board[index] = side
    table.insert(queues[side], index)
    return fallen
end

local function take(board, queues, side, index, fallen)
    table.remove(queues[side])
    board[index] = nil
    if fallen then
        board[fallen] = side
        table.insert(queues[side], 1, fallen)
    end
end

-- 少女：往后看三手（她、你、她），再按位置取舍；同分取编号小的格子，每次都一样。
local function value(board, queues, side, depth)
    local best = -1000
    for index = 1, 9 do
        if not board[index] then
            local fallen = put(board, queues, side, index)
            local result
            if lineOf(board, side) then
                result = 100 + depth
            elseif depth == 1 then
                result = 0
                for _, cell in ipairs(queues[side]) do result = result + WEIGHT[cell] end
                for _, cell in ipairs(queues[other(side)]) do result = result - WEIGHT[cell] end
            else
                result = -value(board, queues, other(side), depth - 1)
            end
            take(board, queues, side, index, fallen)
            if result > best then best = result end
        end
    end
    return best
end

local function girlChoice()
    local board, queues = {}, {{}, {}}
    for i = 1, 9 do board[i] = cells[i] end
    for side = 1, 2 do for k, cell in ipairs(order[side]) do queues[side][k] = cell end end
    local choice, best = nil, -10000
    for index = 1, 9 do
        if not board[index] then
            local fallen = put(board, queues, SILVER, index)
            local result = lineOf(board, SILVER) and 1000 or -value(board, queues, GOLD, 2)
            result = result * 10 + WEIGHT[index]
            take(board, queues, SILVER, index, fallen)
            if result > best then choice, best = index, result end
        end
    end
    return choice
end

-- 画面

-- 默认是亮着的月亮；dim：将要落下或不在连线上的；halo：月晕；数字：正在落下的那轮的透明度
local function moonColor(side, tone)
    if type(tone) == "number" then
        return side == GOLD and rgba(243, 210, 122, tone) or rgba(201, 214, 242, tone)
    end
    if tone == "dim" then return side == GOLD and rgba(128, 110, 72) or rgba(100, 110, 140) end
    if tone == "halo" then return side == GOLD and rgba(243, 210, 122, 46) or rgba(201, 214, 242, 46) end
    return side == GOLD and rgba(243, 210, 122) or rgba(201, 214, 242)
end

local function paintCell(index, tile)
    local side = cells[index]
    ui.tiles[index].bgColor = tile
    ui.shades[index].fontColor = tile
    ui.moons[index].text = side and "●" or ""
    ui.halos[index].text = side and "●" or ""
    ui.shades[index].text = side == SILVER and "●" or ""
    ui.notes[index].text = ""
    if side then
        ui.moons[index].fontColor = moonColor(side)
        ui.halos[index].fontColor = moonColor(side, "halo")
    end
end

-- 下一手会落下的那轮月亮调暗，并写上「将落」
local function markSetting()
    for index = 1, 9 do
        if cells[index] then
            ui.moons[index].fontColor = moonColor(cells[index])
            ui.halos[index].fontColor = moonColor(cells[index], "halo")
            ui.notes[index].text = ""
        end
    end
    if finished or #order[turn] < MAX_MOONS then return end
    local oldest = order[turn][1]
    ui.moons[oldest].fontColor = moonColor(turn, "dim")
    ui.halos[oldest].fontColor = C.clear
    ui.notes[oldest].text = "将落"
end

local function paintPanel()
    for side = 1, 2 do
        local row = ui.slots[side]
        local active = not finished and turn == side
        row.panel.bgColor = active and C.panelActive or C.panel
        row.edge.bgColor = active and moonColor(side) or C.clear
        row.state.text = active and (thinking and "思考中…" or (side == GOLD and "该你了" or "落子中")) or ""
        for k = 1, MAX_MOONS do
            local lit = k <= #order[side]
            local setting = lit and k == 1 and #order[side] == MAX_MOONS and active
            row.moons[k].fontColor = lit and moonColor(side, setting and "dim" or nil) or C.slot
        end
    end
    ui.score.text = string.format("你 %d : %d 少女　平局 %d", score[GOLD], score[SILVER], score[3])
    ui.round.text = string.format("第 %d 局 · 已下 %d 手", round, moves)
end

local function paintStatus()
    if finished then return end
    local text = turn == GOLD and "轮到你放月亮" or "少女在看夜空…"
    local left = MAX_MOVES - moves
    if left <= 8 then text = text .. "　还剩 " .. left .. " 手" end
    ui.status.text = text
end

local function showResult(winner, line)
    ui.status.text = ""
    ui.result:SetVisible(true)
    ui.resultNote:SetVisible(true)
    if winner then
        -- 连线的三轮月亮留亮，其余的调暗
        for index = 1, 9 do
            if cells[index] then
                ui.moons[index].fontColor = moonColor(cells[index], "dim")
                ui.halos[index].fontColor = C.clear
            end
        end
        for _, cell in ipairs(line) do paintCell(cell, C.tileWin) end
        ui.result.text = winner == GOLD and "你的三轮金月连成一线" or "少女的三轮银月连成一线"
        ui.result.fontColor = moonColor(winner)
    else
        ui.result.text = "月亮谁都不让谁，平局"
        ui.result.fontColor = C.ink
    end
    ui.resultNote.text = string.format("第 %d 局 · 共 %d 手　点「再来一局」继续", round, moves)
end

local function hideResult()
    ui.result:SetVisible(false)
    ui.resultNote:SetVisible(false)
end

local function fade(index, side)
    local ghost = ui.ghosts[index]
    ghost.text = "●"
    ghost.fontColor = moonColor(side, 150)
    fades[index] = {side = side, left = 0.4}
end

local function refresh()
    if not finished then markSetting() end
    paintPanel()
    paintStatus()
end

local function finish(winner, line)
    finished = true
    thinking = false
    score[winner or 3] = score[winner or 3] + 1
    showResult(winner, line)
    if winner then
        print(string.format("三轮连线：%s，第 %d 局，第 %d 手", sideName(winner), round, moves))
    else
        print(string.format("平局：第 %d 局，%d 手无人连线", round, moves))
    end
    refresh()
end

local function putMoon(index)
    if finished or cells[index] then return false end
    local side = turn
    local fallen = put(cells, order, side, index)
    moves = moves + 1
    if fallen then
        paintCell(fallen, C.tile)
        fade(fallen, side)
        print(string.format("%s最早的月亮落下：格 %d", sideName(side), fallen))
    end
    fades[index] = nil
    ui.ghosts[index].text = ""
    paintCell(index, C.tile)
    ui.moons[index]:SetLocalScale(0.6, 0.6, 1)
    fades[-index] = {left = 0.25}
    local line = lineOf(cells, side)
    if line then
        finish(side, line)
    elseif moves >= MAX_MOVES then
        finish(nil)
    else
        turn = other(side)
        thinking = turn == SILVER and THINK_SECONDS or false
        refresh()
    end
    return true
end

-- 先手每局轮换：单数局你先，双数局少女先
local function startRound()
    cells, order, moves, finished, thinking = {}, {{}, {}}, 0, false, false
    turn = round % 2 == 1 and GOLD or SILVER
    fades = {}
    for index = 1, 9 do
        paintCell(index, C.tile)
        ui.ghosts[index].text = ""
        ui.moons[index]:SetLocalScale(1, 1, 1)
    end
    hideResult()
    if turn == SILVER then thinking = THINK_SECONDS end
    refresh()
end

local function restart()
    if finished or moves > 0 then round = round + 1 end
    startRound()
end

local function humanPlace(index)
    if thinking or turn ~= GOLD then return end
    putMoon(index)
end

function OnUpdate(dt)
    for key, item in pairs(fades) do
        item.left = item.left - dt
        if key > 0 then
            local ghost = ui.ghosts[key]
            if item.left <= 0 then
                ghost.text = ""
                fades[key] = nil
            else
                ghost.fontColor = moonColor(item.side, math.floor(150 * item.left / 0.4))
            end
        else
            local grown = item.left <= 0 and 1 or 1 - 0.4 * item.left / 0.25
            ui.moons[-key]:SetLocalScale(grown, grown, 1)
            if item.left <= 0 then fades[key] = nil end
        end
    end
    if thinking and not finished then
        thinking = thinking - dt
        if thinking <= 0 then
            thinking = false
            putMoon(girlChoice())
        end
    end
end

local function buildSky()
    -- 夜空铺满整块屏幕：自上而下由深到浅的六条色带，星星按屏幕比例散开
    local bands = {{8, 12, 30}, {10, 15, 36}, {13, 19, 43}, {16, 23, 50}, {20, 28, 58}, {24, 33, 66}}
    for k, band in ipairs(bands) do
        local top = 1 - (k - 1) / #bands
        fill("Sky" .. k, 0, top - 1 / #bands - 0.002, 1, top, rgba(band[1], band[2], band[3]))
    end
    local stars = {
        {0.04, 0.70, 14}, {0.09, 0.32, 10}, {0.14, 0.88, 12}, {0.18, 0.55, 8}, {0.23, 0.13, 12}, {0.29, 0.93, 10},
        {0.36, 0.06, 8}, {0.44, 0.96, 12}, {0.52, 0.04, 10}, {0.61, 0.95, 8}, {0.67, 0.10, 12}, {0.72, 0.62, 10},
        {0.79, 0.92, 14}, {0.84, 0.28, 10}, {0.90, 0.75, 8}, {0.95, 0.45, 12}, {0.97, 0.12, 10}, {0.06, 0.08, 10},
    }
    for k, star in ipairs(stars) do
        local dot = create(MOON_TEMPLATES.MoonLabel, "Star" .. k)
        dot:SetAnchorMin(star[1], star[2])
        dot:SetAnchorMax(star[1], star[2])
        dot:SetPivot(0.5, 0.5)
        dot:SetSizeDelta(star[3] * unit / 2, star[3] * unit / 2)
        dot:SetAnchoredPosition(0, 0)
        dot:SetLocalRotation(0, 0, 45)
        paint(dot, "", 10, C.clear, rgba(220, 228, 255, 70 + (k % 4) * 35))
    end
end

function OnStart()
    local host = script.object
    fillScreen(host)
    local width, height = game.GetUICanvasSize()
    if width and height and width > 0 and height > 0 then unit = math.min(width / DESIGN_W, height / DESIGN_H) end

    C.clear = rgba(0, 0, 0, 0)
    C.ink = rgba(237, 230, 211)
    C.muted = rgba(142, 155, 196)
    C.gold = rgba(243, 210, 122)
    C.night = rgba(20, 28, 61)
    C.frame = rgba(48, 60, 112)
    C.tile = rgba(28, 38, 80)
    C.tileWin = rgba(64, 80, 140)
    C.panel = rgba(24, 33, 70)
    C.panelActive = rgba(40, 52, 100)
    C.slot = rgba(44, 54, 96)

    buildSky()

    -- 上方：标题
    label("Title", -520, 340, 260, 100, "月亮棋", 64, C.gold)
    label("Subtitle", -250, 320, 260, 44, "夜空中的月亮", 24, C.muted, nil, Enum.TextHorizontalAlignment.Left)

    -- 中间：棋盘
    local bx, by = -170, 10
    label("Frame", bx, by, 476, 476, "", 10, C.ink, C.frame)
    label("Board", bx, by, 460, 460, "", 10, C.ink, C.night)
    for index = 1, 9 do
        local x = bx + ((index - 1) % 3 - 1) * 150
        local y = by + (1 - math.floor((index - 1) / 3)) * 150
        ui.tiles[index] = label("Tile" .. index, x, y, 140, 140, "", 10, C.ink, C.tile)
        ui.halos[index] = label("Halo" .. index, x, y, 190, 190, "", 120, C.clear)
        ui.ghosts[index] = label("Ghost" .. index, x, y, 140, 140, "", 90, C.clear)
        ui.moons[index] = label("Moon" .. index, x, y, 140, 140, "", 90, C.gold)
        ui.shades[index] = label("Shade" .. index, x + 23, y + 13, 140, 140, "", 82, C.tile)
        ui.notes[index] = label("Note" .. index, x, y - 50, 140, 34, "", 17, C.muted)
        button("Cell" .. index, x, y, 140, 140, function() humanPlace(index) end)
    end
    ui.status = label("Status", bx, -270, 600, 50, "", 30, C.ink)

    -- 右边：比分、双方、再来一局
    ui.score = label("Score", 400, 240, 440, 56, "", 28, C.ink)
    ui.round = label("Round", 400, 194, 440, 36, "", 19, C.muted)
    for side = 1, 2 do
        local y = side == GOLD and 96 or -40
        local row = {moons = {}}
        row.edge = label("SideEdge" .. side, 400, y, 368, 124, "", 10, C.ink, C.clear)
        row.panel = label("Side" .. side, 400, y, 360, 116, "", 10, C.ink, C.panel)
        row.name = label("SideName" .. side, 330, y + 26, 200, 48, side == GOLD and "你 · 金月" or "少女 · 银月",
            26, moonColor(side), nil, Enum.TextHorizontalAlignment.Left)
        row.state = label("SideState" .. side, 510, y + 26, 120, 40, "", 19, C.muted)
        for k = 1, MAX_MOONS do
            row.moons[k] = label("SideMoon" .. side .. "_" .. k, 400 + (k - 2) * 60, y - 22, 64, 64, "●", 34, C.slot)
        end
        ui.slots[side] = row
    end
    label("RestartLabel", 400, -176, 280, 66, "再来一局", 28, C.night, C.gold)
    button("Restart", 400, -176, 280, 66, restart)

    -- 结算：写在棋盘下方，不挡住月亮
    ui.result = label("Result", bx, -272, 640, 54, "", 32, C.gold)
    ui.resultNote = label("ResultNote", bx, -318, 640, 36, "", 19, C.muted)

    -- 下方：规则
    label("Rules", 0, -386, 1100, 64,
        "你执金月，少女执银月，轮流放月亮，自己的三轮先连成一线获胜。\n每方最多三轮月亮，升起第四轮时最早的那轮落下；" ..
        MAX_MOVES .. " 手内无人连线算平局。", 19, C.muted)

    round = 1
    startRound()
    script:EnableUpdate(true)
end
