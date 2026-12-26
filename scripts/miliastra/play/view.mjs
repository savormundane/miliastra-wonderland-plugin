import {positioned, axesOf, transform, add3} from './geometry.mjs'
import {renderer, mesh} from './render.mjs'

const clamp = (x,lo,hi) => Math.max(lo,Math.min(hi,x))
const tint = ['#FF913E','#34D9CB']
const coat = ['#CD493A','#116AA0']
const deep = ['#682B3C','#183C68']
const skin = '#FFCA92', cream = '#FFEDBE', ink = '#362D42'
const offset = [0,-.02,0]

// Only the local walker is decorative. The scenery is rebuilt from the level.
function walker(array,feet,yaw,phase,speed,seat) {
  const axes = axesOf([0,yaw,0])
  const draw = (center,scale,color,turn=0,shape='box') => {
    const facing = !turn ? axes : axesOf([turn,0,0]).map(a=>transform(a,axes))
    mesh(array,add3(feet,transform(center,axes)),scale,color,facing,shape)
  }
  const swing = Math.sin(phase)*speed
  const bounce = .052*Math.abs(swing)
  const top = .89 + bounce
  for (const side of [-1,1]) {
    const step = .138*side*swing, up = .10*Math.max(0,Math.cos(phase)*side)*speed
    draw([side*.116,.36+up/2,step/2],[.17,.44,.18],ink,side*swing*20)
    draw([side*.116,.112+up,step+.03],[.20,.17,.27],deep[seat])
    draw([side*.116,.04+up,step+.03],[.21,.06,.28],cream)
    draw([side*.321,top-.04,-step*.8],[.17,.36,.20],coat[seat],-side*swing*24)
    draw([side*.323,top-.232,-step*1.16],[.152,.166,.155],skin)
  }
  draw([0,top-.085,0],[.54,.58,.41],coat[seat],0,'cap')
  draw([0,top-.292,0],[.59,.10,.44],deep[seat],0,'cap')
  draw([0,top+.198,.01],[.55,.135,.48],tint[seat],0,'cap')
  draw([0,top+.47,0],[.58,.49,.52],skin,0,'cap')
  draw([0,top+.605,-.068],[.62,.287,.55],ink,0,'cap')
  draw([0,top+.41,-.194],[.53,.24,.24],ink,0,'cap')
  for (const side of [-1,1]) {
    draw([side*.11,top+.44,.25],[.044,.072,.026],ink)
    draw([side*.278,top+.44,.048],[.087,.124,.134],skin)
  }
  draw([0,top+.722,0],[.785,.07,.75],tint[seat],0,'cap')
  draw([0,top+.806,-.029],[.59,.154,.57],coat[seat],0,'cap')
  draw([0,top+.868,-.025],[.52,.076,.52],tint[seat],0,'cap')
  draw([.043,top-.029,-.204],[.34,.355,.17],deep[seat])
  draw([.043,top+.048,-.267],[.363,.144,.076],cream)
  draw([.043,top-.002,-.31],[.061,.11,.036],tint[seat])
  draw([-.176,top+.056,-.278],[.122,.38,.055],tint[seat],19+7*swing)
}

function batch(obj, pose) {
  const list = []
  for (const {part,center,axes} of positioned(obj,pose))
    mesh(list,center,part.scale,part.color,axes,part.shape)
  return new Float32Array(list)
}

const far = [0,-1000,0]
export class View {
  constructor(canvas, data) {
    this.canvas = canvas
    this.data = data
    this.render = renderer(canvas)
    this.entities = Object.entries(data.owners).map(([id,obj]) => ({id,obj,solid:batch(obj)}))
    const hour = data.view.environments[0]?.hour ?? 12
    const sunset = hour >= 17 || hour <= 7
    document.body.classList.toggle('sunset',sunset)
    this.mist = sunset ? [1,.74,.51] : [.65,.86,.97]
    this.players = []
    this.tall = this.entities.some(item => {
      for (let i=1; i<item.solid.length; i+=6) if (item.solid[i] > 5+data.spawn[1]) return true
      return false
    })
    this.camera = null
    this.zoom = 1
    this.array = new Float32Array()
    this.target = null
  }

  update(frame) {
    if (!frame.tick) {
      this.players = []
      this.camera = null
    }
    this.frame = frame
    frame.feet.forEach((p,i) => {
      const prev = this.players[i]
      if (!prev) this.players[i] = {p:[...p],goal:p,angle:0,yaw:0,phase:0,speed:0}
      else {
        const dx = p[0]-prev.goal[0], dz = p[2]-prev.goal[2]
        if (Math.hypot(dx,dz)>1) prev.p = [...p]
        else if (Math.abs(dx)+Math.abs(dz)>1e-4) prev.yaw = Math.atan2(dx,dz)*180/Math.PI
        prev.goal = p
      }
    })
  }

  project(point) {
    const {eye,lens:[rx,ry,c,s]} = this.camera
    const [x,y,z] = point.map((v,i)=>v-eye[i])
    const depth = z*c-y*s
    return {x: (1+x*rx/depth)*.5, y:(1-(c*y+s*z)*ry/depth)*.5, depth}
  }

  ground(x,y,seat) {
    if (!this.camera || !this.players[seat]) return
    const {eye,lens:[rx,ry,c,s]} = this.camera
    const dx = (2*x-1)/rx, v = (1-2*y)/ry, dy = c*v-s, dz = c+s*v
    if (dy>-.07) return
    const distance = (this.players[seat].p[1]-eye[1])/dy
    return [eye[0]+dx*distance,eye[2]+dz*distance]
  }

  paint(dt, seat) {
    if (!this.frame || !this.players[seat]) return
    const frame = this.frame
    const followers = []
    for (const actor of this.players) {
      const last = actor.p
      const t = 1-Math.exp(-dt*27)
      actor.p = actor.p.map((v,i)=>v+(actor.goal[i]-v)*t)
      actor.angle += (((actor.yaw-actor.angle)%360+540)%360-180)*Math.min(1,dt*15)
      const moved = Math.hypot(actor.p[0]-last[0],actor.p[2]-last[2])
      actor.phase += moved*4.5
      actor.speed += (clamp(moved/Math.max(dt,.01)/3,0,1)-actor.speed)*Math.min(1,dt*13)
      followers.push([...actor.p])
    }
    if (followers.length === 2) {
      const [a,b] = followers
      const split = clamp((.83-Math.hypot(a[0]-b[0],a[2]-b[2]))*.54,0,.45)
      a[0] -= split
      b[0] += split
    }

    const focus = [...this.players[seat].p]
    const aspect = this.canvas.clientWidth/Math.max(1,this.canvas.clientHeight)
    const entered = this.data.view.cameras[0]
    const narrow = aspect<.85
    // Keep nearby airborne actions in shot even on one half of a phone.
    // Only bias the eye. Clicks still intersect the player's ground plane.
    const cramped = clamp((1.35-aspect)*2,0,1)
    if (cramped) {
      let weight = 0, x = 0, y = 0
      for (const [id,pose] of Object.entries(frame.poses)) {
        if (frame.visible[id] === false) continue
        const [dx,dy,dz] = pose.position_m.map((v,i)=>v-focus[i])
        const near = clamp((9-Math.hypot(dx,dz))/4,0,1)
        const amount = near * clamp((dy-1.5)/1.7,0,1)
        weight += amount
        x += amount*clamp(dx,-4,4)
        y += amount*clamp(dy,0,5)
      }
      focus[0] += x*cramped*.42/Math.max(1,weight)
      focus[1] += y*cramped*.31/Math.max(1,weight)
    }
    const distance = clamp(entered?.distance_m ?? 7,this.tall ? 9.35 : 6.8,11)*this.zoom*clamp(1.09/aspect,1,2.15)
    const pitch = (this.tall ? 27 : narrow ? 33 : 28)*Math.PI/180
    const lens = 1/Math.tan((clamp(entered?.fov_deg ?? 53,this.tall ? 58 : 51,65)+(narrow?9:0))*Math.PI/360)
    const eye = [focus[0],focus[1]+distance*(this.tall ? .97 : narrow ? .87 : .76),focus[2]-distance]
    if (!this.camera || Math.hypot(...eye.map((v,i)=>v-this.camera.eye[i]))>9)
      this.camera = {eye}
    else this.camera.eye = eye.map((v,i) => this.camera.eye[i]+(v-this.camera.eye[i])*(1-Math.exp(-dt*11)))
    this.camera.lens = [lens/aspect,lens,Math.cos(pitch),Math.sin(pitch)]
    this.camera.mist = this.mist
    this.camera.players = [...followers[0],...(followers[1] || far)]
    this.camera.lights = [0,1,2].flatMap(i=>this.data.view.lights[i]?.position_m || far)
    const pieces = []
    for (const item of this.entities) {
      if (frame.visible[item.id] === false) continue
      const pose = frame.poses[item.id]
      if (pose) {
        if (item.pose !== pose) item.dynamic = batch(item.obj, pose)
        item.pose = pose
        pieces.push(item.dynamic)
      } else pieces.push(item.solid)
    }
    const actors = []
    for (const [i,pos] of followers.entries()) {
      const a = this.players[i]
      walker(actors,add3(pos,offset),a.angle,a.phase,a.speed,i)
    }
    pieces.push(actors)
    const length = pieces.reduce((a,p)=>a+p.length,0)
    if (length>this.array.length) this.array = new Float32Array(length+2048)
    let start = 0
    for (const part of pieces) {this.array.set(part,start); start+=part.length}
    this.render(this.array.subarray(0,start),this.camera)
    return followers.map(p => this.project(add3(p,[0,2.13,0])))
  }
}
