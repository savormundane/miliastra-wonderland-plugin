import {View} from './view.mjs'

const $ = id => document.getElementById(id)
const keys = new Set()
const movementKeys = ['w','a','s','d','arrowup','arrowleft','arrowdown','arrowright']
const speed = (dx,dz) => {
  const length = Math.max(1,Math.hypot(dx,dz))
  return [Math.round(dx*1000/length),Math.round(dz*1000/length)]
}

export function start(scene,runtime,url,fail) {
  const worker = new Worker(url)
  const canvas = document.querySelector('canvas')
  const view = new View(canvas,scene)
  let count = scene.seats.at(-1), seat = 0, frame, ready = false, stopped = false
  let waiting = true, timer, last = performance.now(), started = false, elapsed = 0
  let path = [], pathID = 0
  let touch, goal, hintTimer, recording = false, previousHUD = ''
  const startTimer = setTimeout(()=>stop('该浏览器未能在本机核对关卡。可以保留关卡副本。'),30000)
  $('title').textContent = scene.name

  function stop(message) {
    stopped = true
    worker.terminate()
    clearTimeout(startTimer)
    fail(message)
  }
  worker.onerror = e => stop(e.message || '本机未能载入试玩组件')
  function hint(text,seconds=2) {
    clearTimeout(hintTimer)
    $('status').hidden = false
    $('status').textContent = text
    hintTimer = setTimeout(()=>$('status').hidden=true,seconds*1000)
  }
  function unpress() {
    keys.clear()
    touch = goal = null
    pathID++
    path = []
    $('nub').style.transform = ''
  }
  function fresh(players = count, record = false) {
    unpress()
    count = players
    seat = 0
    waiting = true
    previousHUD = ''
    started = false
    recording = record
    elapsed = 0
    $('status').hidden = true
    $('done').hidden = true
    worker.postMessage({type:'fresh',players,record})
    canvas.focus({preventScroll:true})
  }
  function switchSeat() {
    if (count < 2 || frame?.done) return
    unpress()
    seat = (seat+1)%count
    update()
    hint('现在控制 ' + (seat+1) + ' 号玩家',1.4)
  }
  function update() {
    const player = frame.seats[seat]
    if (!player) return
    const labels = Object.values(player.text).filter(Boolean)
    const hud = JSON.stringify(labels)
    if (hud !== previousHUD) {
      previousHUD = hud
      $('task').replaceChildren(...labels.map(t => {
        const line = document.createElement('div')
        line.textContent = t
        return line
      }))
      $('task').hidden = !labels.length
    }
    $('time').hidden = frame.countdown == null || labels.some(t=>t.includes('秒')) || frame.done
    if (!$('time').hidden) $('time').textContent = '还剩 '+frame.countdown+' 秒'
    $('seat').hidden = $('duo').hidden = count===1
    $('seat').disabled = frame.done
    $('seat').classList.toggle('alt',!!seat)
    $('seat').querySelector('i').textContent = seat+1
    $('mode').hidden = scene.seats.length<2
    $('mode').textContent = count===2 ? '单人重开' : '双人重开'
    $('recording').hidden = !frame.recording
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
    if (m.type === 'feedback') return download(m.value)
    if (m.type === 'path' && m.id === pathID) {
      path = m.path
      goal = path.shift()
    }
    if (m.type !== 'frame') return
    clearTimeout(startTimer)
    clearTimeout(timer)
    frame = m
    waiting = false
    view.update(frame)
    update()
    const reason = m.movement?.[seat]
    if (reason && reason!=='clear') {
      goal = null
      path = []
      if (['gap','step','obstacle'].includes(reason))
        hint(reason==='gap'?'前面没有落脚处':'前面暂时过不去',1.1)
    }
    if (!ready) {
      ready = true
      $('screen').hidden = true
      canvas.focus()
    }
  }
  worker.postMessage({type:'start',scene,runtime})

  function paused() { return document.hidden || $('menu').open || $('notes').open }
  const openDialog = id => { unpress(); $(id).showModal() }
  $('reset').onclick = $('again').onclick = () => fresh()
  $('pause').onclick = () => openDialog('menu')
  $('resume').onclick = () => $('menu').close()
  $('mode').onclick = () => { $('menu').close(); fresh(count===1 ? 2 : 1) }
  $('seat').onclick = switchSeat
  $('feedback').onclick = () => {
    $('privacy').textContent = frame?.recording ?
      '保存时包含本局操作、最后位置和提示文字。文件留在本机。' :
      '默认只保存留言和作品版本。文件留在本机，不会自动发送。'
    openDialog('notes')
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
      if (!frame.done) {keys.add(k); goal=null; pathID++; started=true}
    } else if (!e.repeat) {
      if (k==='q') switchSeat()
      if (k==='r') fresh()
      if (k==='escape') {e.preventDefault(); openDialog('menu')}
    }
  })
  document.addEventListener('keyup',e=>keys.delete(e.key.toLowerCase()))
  window.addEventListener('blur',unpress)
  document.addEventListener('visibilitychange',()=>{unpress(); last=performance.now()})
  canvas.addEventListener('pointerdown',e => {
    if (!ready || paused() || frame.done || e.button!==0) return
    const b = canvas.getBoundingClientRect()
    const target = view.ground((e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height,seat)
    if (target) {
      unpress()
      started = true
      worker.postMessage({type:'plan',goal:target,id:pathID,seat})
    }
  })
  canvas.addEventListener('wheel',e=>{
    view.zoom=Math.min(1.72,Math.max(.76,view.zoom+Math.sign(e.deltaY)*.09))
  })
  const stick = $('stick')
  function direction(e) {
    const r=stick.getBoundingClientRect(), k=r.width*.35
    const [x,z] = speed((e.clientX-r.left-r.width/2)/k,-(e.clientY-r.top-r.height/2)/k)
    touch=[x,z]
    $('nub').style.transform='translate('+x*k/1000+'px,'+(-z*k/1000)+'px)'
  }
  stick.onpointerdown=e=>{
    if (!ready || frame.done) return
    pathID++
    stick.setPointerCapture(e.pointerId)
    started=true
    goal=null
    direction(e)
  }
  stick.onpointermove=e=>{if (stick.hasPointerCapture(e.pointerId)) direction(e)}
  stick.onlostpointercapture=unpress

  const held = (a,b) => Number(keys.has(a) || keys.has(b))
  function vector() {
    if (touch) return touch
    while (goal) {
      const [x,,z]=frame.seats[seat].position_m
      if (Math.hypot(goal[0]-x,goal[1]-z)>.09) return speed((goal[0]-x)*5,(goal[1]-z)*5)
      goal=path.shift()
    }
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
          const steps = goal?1:Math.min(3,Math.floor(elapsed/.05))
          elapsed-=steps*.05
          waiting=true
          const directions = frame.seats.map((p,i)=>i===seat?vector():[0,0])
          worker.postMessage({type:'step',directions,steps})
          timer=setTimeout(()=>stop('本局运行时间过长，已停止本地试玩。'),8000)
        }
      }
      const points=view.paint(dt,seat)
      for (let i=0; i<2; i++) {
        const pin = $('p'+(i+1)), p = points?.[i]
        pin.hidden = count===1 || !p || p.depth<=0 || p.x<0 || p.x>1 || p.y<0 || p.y>1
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
