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

-- 界面按 1600×900 设计，按屏幕大小等比缩放；夜空铺满整块屏幕。
local DESIGN_W, DESIGN_H = 1600, 900
local BX, BY = -250, 10   -- 棋盘中心
local STEP = 150          -- 相邻两格的间距
local PX = 330            -- 右侧信息卡的中心

local C = {}
local cells, order, turn, moves, finished, round, thinking
local score = {0, 0, 0}
local ui = {tiles = {}, spots = {}, moons = {}, glows = {}, shades = {}, ghosts = {}, notes = {}, slots = {}, twinkles = {}}
local fades = {}
local unit = 1
local clock = 0
local resultDelay = false

local function rgba(r, g, b, a) return Color(r, g, b, a or 255) end
local function mix(a, b, t)
    return {a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t}
end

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

local function create(template, name, parent)
    local control = assert(game.InstantiateClientUIControl(template, parent or script.object))
    control.name = name
    control:SetActive(true)
    control:SetVisible(true)
    return control
end

-- 按设计坐标摆放：以父控件中心为原点，长度乘以缩放比例
local function place(control, x, y, width, height)
    control:SetAnchorMin(0.5, 0.5)
    control:SetAnchorMax(0.5, 0.5)
    control:SetPivot(0.5, 0.5)
    control:SetSizeDelta(width * unit, height * unit)
    control:SetAnchoredPosition(x * unit, y * unit)
    return control
end

-- 按屏幕比例摆放：left/bottom/right/top 是 0～1 的比例，用于铺满屏幕的夜空
local function stretch(control, left, bottom, right, top)
    control:SetAnchorMin(left, bottom)
    control:SetAnchorMax(right, top)
    control:SetPivot(0.5, 0.5)
    control:SetSizeDelta(0, 0)
    control:SetAnchoredPosition(0, 0)
    return control
end

local function label(name, x, y, width, height, content, size, foreground, align, parent)
    local control = place(create(MOON_TEMPLATES.MoonLabel, name, parent), x, y, width, height)
    control.horizontalAlignment = align or Enum.TextHorizontalAlignment.Middle
    control.verticalAlignment = Enum.TextVerticalAlignment.Middle
    control.adaptiveFontSize = false
    control.enableOutline = false
    control.fontSize = math.max(1, math.floor(size * unit + 0.5))
    control.text = content
    control.fontColor = foreground
    control.bgColor = C.clear
    return control
end

-- 方块和圆片：官方图片素材里的方块和圆形，颜色按需染
local function rect(name, x, y, width, height, color, parent)
    local control = place(create(MOON_TEMPLATES.MoonRect, name, parent), x, y, width, height)
    control.imageColor = color
    return control
end

local function dot(name, x, y, size, color, parent)
    local control = place(create(MOON_TEMPLATES.MoonDot, name, parent), x, y, size, size)
    control.imageColor = color
    return control
end

-- 圆角块：中间两块方块，四角四个圆片拼成；颜色一律不透明，免得重叠处发深
local function box(name, x, y, width, height, radius, color, parent)
    local parts = {
        rect(name .. "H", x, y, width - radius * 2, height, color, parent),
        rect(name .. "V", x, y, width, height - radius * 2, color, parent),
    }
    for _, corner in ipairs({{-1, 1}, {1, 1}, {-1, -1}, {1, -1}}) do
        parts[#parts + 1] = dot(name .. "C" .. #parts, x + corner[1] * (width / 2 - radius),
            y + corner[2] * (height / 2 - radius), radius * 2, color, parent)
    end
    return parts
end

local function paintBox(parts, color)
    for _, part in ipairs(parts) do part.imageColor = color end
end

local function showBox(parts, visible)
    for _, part in ipairs(parts) do part:SetVisible(visible) end
end

-- 带描边的圆角块：先铺一层描边色，再铺内层
local function framed(name, x, y, width, height, radius, edge, fill, thickness, parent)
    local t = thickness or 3
    return {edge = box(name .. "Edge", x, y, width + t * 2, height + t * 2, radius + t, edge, parent),
            fill = box(name, x, y, width, height, radius, fill, parent)}
end

-- 光晕：一圈圈半透明圆片叠出由内向外变淡的柔光
local function halo(name, x, y, size, color, layers, strength, parent)
    local list = {}
    for k = 1, layers do
        local d = size * (1 - (k - 1) / (layers + 1))
        list[k] = dot(name .. k, x, y, d, rgba(color[1], color[2], color[3], strength), parent)
    end
    return list
end

local function button(name, x, y, width, height, action)
    local area = place(create(MOON_TEMPLATES.MoonHit, name), x, y, width, height)
    area.raycastTarget = true
    area:AddCursorEventListener(Enum.CursorEventType.CursorClick, action)
    return area
end

-- 夜空的颜色：t 是从屏幕顶端往下的比例，由深蓝到靠近地平线的蓝紫
local SKY = {{5, 8, 24}, {14, 20, 50}, {38, 40, 86}}
local viewH = DESIGN_H
local function skyFrac(t)
    t = math.max(0, math.min(1, t))
    if t < 0.6 then return mix(SKY[1], SKY[2], t / 0.6) end
    return mix(SKY[2], SKY[3], (t - 0.6) / 0.4)
end
local function skyAt(y) return skyFrac((viewH / 2 - y) / viewH) end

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

-- 默认是亮着的月亮；dim：将要落下的；数字：正在落下的那轮的透明度
local function moonColor(side, tone)
    local c = side == GOLD and {246, 212, 120} or {206, 218, 246}
    if type(tone) == "number" then return rgba(c[1], c[2], c[3], tone) end
    if tone == "dim" then return side == GOLD and rgba(124, 106, 70) or rgba(98, 108, 140) end
    if tone == "glow" then return rgba(c[1], c[2], c[3], 10) end
    return rgba(c[1], c[2], c[3])
end

local function showGlow(index, side)
    for _, layer in ipairs(ui.glows[index]) do
        layer:SetVisible(side ~= nil)
        if side then layer.imageColor = moonColor(side, "glow") end
    end
end

local function paintCell(index, tile)
    local side = cells[index]
    paintBox(ui.tiles[index], tile)
    ui.shades[index].imageColor = tile
    ui.moons[index]:SetVisible(side ~= nil)
    ui.shades[index]:SetVisible(side == SILVER)
    ui.notes[index].text = ""
    showGlow(index, side)
    if side then ui.moons[index].imageColor = moonColor(side) end
end

-- 下一手会落下的那轮月亮调暗，并写上「将落」
local function markSetting()
    for index = 1, 9 do
        if cells[index] then
            ui.moons[index].imageColor = moonColor(cells[index])
            showGlow(index, cells[index])
            ui.notes[index].text = ""
        end
    end
    if finished or #order[turn] < MAX_MOONS then return end
    local oldest = order[turn][1]
    ui.moons[oldest].imageColor = moonColor(turn, "dim")
    showGlow(oldest, nil)
    ui.notes[oldest].text = "将落"
end

local function paintPanel()
    for side = 1, 2 do
        local row = ui.slots[side]
        local active = not finished and turn == side
        paintBox(row.box.edge, active and moonColor(side) or C.rowEdge)
        paintBox(row.box.fill, active and C.rowActive or C.row)
        row.state.text = active and (thinking and "思考中…" or (side == GOLD and "该你了" or "落子中")) or ""
        for k = 1, MAX_MOONS do
            local lit = k <= #order[side]
            local setting = lit and k == 1 and #order[side] == MAX_MOONS and active
            row.moons[k].imageColor = lit and moonColor(side, setting and "dim" or nil) or C.slot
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

local function showCard(visible)
    for _, part in ipairs(ui.card) do part:SetVisible(visible) end
    showBox(ui.cardBox.edge, visible)
    showBox(ui.cardBox.fill, visible)
    showBox(ui.againBox.edge, visible)
    showBox(ui.againBox.fill, visible)
    ui.again.raycastTarget = visible
end

-- 结算：先让连线的三轮月亮亮一会儿，再盖上结算卡片
local function showResult(winner, line)
    ui.status.text = ""
    if winner then
        for index = 1, 9 do
            if cells[index] then
                ui.moons[index].imageColor = moonColor(cells[index], "dim")
                showGlow(index, nil)
                ui.shades[index].imageColor = C.tile
            end
        end
        for _, cell in ipairs(line) do paintCell(cell, C.tileWin) end
        ui.resultTitle.text = winner == GOLD and "你赢了" or "少女赢了"
        ui.resultTitle.fontColor = moonColor(winner)
        ui.result.text = winner == GOLD and "你的三轮金月连成一线" or "少女的三轮银月连成一线"
        paintBox(ui.cardBox.edge, moonColor(winner))
    else
        ui.resultTitle.text = "平局"
        ui.resultTitle.fontColor = C.ink
        ui.result.text = "月亮谁都不让谁"
        paintBox(ui.cardBox.edge, C.muted)
    end
    ui.resultNote.text = string.format("第 %d 局 · 共 %d 手　比分 %d : %d", round, moves, score[GOLD], score[SILVER])
    resultDelay = 0.8
end

local function fade(index, side)
    local ghost = ui.ghosts[index]
    ghost:SetVisible(true)
    ghost.imageColor = moonColor(side, 150)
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
    ui.ghosts[index]:SetVisible(false)
    paintCell(index, C.tile)
    ui.spots[index]:SetLocalScale(0.6, 0.6, 1)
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
    resultDelay = false
    for index = 1, 9 do
        paintCell(index, C.tile)
        ui.ghosts[index]:SetVisible(false)
        ui.spots[index]:SetLocalScale(1, 1, 1)
    end
    showCard(false)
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
    clock = clock + dt
    for key, item in pairs(fades) do
        item.left = item.left - dt
        if key > 0 then
            local ghost = ui.ghosts[key]
            if item.left <= 0 then
                ghost:SetVisible(false)
                fades[key] = nil
            else
                ghost.imageColor = moonColor(item.side, math.floor(150 * item.left / 0.4))
            end
        else
            local grown = item.left <= 0 and 1 or 1 - 0.4 * item.left / 0.25
            ui.spots[-key]:SetLocalScale(grown, grown, 1)
            if item.left <= 0 then fades[key] = nil end
        end
    end
    if resultDelay then
        resultDelay = resultDelay - dt
        if resultDelay <= 0 then
            resultDelay = false
            showCard(true)
        end
    end
    -- 几颗星星慢慢闪
    for _, star in ipairs(ui.twinkles) do
        local a = star.alpha * (0.55 + 0.45 * math.sin(clock * star.speed + star.phase))
        star.control.imageColor = rgba(225, 232, 255, math.floor(a))
    end
    if thinking and not finished then
        thinking = thinking - dt
        if thinking <= 0 then
            thinking = false
            putMoon(girlChoice())
        end
    end
end

-- 夜空：细色带拼出的渐变、星星和右上角的一弯新月
local AVOID = {
    {BX - 230, BX + 230, 270, 425},     -- 标题
    {BX - 270, BX + 270, -270, 280},    -- 棋盘
    {PX - 240, PX + 240, -270, 280},    -- 右侧信息卡
    {BX - 340, BX + 340, -335, -250},   -- 提示
    {-700, 700, -440, -345},            -- 规则
    {500, 740, 260, 460},               -- 新月
}

local function clear(x, y)
    for _, a in ipairs(AVOID) do
        if x > a[1] and x < a[2] and y > a[3] and y < a[4] then return false end
    end
    return true
end

local function buildSky()
    local strips = 90
    for k = 1, strips do
        local c = skyFrac((k - 0.5) / strips)
        local top = 1 - (k - 1) / strips
        stretch(create(MOON_TEMPLATES.MoonRect, "Sky" .. k), 0, top - 1 / strips - 0.002, 1, top).imageColor =
            rgba(math.floor(c[1] + 0.5), math.floor(c[2] + 0.5), math.floor(c[3] + 0.5))
    end
    local seed, count = 7, 0
    local function random()
        seed = (seed * 1103515245 + 12345) % 2147483648
        return seed / 2147483648
    end
    for _ = 1, 400 do
        if count >= 64 then break end
        local x, y = -1150 + random() * 2300, -620 + random() * 1240
        local size, alpha = 3 + random() * 4, 90 + random() * 130
        if clear(x, y) then
            count = count + 1
            if size > 5.5 then dot("StarGlow" .. count, x, y, size * 2.6, rgba(200, 214, 255, 22)) end
            local star = dot("Star" .. count, x, y, size, rgba(225, 232, 255, math.floor(alpha)))
            if count % 4 == 0 then
                ui.twinkles[#ui.twinkles + 1] = {control = star, alpha = alpha, speed = 1 + random() * 1.5, phase = random() * 6.28}
            end
        end
    end
    -- 新月：一片亮圆，再用同一高度的夜空颜色遮掉一边
    local mx, my = 620, 362
    dot("SkyMoon", mx, my, 96, rgba(248, 238, 204))
    local sky = skyAt(my + 14)
    dot("SkyMoonShade", mx - 28, my + 14, 88, rgba(math.floor(sky[1] + 0.5), math.floor(sky[2] + 0.5), math.floor(sky[3] + 0.5)))
    halo("MoonLight", mx, my, 320, {214, 220, 250}, 14, 5)
end

function OnStart()
    local host = script.object
    fillScreen(host)
    local width, height = game.GetUICanvasSize()
    if width and height and width > 0 and height > 0 then
        unit = math.min(width / DESIGN_W, height / DESIGN_H)
        viewH = height / unit
    end

    C.clear = rgba(0, 0, 0, 0)
    C.ink = rgba(240, 234, 216)
    C.muted = rgba(150, 163, 206)
    C.gold = rgba(246, 212, 120)
    C.dark = rgba(30, 30, 52)
    C.plate = rgba(19, 26, 60)
    C.plateEdge = rgba(72, 88, 156)
    C.tile = rgba(31, 42, 88)
    C.tileWin = rgba(70, 88, 156)
    C.card = rgba(17, 24, 56)
    C.cardEdge = rgba(60, 74, 136)
    C.row = rgba(25, 34, 72)
    C.rowActive = rgba(38, 50, 102)
    C.rowEdge = rgba(36, 46, 92)
    C.slot = rgba(44, 56, 102)

    buildSky()

    -- 上方：标题
    label("Title", BX, 364, 420, 100, "月亮棋", 62, C.gold)
    label("Subtitle", BX, 306, 420, 38, "夜空中的月亮", 22, C.muted)

    -- 中间：棋盘，背后一圈月光
    halo("BoardLight", BX, BY, 840, {120, 140, 230}, 16, 4)
    framed("Board", BX, BY, 472, 472, 30, C.plateEdge, C.plate, 3)
    for index = 1, 9 do
        local x = BX + ((index - 1) % 3 - 1) * STEP
        local y = BY + (1 - math.floor((index - 1) / 3)) * STEP
        ui.tiles[index] = box("Tile" .. index, x, y, 136, 136, 20, C.tile)
        local spot = place(create(MOON_TEMPLATES.MoonGroup, "MoonSpot" .. index), x, y, 136, 136)
        ui.spots[index] = spot
        -- 月亮：亮圆一片；银月再用格子的颜色遮掉一边成弯月；柔光盖在最上面，遮掉的一边也一样泛光
        ui.moons[index] = dot("Moon" .. index, 0, 0, 88, C.gold, spot)
        ui.shades[index] = dot("Shade" .. index, 24, 14, 80, C.tile, spot)
        ui.glows[index] = halo("Glow" .. index .. "_", 0, 0, 132, {246, 212, 120}, 9, 10, spot)
        ui.ghosts[index] = dot("Ghost" .. index, x, y, 88, C.clear)
        ui.notes[index] = label("Note" .. index, x, y, 120, 40, "", 22, C.ink)
        button("Cell" .. index, x, y, 140, 140, function() humanPlace(index) end)
    end
    ui.status = label("Status", BX, -284, 640, 50, "", 28, C.ink)

    -- 右边：比分、双方、再来一局
    framed("Panel", PX, BY, 420, 472, 28, C.cardEdge, C.card, 3)
    ui.score = label("Score", PX, 204, 380, 56, "", 32, C.ink)
    ui.round = label("Round", PX, 162, 380, 36, "", 20, C.muted)
    rect("Divider", PX, 136, 340, 2, C.rowEdge)
    for side = 1, 2 do
        local y = side == GOLD and 62 or -64
        local row = {moons = {}}
        row.box = framed("Side" .. side, PX, y, 368, 104, 18, C.rowEdge, C.row, 3)
        row.name = label("SideName" .. side, PX - 60, y + 22, 200, 44, side == GOLD and "你 · 金月" or "少女 · 银月",
            26, moonColor(side), Enum.TextHorizontalAlignment.Left)
        row.state = label("SideState" .. side, PX + 100, y + 22, 120, 40, "", 19, C.muted, Enum.TextHorizontalAlignment.Right)
        for k = 1, MAX_MOONS do
            row.moons[k] = dot("SideMoon" .. side .. "_" .. k, PX - 144 + (k - 1) * 46, y - 24, 32, C.slot)
        end
        ui.slots[side] = row
    end
    framed("RestartPill", PX, -171, 300, 66, 33, rgba(255, 236, 178), C.gold, 3)
    label("RestartLabel", PX, -171, 280, 60, "再来一局", 28, C.dark)
    button("Restart", PX, -171, 300, 66, restart)

    -- 下方：规则
    label("Rules", 0, -390, 1400, 84,
        "你执金月，少女执银月，轮流放月亮，自己的三轮先连成一线获胜。\n每方最多三轮月亮，升起第四轮时最早的那轮落下；" ..
        MAX_MOVES .. " 手内无人连线算平局。", 24, rgba(180, 192, 230))

    -- 结算卡片：盖在棋盘上
    ui.card = {rect("ResultShade", BX, BY, 452, 452, rgba(8, 12, 32, 175))}
    ui.cardBox = framed("ResultCard", BX, BY - 2, 520, 280, 28, C.gold, C.card, 4)
    ui.resultTitle = label("ResultTitle", BX, BY + 80, 480, 90, "", 56, C.gold)
    ui.result = label("Result", BX, BY + 18, 480, 44, "", 26, C.ink)
    ui.resultNote = label("ResultNote", BX, BY - 26, 480, 34, "", 19, C.muted)
    ui.againBox = framed("AgainPill", BX, BY - 84, 220, 56, 28, rgba(255, 236, 178), C.gold, 3)
    local againLabel = label("AgainLabel", BX, BY - 84, 200, 50, "再来一局", 24, C.dark)
    ui.again = button("Again", BX, BY - 84, 220, 56, restart)
    for _, part in ipairs({ui.resultTitle, ui.result, ui.resultNote, againLabel, ui.again}) do
        ui.card[#ui.card + 1] = part
    end

    round = 1
    startRound()
    script:EnableUpdate(true)
end
