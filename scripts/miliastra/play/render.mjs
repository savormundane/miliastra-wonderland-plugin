// Small flat-shaded whitebox renderer. All vertices are in the level's Y-up
// frame. A depth buffer keeps planks, rails, props and players in the same view.
import {transform, add3} from './geometry.mjs'

const vertex = `#version 300 es
in vec3 point;
in vec3 tint;
uniform vec3 eye;
uniform vec4 lens;
out vec3 color;
out vec3 world;
out float depth;
void main() {
  vec3 p = point-eye;
  depth = p.z*lens.z - p.y*lens.w;
  gl_Position = vec4(p.x*lens.x, (p.y*lens.z+p.z*lens.w)*lens.y, depth*1.002-.2, depth);
  color = tint;
  world = point;
}`
const fragment = `#version 300 es
precision highp float;
in vec3 color;
in vec3 world;
in float depth;
out vec4 pixel;
uniform vec3 mist;
uniform vec3 players[2];
uniform vec3 lights[3];
float shade(vec3 feet) {
  vec3 d = world-feet;
  return (1.-smoothstep(.08,.65,length(d.xz+vec2(.04,.05)))) * (1.-smoothstep(.06,.56,abs(d.y+.06)));
}
void main() {
  vec3 base = color;
  base *= 1.-.36*max(shade(players[0]),shade(players[1]));
  for(int i=0;i<3;i++){
    float f = max(0.,1.-distance(world,lights[i])*.22);
    base += vec3(.24,.128,.035)*f*f;
  }
  float fog = 1.-exp(-max(0.,depth-10.)*.018);
  pixel = vec4(mix(base,mist,min(.76,fog)),1.);
}`

function hardware(canvas, gl) {
  const program = gl.createProgram()
  for (const [source, type] of [[vertex,gl.VERTEX_SHADER],[fragment,gl.FRAGMENT_SHADER]]) {
    const shader = gl.createShader(type)
    gl.shaderSource(shader,source)
    gl.compileShader(shader)
    if (!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader))
    gl.attachShader(program,shader)
    gl.deleteShader(shader)
  }
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program))
  gl.useProgram(program)
  gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer())
  for (const [key,offset] of [['point',0],['tint',12]]) {
    const index = gl.getAttribLocation(program,key)
    gl.enableVertexAttribArray(index)
    gl.vertexAttribPointer(index,3,gl.FLOAT,false,24,offset)
  }
  const locations = Object.fromEntries(['eye','lens','mist','players[0]','lights[0]'].map(k =>
    [k,gl.getUniformLocation(program,k)]))
  gl.enable(gl.DEPTH_TEST)
  return (vertices,camera) => {
    gl.viewport(0,0,canvas.width,canvas.height)
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT)
    gl.uniform3fv(locations.eye,camera.eye)
    gl.uniform4fv(locations.lens,camera.lens)
    gl.uniform3fv(locations.mist,camera.mist)
    gl.uniform3fv(locations['players[0]'],camera.players)
    gl.uniform3fv(locations['lights[0]'],camera.lights)
    gl.bufferData(gl.ARRAY_BUFFER,vertices,gl.DYNAMIC_DRAW)
    gl.drawArrays(gl.TRIANGLES,0,vertices.length/6)
  }
}

// Software fallback for desktop browsers with acceleration disabled.
function software(canvas) {
  const ctx = canvas.getContext('2d',{alpha:true})
  let image, depth
  return (v,camera) => {
    const W = canvas.width, H = canvas.height
    if (!image || image.width !== W || image.height !== H) {
      image = ctx.createImageData(W,H)
      depth = new Float32Array(W*H)
    }
    depth.fill(0)
    const rgb = image.data
    rgb.fill(0)
    const [rx,ry,c,s] = camera.lens, [cx,cy,cz] = camera.eye
    const project = i => {
      const y = v[i+1]-cy, z = v[i+2]-cz, d = c*z-s*y
      return [(1+rx*(v[i]-cx)/d)*W/2,(1-ry*(c*y+s*z)/d)*H/2,1/d]
    }
    for (let i=0; i<v.length; i+=18) {
      const [ax,ay,ad] = project(i), [bx,by,bd] = project(i+6), [ex,ey,ed] = project(i+12)
      if (ad<=0 || bd<=0 || ed<=0) continue
      const left = Math.max(0,Math.ceil(Math.min(ax,bx,ex))), right = Math.min(W-1,Math.floor(Math.max(ax,bx,ex)))
      const top = Math.max(0,Math.ceil(Math.min(ay,by,ey))), bottom = Math.min(H-1,Math.floor(Math.max(ay,by,ey)))
      const area = (by-ey)*(ax-ex)+(ex-bx)*(ay-ey)
      if (!area || top>bottom || left>right) continue
      const fog = Math.min(.7,Math.max(0,3/(ad+bd+ed)-10)*.014)
      const r = 255*(v[i+3]*(1-fog)+fog*camera.mist[0])
      const g = 255*(v[i+4]*(1-fog)+fog*camera.mist[1])
      const b = 255*(v[i+5]*(1-fog)+fog*camera.mist[2])
      for (let y=top; y<=bottom; y++) for (let x=left; x<=right; x++) {
        const u = ((by-ey)*(x-ex)+(ex-bx)*(y-ey))/area
        const t = ((ey-ay)*(x-ex)+(ax-ex)*(y-ey))/area
        if (u<0 || t<0 || u+t>1) continue
        const idx = y*W+x, d = u*ad+t*bd+(1-u-t)*ed
        if (d<=depth[idx]) continue
        depth[idx] = d
        rgb[idx*4] = r
        rgb[idx*4+1] = g
        rgb[idx*4+2] = b
        rgb[idx*4+3] = 255
      }
    }
    ctx.putImageData(image,0,0)
  }
}

const outlines = new Map()
function model(shape) {
  if (outlines.has(shape)) return outlines.get(shape)
  const faces = [], corners = []
  if (shape === 'box') {
    for (let i=0;i<8;i++) corners.push([(i&1) ? .5 : -.5,(i&2) ? .5 : -.5,(i&4) ? .5 : -.5])
    for (const [ring,axis] of [
      [[0,2,6,4],[-1,0,0]],[[1,3,7,5],[1,0,0]],[[0,1,5,4],[0,-1,0]],
      [[2,3,7,6],[0,1,0]],[[0,1,3,2],[0,0,-1]],[[4,5,7,6],[0,0,1]]])
      faces.push({ring,axis})
  } else {
    const sides = shape==='cylinder' ? 16 : 8
    for (let i=0; i<sides; i++) {
      const a = 2*Math.PI*i/sides
      for (const y of [-.5,.5]) corners.push([Math.sin(a)/2,y,Math.cos(a)/2])
      const b = a+Math.PI/sides, k = i*2, j = (k+2)%(2*sides)
      faces.push({ring:[k,k+1,j+1,j],axis:[Math.sin(b),0,Math.cos(b)]})
    }
    for (const r of [0,1]) faces.push({ring:Array.from({length:sides},(_,i) => i*2+r),axis:[0,r*2-1,0]})
  }
  const data = {faces,corners}
  outlines.set(shape,data)
  return data
}

export function mesh(array,center,scale,color,axes,shape='box') {
  const {faces,corners} = model(shape)
  const verts = corners.map(v => add3(center,transform(v.map((n,i)=>n*scale[i]),axes)))
  const value = parseInt(color.slice(1),16)
  for (const {ring,axis} of faces) {
    const [x,y,z] = transform(axis,axes)
    const sun = .41*x+.8*y-.42*z
    const light = .73+.13*y+.29*Math.max(0,sun)
    const r = (value>>16)/255*light+.04
    const g = (value>>8 & 255)/255*light+.025
    const b = (value & 255)/255*light+.045+.07*Math.max(0,-sun)
    for (let i=2;i<ring.length;i++) for (const k of [ring[0],ring[i-1],ring[i]]) {
      const v = verts[k]
      array.push(v[0],v[1],v[2],r,g,b)
    }
  }
}

export function renderer(canvas) {
  const gl = canvas.getContext('webgl2',{antialias:true,alpha:true})
  const draw = gl ? hardware(canvas,gl) : software(canvas)
  return (vertices,camera) => {
    let scale = gl ? Math.min(window.devicePixelRatio || 1,1.75) : Math.min(1,1000/canvas.clientWidth)
    const width = Math.round(canvas.clientWidth*scale), height = Math.round(canvas.clientHeight*scale)
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height }
    draw(vertices,camera)
  }
}
