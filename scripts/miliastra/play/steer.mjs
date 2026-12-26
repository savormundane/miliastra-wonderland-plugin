// Optional local click steering. Never simulate progress by changing a game
// variable or jumping to the target: the result is only a list of destinations.
export function steer(game, player, goal) {
  const [x,h,z] = game.positions[player]
  const straight = [goal]
  const start = game.ground.land(x,z,h,true)
  if (start.error || Math.hypot(x-goal[0],z-goal[1]) > 35) return straight
  const check = (p,tx,tz) => {
    const n = Math.ceil(Math.hypot(tx-p.x,tz-p.z)/game.data.walk.stride)
    let y = p.y
    for (let i=1; i<=n; i++) {
      const at = game.ground.land(p.x+(tx-p.x)*i/n,p.z+(tz-p.z)*i/n,y)
      if (at.error) return null
      y = at.y
    }
    return {x:tx,y,z:tz}
  }
  const from = {x,y:start.y,z}
  if (check(from,...goal)) return straight
  // Keep the search local. If there's no safe detour, let the real movement
  // probe stop at the obstacle and tell the player why.
  const cost = p => Math.hypot(p.x-goal[0],p.z-goal[1])
  const open = [{...from,i:0,j:0,total:0,rank:cost(from)}]
  const best = new Map([['0:0',0]])
  const cell = .45
  for (let steps=0; steps<950 && open.length; steps++) {
    let next = 0
    for (let i=1; i<open.length; i++) if (open[i].rank < open[next].rank) next = i
    const p = open.splice(next,1)[0]
    if (best.get(p.i+':'+p.j) < p.total) continue
    if (cost(p)<.8 && check(p,...goal)) {
      const chain = [{x:goal[0],z:goal[1]}]
      for (let q=p; q; q=q.prev) chain.unshift(q)
      const result = []
      for (let i=0; i<chain.length-1;) {
        let j = chain.length-1
        while (j>i+1 && !check(chain[i],chain[j].x,chain[j].z)) j--
        result.push([chain[j].x,chain[j].z])
        i = j
      }
      return result
    }
    for (let dx=-1; dx<=1; dx++) for (let dz=-1; dz<=1; dz++) {
      if (!dx && !dz) continue
      const i=p.i+dx, j=p.j+dz, key=i+':'+j
      const total = p.total + cell*Math.hypot(dx,dz)
      if (best.has(key) && best.get(key) <= total+1e-7) continue
      const safe = check(p,x+i*cell,z+j*cell)
      if (!safe) continue
      best.set(key,total)
      open.push({...safe,i,j,total,prev:p,rank:total+cost(safe)*1.05})
    }
  }
  return straight
}
