"""Portable content for project kits. Exported templates use the same schema as author-supplied kits."""

_GOAL = {'label': '目标值', 'type': 'integer', 'default': 4, 'min': 2, 'max': 8}
_STEP = {'label': '每次增加', 'type': 'integer', 'default': 1, 'min': 1, 'max': 8}

_TRACK = {
    'definitions': {'bounded@1': {
        'parameters': {'goal': _GOAL, 'step': _STEP},
        'lua': '''local value = 0
return {
    get = function() return value end,
    goal = function() return params.goal end,
    complete = function() return value >= params.goal end,
    trigger = function() value = math.min(value + params.step, params.goal) end,
    reset = function() value = 0 end,
}''',
    }},
    'compositions': {'track@1': {
        'parameters': {'goal': dict(_GOAL), 'amount': dict(_STEP)},
        'interface': {
            'startup': ['advance', 'count', 'status', 'progress', 'pause', 'pauseLabel'],
            'actions': {
                'advance': {'label': '推进', 'owner': 'meter', 'input': 'advance',
                            'feedback': ['count', 'status', 'progress']},
                'toggle': {'label': '暂停或继续', 'owner': 'gate', 'input': 'pause',
                           'feedback': ['pauseLabel', 'status']},
                'reset': {'label': '重开', 'owner': 'meter', 'feedback': ['count', 'pauseLabel', 'status']},
            }, 'reset': 'reset',
        },
        'members': {
            'meter': {'type': 'bounded@1', 'parameters': {'goal': 'goal', 'step': 'amount'},
                      'controls': {'input': 'advance', 'value': 'count', 'state': 'status', 'bar': 'progress'}},
            'gate': {'type': 'toggle@1', 'defaults': {'initial': True},
                     'controls': {'input': 'pause', 'label': 'pauseLabel'}},
        },
        'lua': '''return {
    advance = function()
        local before = members.meter.get()
        local reason = nil
        if not members.gate.get() then reason = "已暂停"
        elseif members.meter.complete() then reason = "已达上限"
        else members.meter.trigger() end
        observe("advance", reason == nil, reason, before, members.meter.get())
    end,
    toggle = function()
        local before = members.gate.get()
        members.gate.trigger()
        observe("toggle", true, nil, before, members.gate.get())
    end,
    reset = function()
        local before = members.meter.get()
        members.gate.reset()
        members.meter.reset()
        observe("reset", true, nil, before, members.meter.get())
    end,
}''',
    }},
}

_CONFIRMATION = {
    'compositions': {'confirmation@1': {
        'interface': {
            'startup': ['choose', 'selection', 'submit', 'result'],
            'actions': {
                'choose': {'label': '选择或取消', 'owner': 'choice', 'input': 'choose', 'feedback': ['selection']},
                'submit': {'label': '确认', 'owner': 'approval', 'input': 'submit', 'feedback': ['result']},
                'reset': {'label': '重置选择', 'owner': 'approval', 'feedback': ['selection', 'result']},
            }, 'reset': 'reset',
        },
        'members': {
            'choice': {'type': 'toggle@1', 'controls': {'input': 'choose', 'label': 'selection'}},
            'approval': {'type': 'toggle@1', 'controls': {'input': 'submit', 'label': 'result'}},
        },
        'lua': '''return {
    choose = function()
        local before = members.choice.get()
        local locked = members.approval.get()
        if not locked then members.choice.trigger() end
        observe("choose", not locked, locked and "已经确认" or nil, before, members.choice.get())
    end,
    submit = function(ready)
        local before = members.approval.get()
        local reason = nil
        if before then reason = "已经确认"
        elseif not ready then reason = "尚未达标"
        elseif not members.choice.get() then reason = "尚未选择"
        else members.approval.trigger() end
        observe("submit", reason == nil, reason, before, members.approval.get())
        return members.approval.get()
    end,
    reset = function()
        local before = members.approval.get()
        members.choice.reset()
        members.approval.reset()
        observe("reset", true, nil, before, members.approval.get())
    end,
}''',
    }},
}

# Ordinary game.lua. Only the authoring step chooses which controls to include.
_VIEW = '''local function view(template, name, x, y, w, h)
    local v = assert(game.InstantiateClientUIControl(template, script.object))
    v.name = name
    v:SetAnchorMin(0.5, 0.5)
    v:SetAnchorMax(0.5, 0.5)
    v:SetPivot(0.5, 0.5)
    v:SetSizeDelta(w, h)
    v:SetAnchoredPosition(x, y)
    v:SetVisible(true)
    v:SetActive(true)
    return v
end

local function label(name, x, y, w, h, text, size, fg, bg)
    local v = view(TEMPLATES.Label, name, x, y, w, h)
    v.horizontalAlignment = Enum.TextHorizontalAlignment.Middle
    v.verticalAlignment = Enum.TextVerticalAlignment.Middle
    v.enableOutline = false
    v.adaptiveFontSize = false
    v.fontSize = size
    v.fontColor = fg
    v.bgColor = bg
    v.text = text
    return v
end

local function button(name, x, y, w, action)
    local hit = view(TEMPLATES.Touch, name, x, y, w, 88)
    hit.raycastTarget = true
    hit:AddCursorEventListener(Enum.CursorEventType.CursorClick, action)
end

function OnStart()
    script.object.showCursor = true
    local ink = Color.FromRGBA(25, 49, 59, 255)
    local paper = Color.FromRGBA(255, 255, 252, 255)
    local canvas = Color.FromRGBA(236, 241, 237, 255)
    local muted = Color.FromRGBA(69, 94, 99, 255)
    local teal = Color.FromRGBA(12, 111, 102, 255)
    local pale = Color.FromRGBA(219, 235, 229, 255)
    local track = COMPONENTS.Track
    local meter = track.members.meter
    local c = track.controls

    label("Surface", 0, 0, 1600, 900, "", 28, ink, canvas)
    label("Heading", 0, 350, 1000, 90, "TITLE", 52, ink, canvas)
    label("Hint", 0, 265, 1320, 68, "HINT", 30, muted, canvas)
    label("Panel", 0, -26, 904, 466, "", 28, ink, paper)
    label("Stripe", 0, 204, 904, 6, "", 28, ink, teal)
    local count = label(c.count, -72, 109, 156, 168, "0", 80, ink, paper)
    label("Goal", 62, 96, 114, 88, "/ " .. tostring(meter.goal()), 46, muted, paper)
    label("Channel", 0, 16, 768, 16, "", 24, ink, pale)
    local fill = label(c.progress, -382, 16, 4, 16, "", 24, ink, teal)
    local state = label(c.status, 0, -46, 768, 68, "", 31, teal, paper)
    label("AdvanceLabel", -232, -153, 304, 88, "推进", 34, paper, teal)
    local pause = label(c.pauseLabel, 57, -153, 226, 88, "", 32, ink, pale)
    label("ResetLabel", 289, -153, 190, 88, "重开", 32, ink, canvas)

    local function refresh()
        local running = track.members.gate.get()
        count.text = tostring(meter.get())
        pause.text = running and "暂停" or "继续"
        state.text = meter.complete() and "已达标" or (running and "进行中" or "已暂停")
        local width = math.max(4, 768 * meter.get() / meter.goal())
        fill:SetSizeDelta(width, 16)
        fill:SetAnchoredPosition(-384 + width / 2, 16)
        fill.bgColor = meter.get() == 0 and pale or teal
    end
    button(c.advance, -232, -153, 304, function()
        track.advance()
        refresh()
    end)
    button(c.pause, 57, -153, 226, function()
        track.toggle()
        refresh()
    end)
'''

_CHOICE = '''    local confirm = COMPONENTS.Confirm
    local slots = confirm.controls
    local selection = label(slots.selection, -200, -342, 368, 88, "选择", 32, ink, pale)
    local result = label(slots.result, 200, -342, 368, 88, "确认", 32, paper, ink)
    button(slots.choose, -200, -342, 368, function()
        confirm.choose()
        selection.text = confirm.members.choice.get() and "已选择" or "选择"
        if not confirm.members.approval.get() then result.text = "确认" end
    end)
    button(slots.submit, 200, -342, 368, function()
        result.text = confirm.submit(meter.complete()) and "已确认" or "暂不可确认"
    end)
'''

_RESET = '''    button("Reset", 289, -153, 190, function()
        track.reset()
        refresh()
'''
_RESET_CHOICE = '''        confirm.reset()
        selection.text = "选择"
        result.text = "确认"
'''
_END = '''    end)
    refresh()
end
'''


def _click(role, t=0.1, instance='Track'):
    return {'kind': 'click', 't': t, 'binding': [instance, role]}


def _expect(role, value, at=0.1, instance='Track'):
    return {'kind': 'control', 'at': at, 'binding': [instance, role], 'field': 'text', 'equals': value}


def _count(steps, at):
    return {'kind': 'control', 'at': at, 'binding': ['Track', 'count'], 'field': 'text',
            'expected_from': {'parameter': ['Track/meter', 'step'], 'times': steps,
                              'limit': ['Track/meter', 'goal']}}


def _template(key, title, hint, *, confirm=False):
    recipes = [_TRACK]
    instances = {'Track': {'type': 'track@1', 'controls': {'advance': 'Advance', 'count': 'ProgressValue'}}}
    # The saturation check covers the full declared range, including non-divisible steps.
    finish = [_click('advance') for _ in range(_GOAL['max'])]
    steps = range(1, _GOAL['max'] + 2)
    links = [{'from': 'Track/gate', 'to': 'Track/meter', 'reason': '暂停时阻止推进'}]
    reset = {'kind': 'click', 't': 0.3, 'name': 'Reset'}
    cases = {
        'finish': {'name': '逐步推进到上限', 'events': [_click('advance', i/10) for i in steps],
                   'asserts': [_expect('status', '已达标', steps[-1]/10), *[_count(i, i/10) for i in steps]]},
        'pause': {'name': '暂停阻止推进，继续后恢复',
                  'events': [_click('pause'), _click('advance'), _click('pause', 0.2),
                             *[_click('advance', 0.3) for _ in finish]],
                  'asserts': [_expect('count', '0'), _expect('status', '已暂停'), _expect('pauseLabel', '继续'),
                              _expect('pauseLabel', '暂停', 0.2), _expect('status', '已达标', 0.3)]},
        'restart': {'name': '重开清除状态并重新推进',
                    'events': [*finish, _click('pause', 0.2), reset, _click('advance', 0.4)],
                    'asserts': [_expect('status', '已达标'), _expect('pauseLabel', '继续', 0.2),
                                _expect('count', '0', 0.3), _expect('pauseLabel', '暂停', 0.3),
                                _expect('status', '进行中', 0.3), _count(1, 0.4)]},
    }
    host = _VIEW.replace('TITLE', title).replace('HINT', hint)
    if confirm:
        recipes.append(_CONFIRMATION)
        instances['Confirm'] = {'type': 'confirmation@1', 'controls': {'submit': 'Submit'}}
        links.extend([{'from': 'Track/meter', 'to': 'Confirm/approval', 'reason': '达到目标后才能确认'},
                      {'from': 'Confirm/choice', 'to': 'Confirm/approval', 'reason': '确认前必须选中'}])
        choose = _click('choose', instance='Confirm')
        submit = _click('submit', instance='Confirm')
        cases['blocked'] = {
            'name': '未达标或取消选择后不能确认',
            'events': [choose, submit, _click('choose', 0.2, 'Confirm'),
                       *[_click('advance', 0.2) for _ in finish], _click('submit', 0.2, 'Confirm')],
            'asserts': [_expect('result', '暂不可确认', 0.1, 'Confirm'), _expect('status', '已达标', 0.2),
                        _expect('selection', '选择', 0.2, 'Confirm'), _expect('result', '暂不可确认', 0.2, 'Confirm')],
        }
        cases['confirm'] = {
            'name': '选择并确认后重开',
            'events': [*finish, choose, submit, reset],
            'asserts': [_expect('selection', '已选择', 0.1, 'Confirm'), _expect('result', '已确认', 0.1, 'Confirm'),
                        _expect('selection', '选择', 0.3, 'Confirm'), _expect('result', '确认', 0.3, 'Confirm'),
                        _expect('count', '0', 0.3)],
        }
    return {
        'schema': 1, 'type': key, 'title': title, 'description': hint, 'id': 'Confirm' if confirm else 'Progress',
        'wiring': {'required': list(instances), 'links': links, 'trace': True},
        'recipes': recipes, 'instances': instances, 'defaults': {'track@1': {'goal': 6 if confirm else 4, 'amount': 1}},
        'templates': [{'name': 'Label', 'kind': 'text', 'size': [240, 64]},
                      {'name': 'Touch', 'kind': 'area', 'size': [304, 88]}],
        'lua': host + (_CHOICE if confirm else '') + _RESET + (_RESET_CHOICE if confirm else '') + _END,
        'case': {'name': '初始画面', 'events': [], 'asserts': [
            {'at': 0.1, 'kind': 'control', 'name': 'Heading', 'field': 'text', 'equals': title}]},
        'regressions': cases, 'render_checks': [{'name': 'Heading', 'text': title}],
        'editor_checks': ['导入副本，检查客户端脚本和控件模板的挂载。', '在目标设备上核对布局、点击区域和重开后的状态。'],
    }


KITS = {
    'progress@1': _template('progress@1', '阶段目标', '点击推进积累进度，暂停后尝试再次推进。'),
    'confirm@1': _template('confirm@1', '达标确认', '推进至目标，选中后点击确认。再次点击选择可取消。', confirm=True),
}
