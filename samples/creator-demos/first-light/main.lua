-- 所有人在同一个计时器亮起时才有机会出手
local round, ready, wins, settled = 0, false, 0, 0
local status, score, title, core, aura, burst, surface
local function color(v)
    return Color(math.floor(v/65536),math.floor(v/256)%256,v%256,255)
end
local seq=0
local function make(t,x,y,w,h,name)
    seq=seq+1
    local c=game.InstantiateClientUIControl(t,script.object)
    c.name=name or ('Shape'..seq)
    c:SetAnchorMin(.5,.5)
    c:SetAnchorMax(.5,.5)
    c:SetPivot(.5,.5)
    c:SetSizeDelta(w,h)
    c:SetAnchoredPosition(x,y)
    c:SetVisible(true)
    c:SetActive(true)
    return c
end
local function fill(t,x,y,w,h,hex)
    local c=make(t,x,y,w,h)
    c.imageColor=color(hex)
    return c
end
local function dot(x,y,w,hex) return fill(UI.Disk,x,y,w,w,hex) end
local function text(name,x,y,w,msg,size,hex)
    local c=make(UI.Words,x,y,w,100,name)
    c.text=msg
    c.fontSize=size
    c.horizontalAlignment=Enum.TextHorizontalAlignment.Middle
    c.verticalAlignment=Enum.TextVerticalAlignment.Middle
    c.adaptiveFontSize=false
    c.enableOutline=false
    c.fontColor=color(hex)
    c.bgColor=Color(0,0,0,0)
    return c
end
local function paint(msg,light,halo,inner)
    status.text=msg
    title.text=round==0 and '等灯亮起，点一下' or ('第 '..round..' 轮')
    score.text='我抢到了 '..wins..' 次'
    core.imageColor=color(light)
    surface.imageColor=color(inner)
    aura.imageColor=color(halo)
    for _,c in ipairs(burst) do c:SetVisible(ready) end
end
function OnInit()
    script:RegisterServerSignalHandler('灯光',function(_,p)
        local id,result=p[1],p[2]
        if id<round or id<=settled then return end
        round=id
        if result==2 then
            ready=true
            paint('快点亮灯！',0xFFF4A8,0x995A34,0xF9BB54)
        else
            settled=id
            ready=false
            if result==1 then
                wins=wins+1
                paint('这束光是你的！',0xDAFFD9,0x357882,0x5CD4B8)
            else
                paint('差一点，等下一束光',0xBBCAEC,0x3E467A,0x7286C1)
            end
        end
    end)
end
function OnStart()
    local host=script.object
    host:SetAnchorMin(0,0)
    host:SetAnchorMax(1,1)
    host:SetPivot(.5,.5)
    host:SetSizeDelta(0,0)
    host:SetAnchoredPosition(0,0)
    host.showCursor=true
    host.disableCursorEventPassthrough=true
    host:SetVisible(true)
    fill(UI.Paper,0,0,2450,1400,0x142843)
    for i=1,63 do
        local x=(i*283)%1596-798
        local y=(i*731)%900-450
        if math.abs(x)>425 or math.abs(y)>250 then dot(x,y,4+(i%5)*2,0x6492AC) end
    end
    dot(-690,-974,1570,0x203F60)
    dot(626,-1019,1700,0x245570)
    dot(-92,-1220,1880,0x19334D)
    title=text('Round',0,350,1000,'',60,0xDBEDF8)
    score=text('Wins',0,-358,800,'',47,0xBEDBED)
    status=text('Status',0,-254,1200,'',63,0xFFF4C8)
    aura=dot(0,47,438,0x304764)
    dot(0,47,374,0x17233D)
    surface=dot(0,47,334,0x7097A8)
    core=dot(0,47,277,0x506B87)
    dot(-57,106,65,0xFFFEE4)
    burst={}
    for j=0,21 do
        local a=j*math.pi/11
        local r=245+13*(j%2)
        burst[#burst+1]=dot(math.sin(a)*r,47+math.cos(a)*r,13+(j%2)*5,0xFFD782)
    end
    local hit=make(UI.Hit,0,47,374,374,'Lamp')
    hit.raycastTarget=true
    hit:AddCursorEventListener(Enum.CursorEventType.CursorClick,function()
        if not ready then
            if round==0 then status.text='还没亮，等一下' end
            return
        end
        local s=game.ServerSignal('抢光')
        s:AddInt(round)
        s:SendSignal()
    end)
    paint('盯住中间的灯',0x506B87,0x304764,0x7097A8)
end
