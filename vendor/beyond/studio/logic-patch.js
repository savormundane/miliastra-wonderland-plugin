import { MAX_PLAYERS } from '../server/index.js'
import { activeMirrorTemplate } from '../server/mirror-center.js'
import { SIGNAL_TYPES } from '../server/signals.js'
import { SAVE_FIELD_TYPES, VAR_TYPES } from '../server/variables.js'

// Both agent transports advertise the same editable sections. Studio normalizes
// the merged document once, so rules can refer to definitions in the same patch.
const rows = description => ({ type: 'array', items: { type: 'object' }, description })
const section = properties => ({ type: 'object', properties, minProperties: 1, additionalProperties: false })
export const logicChangesSchema = section({
  enabled: { type: 'boolean', description: '服务端逻辑总开关' },
  playerCount: { type: 'integer', minimum: 1, maximum: MAX_PLAYERS, description: '工程默认试玩人数' },
  variables: section({
    structs: rows('基础结构体 {name,fields:[{name,type,default}]}，允许字典和结构体引用'),
    saveStructs: rows(`局内存档结构体 {name,fields:[{name,type,default,maxLength?}]}，类型：${SAVE_FIELD_TYPES.join(',')}`),
    defs: rows(`常规变量 {entityType:Level|PlayerSelf,name,type,default}，Struct/StructList 引用 struct，Dict 指定 keyType/valueType。类型：${VAR_TYPES.join(',')}`),
    saveTemplates: rows('局内存档模板 {index,name,entries:[{index:1,struct,maxRows}]}。每个模板只绑定一种 saveStructs 中的局内存档结构体。模板 1 生成一个结构体列表 1_chip_1，所有行同类型；用 maxRows 设置长度 1–1000，用列表下标访问各行。'),
    activeTemplateIndex: { type: 'integer', minimum: 0, maximum: 10, description: '启用的模板序号，0 停用' },
    saveSlot: { type: 'integer', minimum: 1, maximum: 50, description: '试玩存档槽位' },
  }),
  mirrorCenter: section({
    players: rows('模拟玩家 {credential,nickname,seat?}，凭证唯一，seat 可绑定 1–16'),
    entries: rows('旧格式镜像结构条目 {index,struct,maxRows,name?}，序号从 2 起，引用 saveStructs，序号 1 固定为整数主键'),
    mirrors: rows('旧格式每人一份 {credential,key,rows:{"2":[{Gold:88}]}}，rows 按条目序号存结构体列表'),
    templates: rows('镜像模板 {id,name,entries:[{index,struct,maxRows,name?}],mirrors:[{credential,key,rows}]}，id 正整数，各模板独立拥有 entries 和 mirrors；不能与顶层 entries/mirrors 同时提交'),
    activeTemplateId: { type: 'integer', minimum: 0, maximum: 2147483647, description: '启用的镜像模板 id，0 停用；省略时保留当前值，从旧格式转入时默认 1 或首个模板' },
    notificationTemplates: rows('最多 50 个玩家通知模板 {id,name,struct,maxLength,limitEnabled?}，正整数配置 ID，引用已有基础结构体。每位收件人合计最多 50 条；maxLength 为该模板上限 1–50，limitEnabled=false 仅关闭模板限制'),
    notifications: rows('预置待收通知 {from,to,configId,content}，收发双方使用玩家凭证，content 为模板结构体'),
  }),
  signalSchemas: rows(`信号定义 {name,params:[{name,type}]}，按 Lua 参数顺序。类型：${SIGNAL_TYPES.join(',')}`),
  rules: rows('按执行顺序提供 {id,enabled?,entityType:Level|PlayerSelf|PlayerN,event,actions}。signal 指定 signalName 全局监听；entityCreated 初始化；customVariableChanged 指定 name。动作 kind 为 setCustomVariable、modifyStruct 或 sendClientScriptSignal。{fromPlayer:{entityType:"PlayerSelf",field:"credential"}} 查询玩家凭证，field:"nickname" 获取昵称。requestMirrors、sendNotification、requestPlayerNicknames、requestFriendCredentials 使用 eventName 对应同实体的 mirrorReceived、notificationSent、playerNicknamesReceived、friendCredentialsReceived。requestNotifications 的 notificationsReceived 回调指定通知模板的基础结构体 struct，同实体同结构体仅首个启用节点处理；用 {fromResult:"eventName"}、{fromResult:"senders"} 等读取输出。'),
})

function checkSection(value, schema, label) {
  if (!value || typeof value !== 'object' || Array.isArray(value) || !Object.keys(value).length) {
    throw new Error(`${label} must be a non-empty object`)
  }
  for (const key of Object.keys(value)) {
    if (!Object.hasOwn(schema.properties, key)) throw new Error(`${label}.${key}: unknown or read-only section`)
  }
}

// Flat entries/mirrors are the old AI patch shape. Once a project has templates,
// apply them to the enabled template instead of creating a second top-level copy.
function mergeMirrorCenter(current = {}, changes) {
  const next = { ...current, ...changes }
  const templated = Object.hasOwn(changes, 'templates')
  const entries = Object.hasOwn(changes, 'entries')
  const mirrors = Object.hasOwn(changes, 'mirrors')
  if (templated && (entries || mirrors)) {
    throw new Error('changes.mirrorCenter: templates 不能与顶层 entries/mirrors 同时提交')
  }
  if (templated) {
    if (!Array.isArray(changes.templates)) throw new Error('changes.mirrorCenter.templates: expected an array')
    const converting = !Array.isArray(current.templates)
    delete next.entries
    delete next.mirrors
    if (converting && !Object.hasOwn(changes, 'activeTemplateId')) {
      next.activeTemplateId = changes.templates.some(template => template?.id === 1) ? 1 : (changes.templates[0]?.id ?? 0)
    }
    return next
  }
  if (!(entries || mirrors) || !Array.isArray(current.templates)) return next
  const active = activeMirrorTemplate(next)
  if (!active) throw new Error('changes.mirrorCenter.entries/mirrors: 当前没有启用的镜像模板，请先提交 activeTemplateId')
  next.templates = current.templates.map(template => template === active ? {
    ...template,
    ...(entries ? { entries: changes.entries } : {}),
    ...(mirrors ? { mirrors: changes.mirrors } : {}),
  } : template)
  delete next.entries
  delete next.mirrors
  return next
}

export function mergeLogicChanges(current, changes) {
  checkSection(changes, logicChangesSchema, 'changes')
  const next = { ...current, ...changes }
  for (const key of ['variables', 'mirrorCenter']) {
    if (!Object.hasOwn(changes, key)) continue
    checkSection(changes[key], logicChangesSchema.properties[key], `changes.${key}`)
    next[key] = key === 'mirrorCenter'
      ? mergeMirrorCenter(current[key], changes[key])
      : { ...current[key], ...changes[key] }
  }
  return next
}
