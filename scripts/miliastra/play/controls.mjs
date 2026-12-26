import {View} from './view.mjs'
import {drawPaint} from './canvas.mjs'

const $ = id => document.getElementById(id)
const keys = new Set()
const movementKeys = ['w','a','s','d','arrowup','arrowleft','arrowdown','arrowright']
const speed = (dx,dz) => {
  const length = Math.max(1,Math.hypot(dx,dz))
  return [Math.round(dx*1000/length),Math.round(dz*1000/length)]
}

// The page only draws and listens. The level runs in `game play --open`; WORKER carries the messages there.
export function start(scene,worker,fail) {
  const canvas = document.querySelector('canvas')
  const view = new View(canvas,scene)
  let count = scene.seats.at(-1), seat = 0, round = 0, frame, ready = false, stopped = false
  let waiting = true, timer, last = performance.now(), started = false, elapsed = 0
  const inputs = [{id:0}, {id:0}]
  let paired = false, peer
  let touch, hintTimer, recording = false, previousHUD = ''
  function halt(i) {
    const move = inputs[i]
    move.id++
    move.goal = null
    move.path = []
    move.pointer = null
    move.drag = null
  }
  function setPair(enable) {
    unpress()
    if (enable && !peer) {
      const other = document.createElement('canvas')
      other.id = 'peer'
      other.setAttribute('aria-label','2 号玩家。点击地面、拖动或用方向键移动。')
      canvas.after(other)
      peer = new View(other,scene)
      bindSurface(peer,1)
    }
    paired = enable
    if (paired) {
      peer.update(frame)
      peer.camera = null
    }
    view.camera = null
    canvas.setAttribute('aria-label',paired ? '1 号玩家。点击地面、拖动或用 WASD 移动。' : '三维试玩场景。点地面或用方向键移动。')
    document.body.classList.toggle('paired',paired)
    $('partner').textContent = paired ? '回到换人' : '分屏同玩'
    $('partner').setAttribute('aria-pressed',String(paired))
    previousHUD = ''
    update()
  }
  const startTimer = setTimeout(()=>stop('没有连上本机的试玩，请重新运行 game play 关卡 --open。'),30000)
  $('title').textContent = scene.name

  function stop(message) {
    stopped = true
    worker.terminate()
    clearTimeout(startTimer)
    fail(message)
  }
  worker.onerror = e => stop(e.message || '和本机试玩的连接断了，请重新运行 game play 关卡 --open。')
  function hint(text,seconds=2) {
    clearTimeout(hintTimer)
    $('status').hidden = false
    $('status').textContent = text
    hintTimer = setTimeout(()=>$('status').hidden=true,seconds*1000)
  }
  function unpress() {
    keys.clear()
    touch = null
    halt(0)
    halt(1)
    $('nub').style.transform = ''
  }
  function fresh(players = count, record = false) {
    screens.length = 0
    unpress()
    if (players!==2 && paired) setPair(false)
    count = players
    seat = 0
    waiting = true
    previousHUD = ''
    started = false
    recording = record
    elapsed = 0
    $('status').hidden = true
    $('done').hidden = true
    $('outcome').textContent = $('both').textContent = ''
    worker.postMessage({type:'fresh',players,record,round:++round})
    canvas.focus({preventScroll:true})
  }
  function switchSeat() {
    if (count < 2 || paired || frame?.round!==round || frame.done) return
    unpress()
    seat = (seat+1)%count
    update()
    hint('现在控制 ' + (seat+1) + ' 号玩家',1.4)
  }
  // What the screen scripts draw, over the scene of the seat it belongs to: 1600 × 900, fitted and centred.
  const screens = [], overlays = new Map()
  function overlay(area) {
    let o = overlays.get(area)
    if (!o) {
      const el = document.createElement('canvas')
      el.className = 'ui'
      el.setAttribute('aria-hidden','true')
      area.canvas.after(el)
      o = {el, ctx: el.getContext('2d'), shown: null}
      overlays.set(area, o)
    }
    return o
  }
  function place(o, area) {
    const s = o.shown
    if (!s || !s.paint.length) { o.el.style.display = 'none'; return }
    const b = area.canvas.getBoundingClientRect(), k = Math.min(b.width/s.width, b.height/s.height)
    Object.assign(o.el.style, {display:'block', left:b.left+(b.width-s.width*k)/2+'px', top:b.top+(b.height-s.height*k)/2+'px',
      width:s.width*k+'px', height:s.height*k+'px'})
  }
  function showScreen(area, s) {
    const o = overlay(area)
    if (o.shown !== s) {
      o.shown = s
      if (s) {
        if (o.el.width !== s.width) o.el.width = s.width
        if (o.el.height !== s.height) o.el.height = s.height
        drawPaint(o.ctx, s.paint, s.width, s.height)
      }
    }
    place(o, area)
  }
  function showScreens() {
    showScreen(view, screens[paired ? 0 : seat] || null)
    if (peer) showScreen(peer, paired ? screens[1] || null : null)
  }
  window.addEventListener('resize', () => overlays.forEach((o, area) => place(o, area)))
  // A click on a control the script listens to goes to the screen, not to the ground. Y counts up, as in the game.
  function screenTap(area, i, e) {
    const o = overlays.get(area), s = o?.shown
    if (!s || o.el.style.display === 'none') return false
    const b = o.el.getBoundingClientRect()
    const x = (e.clientX-b.left)/b.width*s.width, y = s.height-(e.clientY-b.top)/b.height*s.height
    if (!s.hot.some(r => Math.abs(x-r.x) <= r.w/2 && Math.abs(y-r.y) <= r.h/2)) return false
    worker.postMessage({type:'tap', seat:i, x, y})
    return true
  }

  function update() {
    const player = frame.seats[seat]
    if (!player) return
    frame.seats.forEach((p,i) => { if (p.screen) screens[i] = p.screen })
    showScreens()
    const labels = frame.seats.map(p=>Object.values(p.text).filter(Boolean))
    const hud = JSON.stringify([seat,paired,labels])
    if (hud !== previousHUD) {
      previousHUD = hud
      for (const [i,el] of [$('task'),$('task2')].entries()) {
        const texts = paired ? labels[i] || [] : i===0 ? labels[seat] : []
        el.hidden = !paired && !texts.length
        el.replaceChildren(...texts.map(t => {
          const line = document.createElement('div')
          line.textContent = t
          return line
        }))
      }
    }
    const choices = frame.done ? [] : player.buttons || []
    const shown = JSON.stringify([seat,choices])
    if ($('choices').dataset.shown !== shown) {
      $('choices').dataset.shown = shown
      $('choices').replaceChildren(...choices.map(words => {
        const b = document.createElement('button')
        b.textContent = words
        b.onclick = () => { started = true; worker.postMessage({type:'press',seat,words}) }
        return b
      }))
    }
    $('choices').hidden = !choices.length || paired
    $('time').hidden = frame.countdown == null || labels[seat].some(t=>t.includes('秒')) || frame.done
    if (!$('time').hidden) $('time').textContent = '还剩 '+frame.countdown+' 秒'
    $('seat').hidden = count===1 || paired
    $('duo').hidden = $('partner').hidden = count===1
    $('seat').disabled = frame.done
    $('duo').textContent = paired
      ? '两人一起玩。1 号用 WASD，2 号用方向键，也能各点各的画面走动。按住并拖动可持续走。同一步先处理 1 号的动作。'
      : '按 Q 或点「换人」切换，另一人留在原地。点「分屏同玩」可在同一设备上同时控制两人。'
    $('seat').classList.toggle('alt',!!seat)
    $('seat').querySelector('i').textContent = seat+1
    $('mode').hidden = scene.seats.length<2
    $('mode').textContent = count===2 ? '单人重开' : '双人重开'
    $('recording').hidden = !frame.recording
    $('recording').textContent = frame.done ? '本局可保存操作' : '正在记录本局'
    if (recording && !frame.recording && frame.tick>2400) {
      recording = false
      hint('本局超过两分钟，可以只保存留言')
    }
    if (frame.done) {
      const wins = frame.seats.flatMap((p,i)=>p.result === 'win' ? [i+1] : [])
      $('outcome').textContent = wins.length===count ? (count===1?'挑战成功':'一起过关了') :
        wins.length ? wins[0]+' 号玩家获胜' : '再试一次'
      $('both').textContent = count===1 ? '本局结束' :
        frame.seats.map((p,i)=>(i+1)+' 号'+(p.result==='win'?'胜利':'未通过')).join('  ·  ')
      $('done').hidden = false
      $('status').hidden = true
      unpress()
    }
  }
  function download(value) {
    const file = new Blob([JSON.stringify(value)],{type:'application/json'})
    const a = document.createElement('a')
    a.href = URL.createObjectURL(file)
    a.download = '试玩反馈-'+scene.id.revision.slice(0,8)+'.json'
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),5000)
    $('notes').close()
    hint(value.trace?'已生成含本局操作的反馈文件':'已生成留言文件')
  }
  worker.onmessage = ({data:m}) => {
    if (m.type === 'failure') return stop(m.message)
    if (m.type === 'hint') return hint(m.text,2.4)
    if (m.type === 'feedback') {
      if (!m.saved) return download(m.value)
      $('notes').close()
      return hint('反馈已存进作品目录，交给 AI 就能复现这一局',3)
    }
    if (m.type === 'path' && m.id === inputs[m.seat].id) {
      const move = inputs[m.seat]
      move.path = m.path
      move.goal = move.path.shift()
    }
    if (m.type !== 'frame' || m.round !== round) return
    clearTimeout(startTimer)
    clearTimeout(timer)
    frame = m
    waiting = false
    view.update(frame)
    if (paired) peer.update(frame)
    update()
    for (const [i,reason] of (m.movement || []).entries()) {
      if (!reason || reason==='clear') continue
      inputs[i].goal = null
      inputs[i].path = []
      if (['gap','step','obstacle'].includes(reason)) {
        const label = paired ? (i+1)+' 号 · ' : ''
        hint(label+(reason==='gap'?'前面没有落脚处':'前面暂时过不去'),1.1)
      }
    }
    if (!ready) {
      ready = true
      $('screen').hidden = true
      canvas.focus()
    }
  }
  worker.postMessage({type:'start'})

  function paused() { return document.hidden || $('menu').open || $('notes').open }
  const openDialog = id => { unpress(); $(id).showModal() }
  $('reset').onclick = $('again').onclick = () => fresh()
  $('pause').onclick = () => openDialog('menu')
  $('resume').onclick = () => $('menu').close()
  $('mode').onclick = () => { $('menu').close(); fresh(count===1 ? 2 : 1) }
  $('seat').onclick = switchSeat
  $('partner').onclick = () => {
    if (ready && frame.round===round && count===2) setPair(!paired)
  }
  $('feedback').onclick = () => {
    $('erase').hidden = !frame?.recording
    $('privacy').textContent = frame?.recording ?
      '保存时包含本局操作、最后位置和提示文字。文件留在本机。' :
      '默认只保存留言和作品版本。文件留在本机，不会自动发送。'
    openDialog('notes')
  }
  $('erase').onclick = () => {
    recording = false
    worker.postMessage({type:'forget'})
    $('erase').hidden = true
    $('privacy').textContent = '已停止并清除本局记录。继续玩时不会再记录。'
  }
  $('record').onclick = () => {
    $('notes').close()
    fresh(count,true)
    hint('本局已开启记录。玩过后点「反馈」保存。')
  }
  $('cancel').onclick = () => $('notes').close()
  $('save').onclick = () => worker.postMessage({type:'save',note:$('note').value})
  document.addEventListener('keydown',e => {
    if (paused() || !ready || e.ctrlKey || e.altKey || e.metaKey) return
    const k = e.key.toLowerCase()
    if (movementKeys.includes(k)) {
      e.preventDefault()
      if (!frame.done) {
        keys.add(k)
        halt(paired ? Number(k.startsWith('arrow')) : seat)
        started = true
      }
    } else if (!e.repeat) {
      if (k==='q') switchSeat()
      if (k==='r') fresh()
      if (k==='escape') {e.preventDefault(); openDialog('menu')}
    }
  })
  document.addEventListener('keyup',e=>keys.delete(e.key.toLowerCase()))
  window.addEventListener('blur',unpress)
  document.addEventListener('visibilitychange',()=>{unpress(); last=performance.now()})
  function bindSurface(area, index) {
    const el = area.canvas
    const player = () => paired ? index : seat
    function tap(i,x,y) {
      const b = el.getBoundingClientRect()
      const target = area.ground((x-b.left)/b.width,(y-b.top)/b.height,i)
      if (target) {
        halt(i)
        started = true
        worker.postMessage({type:'plan',goal:target,id:inputs[i].id,seat:i})
      }
    }
    el.addEventListener('pointerdown',e => {
      if (!ready || paused() || frame.done || e.button!==0) return
      const i = player()
      if (screenTap(area, i, e)) { e.preventDefault(); return }
      if (!paired) {
        unpress()
        tap(i,e.clientX,e.clientY)
        return
      }
      const move = inputs[i]
      if (move.pointer) return
      halt(i)
      el.setPointerCapture(e.pointerId)
      move.pointer = {id:e.pointerId, x:e.clientX, y:e.clientY}
    })
    el.addEventListener('pointermove',e => {
      const move = inputs[player()], start = move.pointer
      if (start?.id !== e.pointerId) return
      const dx = e.clientX-start.x, dz = start.y-e.clientY
      if (!move.drag && Math.hypot(dx,dz)<8) return
      move.drag = speed(dx/40,dz/40)
      started = true
    })
    el.addEventListener('pointerup',e => {
      const i = player(), move = inputs[i]
      if (move.pointer?.id !== e.pointerId) return
      const tapOnly = !move.drag
      halt(i)
      if (tapOnly && !paused() && !frame.done) tap(i,e.clientX,e.clientY)
    })
    el.addEventListener('lostpointercapture', e => {
      const i = player()
      if (inputs[i].pointer?.id === e.pointerId) halt(i)
    })
    el.addEventListener('wheel',e=>{
      area.zoom=Math.min(1.72,Math.max(.76,area.zoom+Math.sign(e.deltaY)*.09))
    })
  }
  bindSurface(view,0)
  const stick = $('stick')
  function direction(e) {
    const r=stick.getBoundingClientRect(), k=r.width*.35
    const [x,z] = speed((e.clientX-r.left-r.width/2)/k,-(e.clientY-r.top-r.height/2)/k)
    touch=[x,z]
    $('nub').style.transform='translate('+x*k/1000+'px,'+(-z*k/1000)+'px)'
  }
  stick.onpointerdown=e=>{
    if (!ready || frame.done) return
    halt(seat)
    stick.setPointerCapture(e.pointerId)
    started=true
    direction(e)
  }
  stick.onpointermove=e=>{if (stick.hasPointerCapture(e.pointerId)) direction(e)}
  stick.onlostpointercapture=unpress

  function vector(i) {
    if (!paired && i!==seat) return [0,0]
    if (touch && !paired) return touch
    const move = inputs[i]
    if (move.drag) return move.drag
    while (move.goal) {
      const [x,,z]=frame.seats[i].position_m, [tx,tz]=move.goal
      if (Math.hypot(tx-x,tz-z)>.09) return speed((tx-x)*5,(tz-z)*5)
      move.goal=move.path.shift()
    }
    const held = (letter,arrow) => Number(((!paired || !i) && keys.has(letter)) || ((!paired || i) && keys.has(arrow)))
    return speed(held('d','arrowright')-held('a','arrowleft'),held('w','arrowup')-held('s','arrowdown'))
  }
  function loop(now) {
    if (stopped) return
    const dt = Math.min(.12,(now-last)/1000)
    last = now
    if (ready && !paused()) {
      if (started && !frame.done) {
        elapsed = Math.min(.25,elapsed+dt)
        if (elapsed>=.05 && !waiting) {
          const steps = inputs.some(m=>m.goal)?1:Math.min(3,Math.floor(elapsed/.05))
          elapsed-=steps*.05
          waiting=true
          const directions = frame.seats.map((p,i)=>vector(i))
          worker.postMessage({type:'step',directions,steps})
          timer=setTimeout(()=>stop('本局运行时间过长，已停止本地试玩。'),8000)
        }
      }
      const points=view.paint(dt,paired ? 0 : seat)
      if (paired) peer.paint(dt,1)
      for (let i=0; i<2; i++) {
        const pin = $('p'+(i+1)), p = points?.[i]
        pin.hidden = paired || count===1 || !p || p.depth<=0 || p.x<0 || p.x>1 || p.y<0 || p.y>1
        if (!pin.hidden) {
          pin.style.left=(p.x*100)+'%'
          pin.style.top=(p.y*100)+'%'
          pin.classList.toggle('active',i===seat)
        }
      }
    }
    requestAnimationFrame(loop)
  }
  requestAnimationFrame(loop)
}
