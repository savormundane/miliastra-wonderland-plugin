-- 一盏小灯 · 整张画面与按钮区域共用同一套坐标。
local scale, serial = 1, 0
local function place(template, name, x, y, w, h)
    serial = serial + 1
    local c = assert(game.InstantiateClientUIControl(template, script.object))
    c.name = name or ("Piece" .. serial)
    c:SetAnchorMin(.5, .5)
    c:SetAnchorMax(.5, .5)
    c:SetPivot(.5, .5)
    c:SetSizeDelta(w * scale, h * scale)
    c:SetAnchoredPosition(x * scale, y * scale)
    c:SetActive(true)
    c:SetVisible(true)
    return c
end

local function block(template, x, y, w, h, color)
    local c = place(template, nil, x, y, w, h)
    c.imageColor = color
    return c
end

local function line(name, y, content, size)
    local c = place(LIGHT.Words, name, 0, y, 760, 92)
    c.fontSize = math.floor(size * scale + .5)
    c.fontColor = Color(255, 230, 178, 255)
    c.bgColor = Color(0, 0, 0, 0)
    c.enableOutline = false
    c.adaptiveFontSize = false
    c.horizontalAlignment = Enum.TextHorizontalAlignment.Middle
    c.verticalAlignment = Enum.TextVerticalAlignment.Middle
    c.text = content
    return c
end

function OnStart()
    script.object.showCursor = true
    script.object.disableCursorEventPassthrough = true
    local w, h = game.GetUICanvasSize()
    scale = math.min(w/1600, h/900)
    local sky = Color(20, 32, 60, 255)
    local lake = Color(32, 57, 83, 255)
    local wood = Color(95, 50, 51, 255)
    local gold = Color(251, 174, 85, 255)
    block(LIGHT.Paper, 0, 0, w/scale, h/scale, sky)
    block(LIGHT.Moon, -492, 208, 144, 144, Color(252, 221, 167, 255))
    block(LIGHT.Moon, -465, 224, 144, 144, sky)
    for i = 1, 30 do
        local x = (i * 187) % 1480 - 740
        local y = (i * 83) % 514 - 115
        if math.abs(x) > 230 then
            local d = 3 + (i % 4)
            block(LIGHT.Moon, x, y, d, d, gold)
        end
    end
    -- 远山、院墙和飞檐
    for _, side in ipairs({-1, 1}) do
        block(LIGHT.Moon, side * 688, -435, 890, 810, Color(33, 53, 81, 255))
        block(LIGHT.Moon, side * 390, -456, 560, 582, Color(40, 68, 88, 255))
    end
    block(LIGHT.Paper, 0, -340, w/scale, 240, lake)
    for i = -8, 8 do
        block(LIGHT.Paper, i * 100, -268, 10, 124, sky)
    end
    block(LIGHT.Paper, 0, -200, 1600, 18, sky)
    block(LIGHT.Paper, 0, -191, 1600, 4, gold)
    block(LIGHT.Paper, 0, -325, 1600, 20, sky)
    local halo = block(LIGHT.Moon, 0, 0, 400, 400, Color(255, 172, 63, 56))
    block(LIGHT.Paper, 0, 177, 7, 110, gold)
    block(LIGHT.Paper, 0, -174, 11, 76, gold)
    local bulb = block(LIGHT.Moon, 0, 0, 250, 274, wood)
    local center = block(LIGHT.Moon, 0, 0, 166, 274, wood)
    for _, side in ipairs({-1, 1}) do
        block(LIGHT.Paper, 0, side * 123, 161, 21, wood)
        block(LIGHT.Paper, 0, side * 110, 151, 6, gold)
    end
    line("Title", 298, "一 盏 小 灯", 52)
    local state = line("State", -385, "", 34)
    local lit = false
    local function paint()
        halo:SetVisible(lit)
        bulb.imageColor = lit and Color(244, 99, 48, 255) or Color(135, 61, 67, 255)
        center.imageColor = lit and Color(255, 202, 92, 255) or Color(168, 78, 65, 255)
        state.text = lit and "灯亮了，再点一次熄灯" or "轻点灯笼，照亮小院"
    end
    paint()
    local pad = place(LIGHT.Tap, "Lantern", 0, 0, 244, 260)
    pad.raycastTarget = true
    pad:AddCursorEventListener(Enum.CursorEventType.CursorClick, function()
        lit = not lit
        paint()
    end)
end
