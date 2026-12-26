// Y-up world coordinates; local rotations are applied in the order Z, X, Y.
const basis = [[1,0,0],[0,1,0],[0,0,1]]
const add3 = (a,b) => [a[0]+b[0],a[1]+b[1],a[2]+b[2]]
const transform = (v,axes) => [0,1,2].map(i => axes[0][i]*v[0]+axes[1][i]*v[1]+axes[2][i]*v[2])
function axesOf(angles) {
  if (angles.every(v => !v)) return basis
  const [a,b,c] = angles.map(v => v*Math.PI/180)
  const sa = Math.sin(a), ca = Math.cos(a), sb = Math.sin(b), cb = Math.cos(b), sc = Math.sin(c), cc = Math.cos(c)
  return [
    [cc*cb+sa*sb*sc, ca*sc, -cc*sb+sa*cb*sc],
    [-sc*cb+sa*sb*cc, ca*cc, sc*sb+sa*cb*cc],
    [ca*sb, -sa, ca*cb]
  ]
}
function positioned(owner, pose = owner) {
  const outer = axesOf(pose.rotation_deg)
  return owner.parts.map(part => {
    const axes = axesOf(part.rotation_deg).map(v => transform(v, outer))
    const center = add3(pose.position_m, transform(part.position_m, outer))
    return {part, center, axes}
  })
}
function boxesFor(owner, pose, moving, collision) {
  const list = []
  for (const {part, center, axes} of positioned(owner, pose)) {
    if (!collision || !part.solid && part.decoration) continue
    const half = [0,1,2].map(i => axes.reduce((s, v, j) => s + Math.abs(v[i])*part.scale[j]/2, 0))
    let plane
    if (!moving && part.shape === 'box' && axes.some(v => Math.abs(v[1]) > 1 - 1e-10)) {
      plane = axes.map(([a,b,c],i) => Math.abs(b) < 1e-5 ? [a,c,part.scale[i]/2] : null).filter(Boolean)
      if (plane.length !== 2) plane = null
    }
    list.push({center, plane, part, high:add3(center, half), low:center.map((v,i) => v-half[i])})
  }
  return list
}

export {positioned, axesOf, transform, add3}

export class Ground {
  constructor(scene) {
    this.scene = scene
    this.rules = scene.data.walk
    this.solids = Object.entries(scene.data.owners).map(([id, owner]) => ({id:+id, owner}))
    this.feet = [[0,0], ...Array.from({length:8}, (_, i) =>
      [Math.cos(i*Math.PI/4)*.8*this.rules.radius, Math.sin(i*Math.PI/4)*.8*this.rules.radius])]
  }

  land(x,z,h,start = false) {
    const {radius:r, height, sole, step} = this.rules
    const tops = [], near = []
    for (const item of this.solids) {
      const {id, owner} = item
      const active = this.scene.paths.get(id)
      const collision = this.scene.collision.get(id) ?? owner.solid
      if (!item.parts || active?.moving || item.moving || item.collision !== collision) {
        item.moving = active?.moving
        item.collision = collision
        item.parts = boxesFor(owner, this.scene.pose(id), item.moving, collision)
      }
      for (const {low:lo, high:hi, center, plane, part} of item.parts) {
        if (lo[0]>x+r || hi[0]<x-r || lo[2]>z+r || hi[2]<z-r ||
            hi[1]<h-(start ? 1.25 : step) || lo[1]>h+height+step) continue
        if (plane) {
          const uv = plane.map(([a,b,length]) => [a,b,a*(x-center[0])+b*(z-center[2]),length])
          if (uv.reduce((sum,[a,b,u,k]) => sum + Math.max(0, Math.abs(u)-k)**2,0) > r*r) continue
          if (hi[1] <= h+step+1e-6) tops.push({y:hi[1],id,uv})
        }
        near.push([lo[1],hi[1],id,part])
      }
    }
    const supports = new Set()
    let y = -Infinity, lowest = Infinity
    for (const top of tops) y = Math.max(y,top.y)
    for (const [dx,dz] of this.feet) {
      let best
      for (const top of tops)
        if (top.uv.every(([a,b,u,k]) => Math.abs(u + dx*a + dz*b) <= k+1e-6) &&
            (!best || top.y > best.y || top.y === best.y && top.id > best.id)) best = top
      if (!best) return {error:'gap'}
      lowest = Math.min(lowest,best.y)
      supports.add(best.id)
    }
    if (y-lowest > step + 1e-6) return {error:'step'}
    const blockers = []
    for (const [lo,hi,id,part] of near) if (lo < y+height && hi > y+sole) blockers.push([id,part])
    if (blockers.length) return {error:'obstacle',blockers}
    return {y, supports}
  }
}
