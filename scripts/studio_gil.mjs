// Compare the actual drawing. A .text value on a covered or clipped widget is insufficient.
// Keep its original box, background and alignment and blank just one line for each probe.
export function checkDrawing(snap, checks, render, image) {
 for (const check of checks) {
  const matches = snap.paint.filter(p => p.name === check.name);
  const source = {target:check.name,frame:snap.frame,time:snap.time};
  if (matches.length !== 1) {
   return {...source,code:'beyond_render_target',message:'Render target missing or ambiguous: '+check.name,
           expected:1,actual:matches.length};
  }
  const item=matches[0];
  for (const [field,expected] of Object.entries(check)) {
   if (field==='name') continue;
   const failure=(actual,reason) => ({...source,code:'beyond_render_assertion_failed',field,expected,actual,
    message:'Render assertion failed: '+check.name+'.'+field+(reason?' — '+reason:'')});
   if (field!=='visible_text') {
    if (item[field]!==expected) return failure(item[field]??null);
    continue;
   }
   const layout=item.textLayout;
   if (item.text!==expected) return failure(item.text??null,'文字不符');
   if (item.kind!=='textbox' || !layout || layout.richLines || !layout.lines?.length) {
    return failure(null,'无法确认可见行，请使用普通文本控件');
   }
   const lines=layout.lines;
   if (layout.fits!==true || layout.visibleLineCount<lines.length ||
       lines.join('').replace(/\s/g,'')!==expected.replace(/\s/g,'')) {
    return failure(lines.slice(0,layout.visibleLineCount),'文字没有完整排下');
   }
   for (const [i,line] of lines.entries()) {
    if (!line.trim()) continue;
    const blank={...item,textLayout:{...layout,lines:lines.map((s,j)=>j===i?'':s)}};
    const without=render(snap.paint.map(p=>p===item?blank:p), snap.canvasWidth,snap.canvasHeight,
                         {background:'transparent'});
    if (Buffer.compare(image.data,without.data)===0) {
     return failure({line:i+1,drawn:false},'第 '+(i+1)+' 行没有改变最终画面，检查遮挡、透明度和位置');
    }
   }
  }
 }
 return null;
}

// Read an already verified GIL subtree through the pinned Studio GIA codec.
// Both joint tests and the rendered preview must see the same control hierarchy.
export async function studioProject(gil, entry = new URL('../vendor/beyond/studio/index.js', import.meta.url)) {
  const { importGia } = await import(new URL('./gia/codec.js', entry))
  const imported = importGia(Buffer.from(gil.envelope, 'base64'))
  if (imported.warnings.length !== 1) throw Error('Unexpected conversion warnings: ' + imported.warnings.join('; '))
  const server = imported.project
  server.canvasId = gil.canvas
  server.meta.assetType = 'server-control-template'
  server.meta.sourceFormat = 'gil-subtree'
  const byGuid = new Map()
  function visit(node) {
    if (node.guid) {
      if (byGuid.has(node.guid)) throw Error('Repeated control GUID')
      byGuid.set(node.guid, node)
    }
    for (const child of node.children || []) visit(child)
  }
  visit(server.root)
  if (gil.guids.length !== byGuid.size || gil.guids.some(g => !byGuid.has(g))) {
    throw Error('Converted GUID inventory differs')
  }
  if (!gil.templates_envelope) return { project: server, byGuid }
  const templates = importGia(Buffer.from(gil.templates_envelope, 'base64'))
  const client = templates.project
  const indices = new Set(client.root.children.map(node => node.guid))
  const expected = Object.values(gil.template_indices)
  if (templates.warnings.length !== 1 || indices.size !== expected.length || expected.some(guid => !indices.has(guid))) {
    throw Error('动态模板的 GUID 与关卡绑定不一致。')
  }
  client.canvasId = gil.canvas
  const project = { format: 'qxqy-simulator-save', version: 4, activeAssetType: 'server-control-template',
    assets: { server, client } }
  return { project, byGuid }
}
