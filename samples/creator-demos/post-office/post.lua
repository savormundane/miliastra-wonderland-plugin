-- 花园邮局，观测输入和结果都在关卡的界面里
local GOAL, DELAY, GUIDE = 5, 0.45, true
local route = {1,2,2,3,1}
local function rgb(v)
    return Color(math.floor(v/65536),math.floor(v/256)%256,v%256,255)
end
local milk,ink,paper,grass,field,sand = 0xFFF9E8,0x243D38,0xFFF1CF,0x98C285,0x659C72,0xF3CC87
local paint = {0xD45D49,0x396E79,0xDE872C}
local soft = {0xF8BA92,0x9FC3BC,0xF8D482}
local k,serial,n,lock,done = 1,0,0,0,false
local seals,post,glows,marks,party = {},{},{},{},{}
local progress,advice,retry,again,bar
local function node(t,name,x,y,w,h)
    serial=serial+1
    local item=assert(game.InstantiateClientUIControl(t,script.object))
    item.name=name or ('Part'..serial)
    item:SetAnchorMin(.5,.5)
    item:SetAnchorMax(.5,.5)
    item:SetPivot(.5,.5)
    item:SetSizeDelta(w*k,h*k)
    item:SetAnchoredPosition(x*k,y*k)
    item:SetVisible(true)
    item:SetActive(true)
    return item
end
local function shape(t,x,y,w,h,c)
    local a=node(t,nil,x,y,w,h)
    a.imageColor=rgb(c)
    return a
end
local function rect(x,y,w,h,c) return shape(MAIL.Paper,x,y,w,h,c) end
local function dot(x,y,d,c) return shape(MAIL.Disk,x,y,d,d,c) end
local function text(name,x,y,w,h,s,size,c)
    local a=node(MAIL.Words,name,x,y,w,h)
    a.text=s
    a.fontSize=math.floor(size*k+.5)
    a.horizontalAlignment=Enum.TextHorizontalAlignment.Middle
    a.verticalAlignment=Enum.TextVerticalAlignment.Middle
    a.adaptiveFontSize=false
    a.enableOutline=false
    a.fontColor=rgb(c)
    a.bgColor=Color(0,0,0,0)
    return a
end
local function click(name,x,y,w,h,fn)
    local a=node(MAIL.Hit,name,x,y,w,h)
    a.raycastTarget=true
    a:AddCursorEventListener(Enum.CursorEventType.CursorClick,fn)
    return a
end
local function show(group,v)
    for _,a in ipairs(group) do a:SetVisible(v) end
end
local function emblem(i,x,y,s)
    local g={}
    local function add(a) g[#g+1]=a end
    local function circle(dx,dy,d,c) add(dot(x+s*dx,y+s*dy,s*d,c)) end
    circle(0,0,112,milk)
    if i==1 then
        for j=0,5 do
            local a=j*math.pi/3
            circle(math.cos(a)*25,math.sin(a)*25,34,paint[i])
        end
        circle(0,0,29,0xFFD45C)
    elseif i==2 then
        circle(-4,0,82,paint[i])
        circle(14,12,68,milk)
        circle(20,8,13,paint[i])
    else
        for j=0,7 do
            local a=j*math.pi/4
            circle(math.cos(a)*41,math.sin(a)*41,10,paint[i])
        end
        circle(0,0,58,paint[i])
    end
    return g
end
local function present(message,hint)
    progress.text='已送达  '..tostring(n)..' / '..tostring(GOAL)
    advice.text=message
    for i=1,3 do
        show(seals[i],not done and route[n+1]==i)
        glows[i]:SetVisible(hint==i)
    end
    for i=1,GOAL do marks[i].imageColor=rgb(i<=n and field or sand) end
    retry:SetActive(done)
    again:SetVisible(done)
    bar:SetVisible(done)
    show(party,done)
end
local function fresh()
    n,done,lock=0,false,0
    present('找到相同的图案，点一下邮筒')
end
local function send(i)
    if done or (lock>0 and route[n]==i) then return end
    if route[n+1]~=i then
        if GUIDE then present('试试亮起来的邮筒',route[n+1])
        else present('再看看信上的图案') end
        return
    end
    n=n+1
    done=n==GOAL
    lock=DELAY
    if done then present('全都送到了！小邮差真棒')
    else present('送对啦，下一封') end
end
function OnUpdate(dt) lock=math.max(0,lock-dt) end
function OnStart()
    local host=script.object
    host:SetAnchorMin(0,0)
    host:SetAnchorMax(1,1)
    host:SetPivot(.5,.5)
    host:SetSizeDelta(0,0)
    host:SetAnchoredPosition(0,0)
    host:SetVisible(true)
    host.showCursor=true
    host.disableCursorEventPassthrough=true
    host.disableKeyEventPassthrough=true
    local w,h=game.GetUICanvasSize()
    if w and h and w>0 and h>0 then k=math.min(w/1600,h/900) end
    if DELAY>0 then script:EnableUpdate(true) end
    rect(0,0,3600,2200,paper)
    dot(-682,227,249,0xFFE39B)
    for _,x in ipairs({-584,535}) do
        local y=x<0 and 174 or 272
        dot(x-61,y,60,milk)
        dot(x,y+14,90,milk)
        dot(x+45,y,63,milk)
        rect(x-8,y-10,110,40,milk)
    end
    dot(-660,-592,1090,0xBED29A)
    dot(690,-600,1200,grass)
    dot(215,-843,1220,0xABD194)
    rect(0,-682,3600,734,field)
    for _,x in ipairs({-706,-615,594,702}) do
        local y= -306+(x%9)*5
        rect(x,y-30,7,104,ink)
        dot(x,y+17,34,milk)
        dot(x,y+17,16,0xF7B14A)
        dot(x+15,y-24,27,field)
    end
    text('Name',0,378,610,100,'花 园 邮 局',54,ink)
    progress=text('Total',0,308,600,60,'',30,ink)
    rect(0,162,302,186,0xD9AB71)
    rect(0,170,302,186,0xE9B36A)
    rect(0,170,288,172,milk)
    for j=0,9 do
        for _,side in ipairs({-1,1}) do
            rect((j-4.5)*28,170+side*78,17,7,j%2==0 and paint[1] or paint[2])
        end
    end
    for i=1,3 do seals[i]=emblem(i,0,170,1.18) end
    for i=1,GOAL do marks[i]=dot((i-(GOAL+1)*.5)*33,48,18,sand) end
    advice=text('Hint',0,-9,960,63,'',32,ink)
    for i=1,3 do
        local x=(i-2)*340
        glows[i]=dot(x,-214,326,0xFFDF48)
        rect(x,-316,46,107,0x855837)
        rect(x,-370,105,15,0x4C684A)
        dot(x,-174,208,paint[i])
        rect(x,-231,208,126,paint[i])
        rect(x,-287,219,18,ink)
        rect(x,-146,134,22,ink)
        rect(x,-133,135,6,soft[i])
        emblem(i,x,-216,.90)
        local id=i
        post[i]=click('Box'..i,x,-186,219,231,function() send(id) end)
    end
    for j=1,26 do
        local side=(j%2)*2-1
        local x=side*(190+(j*29)%390)
        local y=66+(j*61)%245
        party[#party+1]=dot(x,y,13+(j%3)*7,paint[1+j%3])
    end
    bar=rect(0,170,240,102,ink)
    again=text('AgainLabel',0,170,235,100,'再玩一次',36,milk)
    retry=click('Again',0,170,240,102,fresh)
    fresh()
end
