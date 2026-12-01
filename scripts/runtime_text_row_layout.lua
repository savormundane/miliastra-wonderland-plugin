-- Calibrated with the Windows Beyond block glyph at font size 32.
local function layoutTextRow(control, row, cellX, cellY, width, height)
    local singlePixel = cellY == 1
    local advance, inkHeight = 22.67, singlePixel and 32 or 34
    local sx, sy = cellX / advance, cellY / inkHeight
    local px = row.x * cellX - width / 2 - 2 * sx
    local py = height / 2 - row.y * cellY + (singlePixel and 4 or 2.5) * sy
    control:SetAnchorMin(0.5, 0.5)
    control:SetAnchorMax(0.5, 0.5)
    control:SetPivot(0, 1)
    control:SetSizeDelta(row.width * advance + 6, 54)
    control:SetLocalScale(sx, sy, 1)
    control:SetAnchoredPosition(px, py)
    control.horizontalAlignment = Enum.TextHorizontalAlignment.Left
    control.verticalAlignment = Enum.TextVerticalAlignment.Top
    control.fontSize = row.fontSize
    control.adaptiveFontSize = false
    control.enableOutline = false
    control.fontColor = Color.FromRGBA(255, 255, 255, 255)
    control.bgColor = Color.FromRGBA(0, 0, 0, 0)
    control.text = row.text
    return px, py
end
