import { flow, graphBuilder, graphType, param, signalBindings, source } from './server-graph.js'
import { MIRROR_VARIABLE_NAME, PLAYER_SLOTS } from '../../server/index.js'
import { serverRequirements } from './server-requirements.js'
import { structureBindings } from './server-structures.js'
import { assembleCredentials, nicknamePin } from './server-specializations.js'
import { activeMirrorTemplate } from '../../server/mirror-center.js'

// 7.3 server family 20000. Slot 0 on these callbacks carries the request name.
const callbacks = new Map([['playerNicknamesReceived', 4549], ['friendCredentialsReceived', 4550],
  ['notificationSent', 4555], ['notificationsReceived', 4556], ['mirrorReceived', 4560]])

function literalType(value) {
  if (typeof value === 'boolean') return 'Bool'
  if (typeof value === 'string') return 'String'
  if (typeof value === 'number') return Number.isInteger(value) ? 'Int' : 'Float'
  if (value?.x != null && value.y != null && value.z != null) return 'Vector3'
}

export function logicChoices(logic) {
  if (logic.enabled === false) return []
  const rows = new Map()
  for (const rule of logic.rules) {
    if (rule.enabled === false) continue
    const entityType = rule.entityType ?? 'Level'
    if (!rows.has(entityType)) rows.set(entityType, { entityType, ruleIds: [] })
    rows.get(entityType).ruleIds.push(rule.id)
  }
  return [...rows.values()]
}

export function exportServerLogic(logic, title, options) {
  const active = logic.rules.filter(r => r.enabled !== false)
  if (logic.enabled === false || !active.length) throw new Error('没有已启用的服务端逻辑规则')
  const owners = logicChoices(logic).map(r => r.entityType)
  const owner = options.entityType || (owners.length === 1 && owners[0])
  if (!owners.includes(owner)) throw new Error(`请选择节点图监听实体：${owners.join('、')}`)
  const rules = active.filter(r => (r.entityType ?? 'Level') === owner)
  const requirements = serverRequirements(logic, rules)
  const graph = graphBuilder()
  const bindings = signalBindings(options.referenceGias)
  const { bind, mirror, writeMirror, readPrimary, modifyPrimary } = structureBindings(logic, graph, options.referenceGias)
  const initializeMirror = '读取或修改 2_mirror_1 前，须先在该玩家上设置初始值。'
  const receivers = new Set()
  // Native 4555 only returns the event name and result enum. An ID can only be
  // recovered when every matching send on this entity uses the same template.
  const sentConfigs = new Map()
  for (const rule of rules) for (const action of rule.actions) {
    if (action.kind !== 'sendNotification') continue
    if (!sentConfigs.has(action.eventName)) sentConfigs.set(action.eventName, new Set())
    sentConfigs.get(action.eventName).add(action.configId)
  }
  function notificationId(configId) {
    const id = options.notificationBindings?.[configId]
    if (!Number.isInteger(id) || id < 1 || id > 2147483647) throw new Error(`请填写通知 ${configId} 对应的目标工程配置 ID`)
    return id
  }
  const warnings = new Set([`实验性导出：仅含 ${owner} 的 ${rules.length} 条启用规则；导入后需自行挂载并核对自定义变量和信号。`])
  const schema = name => logic.signalSchemas?.find(s => s.name === name)?.params
  const enableMirror = '镜像模板导入后默认未启用，请在目标工程核对并启用。'
  if (activeMirrorTemplate(logic.mirrorCenter) && !rules.some(r => r.event === 'mirrorReceived') &&
      rules.some(r => r.actions.some(a => a.kind === 'requestMirrors')) && mirror()) {
    warnings.add(enableMirror)
  }
  for (const row of requirements) warnings.add(`需在目标工程配置：${row}`)
  const nicknameMap = 'Dict<PlayerCredential,String>'
  const variables = new Map((logic.variables?.defs ?? []).map(d => [`${d.entityType}.${d.name}`,
    d.type === 'Dict' && d.keyType === 'PlayerCredential' && d.valueType === 'String' ? nicknameMap : d.type]))
  const varKey = ref => `${ref.entityType === 'Level' ? 'Level' : 'PlayerSelf'}.${ref.name}`
  const name = `${title} - ${owner}`
  let y = 0

  for (const rule of rules) {
    let x = 0, depth = 0, height = 0, actionIndex = -1
    function step(id, concrete) {
      depth = 0
      x += 420
      return graph.node(id, concrete, x, y)
    }
    function query(id, concrete) {
      depth += 260
      height = Math.max(height, depth)
      return graph.node(id, concrete, x, y + 350 + depth)
    }
    function entity(target, absolute = false) {
      if (!absolute && (target === owner || (target === 'PlayerSelf' && owner !== 'Level'))) return source(query(73))
      const lookup = query(75)
      if (target === 'Level') {
        if (!Number.isInteger(options.levelGuid) || options.levelGuid <= 0) throw new Error('跨实体访问需要填写目标关卡实体 GUID')
        param(lookup, 3, 0, 'Guid', { literal: options.levelGuid })
      } else if (PLAYER_SLOTS.includes(target)) {
        const player = query(750)
        param(player, 3, 0, 'Int', { literal: Number(target.slice(6)) })
        param(lookup, 3, 0, 'Guid', { link: source(player) })
      } else throw new Error(`无法定位实体：${target}`)
      return source(lookup)
    }
    function signal(topic, lua) {
      const key = `${lua ? '下发' : '监听'}:${topic}`
      const binding = bindings.get(key)
      if (!binding) throw new Error(`缺少 ${key}，请选择目标工程中含对应节点和参数引脚的参考 GIA`)
      const n = step(binding.id)
      n.generic.kind = n.concrete.kind = 22001
      if (lua) n.signalVersion = 1
      param(n, 5, 0, 'String', { literal: topic }).binding = { kind: lua ? 6 : 5, index: 1 }
      const params = schema(topic)
      if (!params) throw new Error(`请先在服务端逻辑中定义信号及参数：${topic}`)
      for (const p of binding.pins) {
        if (p.a?.kind !== (lua ? 3 : 4)) continue
        const i = p.a.index - (lua ? 1 : 3)
        if (i >= 0 && (!params[i] || graphType(params[i].type).wire !== p.type)) throw new Error(`${key} 参数 ${i + 1} 与参考图不符`)
      }
      if (!lua) params.forEach((p, i) => param(n, 4, i + 3, p.type))
      return n
    }
    let entry, eventType, dictionary, notificationField
    function participant(credential) {
      if (credential === 'PlayerSelf' && owner !== 'Level') return entity('PlayerSelf')
      const seat = logic.mirrorCenter?.players?.find(p => p.credential === credential)?.seat
      if (!seat) throw new Error('需要参局玩家：请为凭证绑定座位或在玩家图中使用 PlayerSelf')
      return entity(`Player${seat}`)
    }
    function credentialList(raw) {
      if (raw?.fromVariable || raw?.fromResult) return argument(raw, 'PlayerCredentialList').link
      if (Array.isArray(raw)) return assembleCredentials(query, raw.map(playerCredential))
      throw new Error('需要原生玩家凭证列表，例如好友凭证回调的 credentials；不能导出试玩凭证字符串')
    }
    function playerCredential(id) {
      if (typeof id !== 'string') return argument(id, 'PlayerCredential').link
      const n = query(4551)
      param(n, 3, 0, 'Entity', { link: participant(id) })
      return source(n)
    }
    function readNames(ref) {
      const read = query(50, 3903)
      warnings.add(`需配置自定义变量 ${varKey(ref)}：${nicknameMap}`)
      param(read, 3, 0, 'Entity', { link: entity(ref.entityType) })
      param(read, 3, 1, 'String', { literal: ref.name })
      nicknamePin(read, 4, 0)
      return source(read)
    }
    function keyedNames(node, ref) {
      nicknamePin(node, 3, 0, readNames(ref))
      param(node, 3, 1, 'PlayerCredential', { variant: 7, link: playerCredential(ref.key) })
    }
    function credentialAt(link, index) {
      const item = query(128, 3924)
      param(item, 3, 0, 'PlayerCredentialList', { link, variant: 11 })
      param(item, 3, 1, 'Int', { literal: index })
      param(item, 4, 0, 'PlayerCredential', { variant: 11 })
      return source(item)
    }
    function request(action) {
      const { kind, mode, eventName } = action
      if (kind === 'requestNotifications' || kind === 'sendNotification') {
        const id = notificationId(action.configId)
        if (kind === 'sendNotification') {
          const template = logic.mirrorCenter.notificationTemplates.find(t => t.id === action.configId)
          const def = logic.variables.structs.find(s => s.name === template.struct)
          const content = action.contentSource?.makeStruct ?? action.content
          const send = step(4553, null)
          const binding = bind(send, template.struct, query)
          const ref = action.contentSource
          if (notificationField && ref?.fromResult === 'contents' && ref.index !== undefined && ref.field === undefined) {
            const item = notificationField(ref)
            if (item.struct !== binding.struct) throw new Error('领取与发送的通知结构体不匹配')
            binding.pin.links.push(item.link)
            warnings.add('按下标读取通知内容前请确认收件数量足够。')
          } else {
            if (!content) throw new Error('发送通知需要固定内容、拼装结构体或同类型的通知内容项')
            binding.pin.links.push(binding.assemble(def, content, argument))
          }
          param(send, 3, 0, 'PlayerCredential', { link: playerCredential(action.to) })
          param(send, 3, 1, 'Entity', { link: participant(action.from) })
          param(send, 3, 3, 'String', { literal: eventName })
          param(send, 3, 4, 'ConfigId', { literal: id })
          return send
        }
        const n = step(4554)
        param(n, 3, 0, 'Entity', { link: participant(action.to) })
        param(n, 3, 1, 'ConfigId', { literal: id })
        param(n, 3, 2, 'String', { literal: eventName })
        return n
      }
      if (kind === 'requestMirrors' && (mode === 'random' || mode === 'range')) {
        const values = mode === 'range' ? [action.min, action.max, action.count] : [action.count]
        const n = step(mode === 'range' ? 4558 : 4557)
        values.forEach((literal, i) => param(n, 3, i, 'Int', { literal }))
        param(n, 3, values.length, 'String', { literal: eventName })
        return n
      }
      if (kind === 'requestFriendCredentials') {
        const n = step(4548)
        param(n, 3, 0, 'Entity', { link: participant(action.to) })
        param(n, 3, 1, 'String', { literal: eventName })
        return n
      }
      if (kind === 'requestPlayerNicknames' || (kind === 'requestMirrors' && mode === 'players')) {
        const n = step(kind === 'requestMirrors' ? 4559 : 4547)
        param(n, 3, 0, 'PlayerCredentialList', { link: credentialList(action.credentials) })
        param(n, 3, 1, 'String', { literal: eventName })
        return n
      }
      throw new Error(`不支持动作 ${kind}`)
    }
    function argument(raw, expected) {
      let type, link
      if (raw?.fromVariable) {
        const ref = raw.fromVariable
        if (ref.entityType !== 'Level' && ref.name === MIRROR_VARIABLE_NAME) {
          if (expected && expected !== 'Int') throw new Error(`镜像主键不能写入 ${expected}`)
          warnings.add(enableMirror)
          warnings.add(initializeMirror)
          return { type: 'Int', link: readPrimary(ref, { query, entity }) }
        }
        type = variables.get(varKey(ref))
        if (type === nicknameMap && ref.field === undefined && ref.index === undefined) {
          const result = ref.key === undefined ? nicknameMap : 'String'
          if (expected && expected !== result) throw new Error(`${result} 不能写入 ${expected}`)
          if (ref.key === undefined) return { type, link: readNames(ref) }
          const lookup = query(1158, 4232)
          keyedNames(lookup, ref)
          param(lookup, 4, 0, 'String', { variant: 5 })
          return { type: result, link: source(lookup) }
        }
        if (ref.key !== undefined || ref.field !== undefined) throw new Error('暂不支持该字典或结构体成员引用')
        const spec = graphType(type)
        warnings.add(`需配置自定义变量 ${varKey(ref)}：${type}`)
        const read = query(50, spec.get)
        param(read, 3, 0, 'Entity', { link: entity(ref.entityType) })
        param(read, 3, 1, 'String', { literal: ref.name })
        param(read, 4, 0, type, { variant: spec.index })
        link = source(read)
        if (ref.index !== undefined && type === 'PlayerCredentialList') {
          type = 'PlayerCredential'
          link = credentialAt(link, ref.index)
        } else if (ref.index !== undefined) {
          if (!type.endsWith('List')) throw new Error('按序号读取需要列表变量')
          const variant = [8, 11, 13, 7, 10, 15, 9, 22, 23, 24].indexOf(spec.wire)
          const item = query(128, [128, 129, 130, 131, 132, 133, 134, 558, 559, 2651][variant])
          param(item, 3, 0, type, { link, variant })
          param(item, 3, 1, 'Int', { literal: ref.index })
          type = type.slice(0, -4)
          param(item, 4, 0, type, { variant })
          link = source(item)
        }
      } else if (raw?.fromResult) {
        if (raw.fromResult === 'eventName' && callbacks.has(rule.event)) {
          type = 'String'
          link = source(entry, 0)
        } else if (rule.event === 'playerNicknamesReceived' && raw.fromResult === 'nicknames') {
          type = nicknameMap
          link = source(entry, 2)
        } else if (rule.event === 'mirrorReceived' && dictionary && raw.fromResult === 'count') {
          type = 'Int'
          link = dictionary(1648)
        } else if (rule.event === 'mirrorReceived' && dictionary && (raw.fromResult === 'credentials' ||
            (raw.fromResult === 'mirrors' && raw.index !== undefined && (raw.entry === undefined ? raw.field === 'key' : raw.row !== undefined && raw.field)))) {
          type = 'PlayerCredentialList'
          link = dictionary(1508)
          if (raw.index !== undefined) {
            warnings.add('按下标读取镜像使用原生字典键列表顺序，请确认结果数量足够；真机顺序未验证。')
            type = 'PlayerCredential'
            link = credentialAt(link, raw.index)
          }
          if (raw.fromResult === 'mirrors') {
            const result = dictionary(1158, link, raw)
            type = result.type
            link = result.link
          }
        } else if (notificationField && raw.fromResult === 'contents' && raw.index !== undefined && raw.field) {
          const result = notificationField(raw)
          type = result.type
          link = result.link
          warnings.add('按下标读取通知内容前请确认收件数量足够。')
        } else if (notificationField && raw.fromResult === 'count') {
          const length = query(142, 3926)
          param(length, 3, 0, 'PlayerCredentialList', { link: source(entry, 5), variant: 11 })
          type = 'Int'
          link = source(length)
        } else if (raw.fromResult === 'configId' && rule.event === 'notificationSent') {
          const ids = sentConfigs.get(rule.eventName)
          if (ids?.size !== 1) throw new Error(`通知发送结果 ${rule.eventName} 需要同一实体上唯一对应的发送配置`)
          if (expected && expected !== 'ConfigId') throw new Error(`ConfigId 不能写入 ${expected}`)
          warnings.add(`通知发送结果 ${rule.eventName} 的配置 ID 取自本图同名发送动作，请避免其他图复用该事件名。`)
          return { type: 'ConfigId', literal: notificationId([...ids][0]) }
        } else if (raw.fromResult === 'configId' && rule.event === 'notificationsReceived') {
          type = 'ConfigId'
          link = source(entry, 2)
        } else if (raw.fromResult === 'recipient' && rule.event === 'notificationsReceived') {
          type = 'Entity'
          link = source(entry, 3)
        } else if ((raw.fromResult === 'credentials' && rule.event === 'friendCredentialsReceived') ||
                   (raw.fromResult === 'senders' && rule.event === 'notificationsReceived')) {
          type = 'PlayerCredentialList'
          link = source(entry, raw.fromResult === 'senders' ? 5 : 2)
          if (raw.index !== undefined) {
            type = 'PlayerCredential'
            link = credentialAt(link, raw.index)
          }
        } else if (rule.event === 'mirrorReceived' && ['count', 'credentials', 'mirrors'].includes(raw.fromResult) && !dictionary) {
          throw new Error('读取镜像结果需要包含已绑定「镜像存档获取时」的参考 GIA')
        } else if (['status', 'success'].includes(raw.fromResult)) {
          throw new Error(`原生 ${rule.event} 返回结果枚举，尚不能转换为模拟器 ${raw.fromResult}`)
        } else throw new Error(`尚不能转换回调数据 ${rule.event}.${raw.fromResult}`)
      } else if (raw?.fromEvent) {
        type = eventType
        link = source(entry, raw.fromEvent === 'before' ? 3 : 4)
      } else if (raw?.fromSignalParam !== undefined) {
        const params = schema(rule.signalName)
        const key = raw.fromSignalParam
        const i = typeof key === 'number' ? key : params.findIndex(p => p.name === key)
        type = params[i].type
        link = source(entry, 3 + i)
      } else if (raw?.fromPlayer) {
        const credential = raw.fromPlayer.field === 'credential'
        type = credential ? 'PlayerCredential' : 'String'
        const player = query(credential ? 4551 : 767)
        param(player, 3, 0, 'Entity', { link: entity(raw.fromPlayer.entityType) })
        link = source(player)
      } else {
        const typed = raw?.type && Object.hasOwn(raw, 'value')
        const literal = typed ? raw.value : raw
        if (typed && expected && raw.type !== expected) throw new Error(`${raw.type} 不能写入 ${expected}`)
        type = expected ?? (typed ? raw.type : literalType(literal))
        if (type === 'Entity' && Number.isInteger(literal)) {
          const target = options.entityBindings?.[literal]
          if (!target) throw new Error(`请指定模拟实体 ${literal} 对应的真机实体`)
          return { type, link: entity(target) }
        }
        return { type, literal }
      }
      if (expected && type !== expected) throw new Error(`${type} 不能写入 ${expected}`)
      return { type, link }
    }
    try {
      if (rule.event === 'entityCreated') entry = step(71)
      else if (callbacks.has(rule.event)) {
        const mirror = rule.event === 'mirrorReceived', notice = rule.event === 'notificationsReceived'
        entry = step(callbacks.get(rule.event), mirror || notice ? null : undefined)
        if (notice) {
          if (!rule.struct || receivers.has(rule.struct)) throw new Error('请为每种通知结构体保留一个明确指定结构体的领取回调')
          receivers.add(rule.struct)
          notificationField = bind(entry, rule.struct, query)
        }
        if (mirror) {
          dictionary = bind(entry, activeMirrorTemplate(logic.mirrorCenter)?.name, query)
          warnings.add(dictionary ? enableMirror : '镜像存档获取时：请在目标工程核对并绑定镜像字典的结构体。')
        }
      }
      else if (rule.event === 'customVariableChanged') {
        eventType = variables.get(varKey(rule))
        const spec = graphType(eventType)
        if (!spec.change) throw new Error(`尚未确认 ${eventType} 的变量变化节点`)
        warnings.add(`需配置自定义变量 ${varKey(rule)}：${eventType}`)
        entry = step(36, spec.change)
        for (const i of [3, 4]) param(entry, 4, i, eventType, { variant: spec.index })
      } else if (!rule.event || rule.event === 'signal') entry = signal(rule.signalName, false)
      else throw new Error(`不支持事件 ${rule.event}`)
      let tail = entry, outlet = 0
      function append(next) {
        flow(tail, next, outlet)
        tail = next
        outlet = 0
      }
      function guard(type, left, right) {
        const branch = step(2)
        const equal = query(14, type === 'String' ? 14 : 16)
        const variant = type === 'String' ? 0 : 2
        param(equal, 3, 0, type, { ...left(), variant })
        param(equal, 3, 1, type, { ...right(), variant })
        param(branch, 3, 0, 'Bool', { link: source(equal) })
        append(branch)
      }
      if (eventType) guard('String', () => ({ link: source(entry, 2) }), () => ({ literal: rule.name }))
      if (callbacks.has(rule.event) && rule.event !== 'notificationsReceived') guard('String', () => ({ link: source(entry) }), () => ({ literal: rule.eventName }))
      if (PLAYER_SLOTS.includes(owner)) {
        guard('Entity', () => ({ link: source(query(73)) }), () => ({ link: entity(owner, true) }))
      }
      for (const [i, action] of rule.actions.entries()) {
        actionIndex = i
        if (action.kind === 'modifyStruct' && action.entityType !== 'Level' && action.name === MIRROR_VARIABLE_NAME) {
          warnings.add(enableMirror)
          warnings.add(initializeMirror)
          append(modifyPrimary(action, { step, query, entity, argument }))
        } else if (action.kind === 'setCustomVariable') {
          if (action.key !== undefined && variables.get(varKey(action)) === nicknameMap) {
            const update = step(948, 4178)
            keyedNames(update, action)
            param(update, 3, 2, 'String', { ...argument(action.value, 'String'), variant: 5 })
            if (action.notify !== false) warnings.add('按键更新昵称字典使用原生引用修改，不保证触发自定义变量变化事件。')
            append(update)
            continue
          }
          if (action.key !== undefined || action.row !== undefined || action.index !== undefined) throw new Error('暂不支持写入容器成员')
          if (action.entityType !== 'Level' && action.name === MIRROR_VARIABLE_NAME) {
            const write = step(22, null)
            function readMirror(raw) {
              if (!dictionary || raw.index === undefined) throw new Error('复制镜像需要已绑定的镜像回调和结果下标')
              warnings.add('复制镜像时请确认对应下标有返回记录。')
              return dictionary(1158, credentialAt(dictionary(1508), raw.index), raw)
            }
            writeMirror(write, action, { query, entity, argument, readMirror })
            warnings.add(enableMirror)
            append(write)
            continue
          }
          const write = step(22)
          const key = varKey(action)
          const arg = argument(action.value, variables.get(key) ?? action.variableType)
          const names = arg.type === nicknameMap
          if (names && !arg.link) throw new Error('昵称字典需要回调或同类型变量，不能导出试玩凭证字符串')
          const spec = names ? { set: 3827 } : graphType(arg.type)
          variables.set(key, arg.type)
          warnings.add(`需配置自定义变量 ${key}：${arg.type}`)
          write.concrete.id = spec.set
          param(write, 3, 0, 'Entity', { link: entity(action.entityType) })
          param(write, 3, 1, 'String', { literal: action.name })
          if (names) nicknamePin(write, 3, 2, arg.link)
          else param(write, 3, 2, arg.type, { ...arg, variant: spec.index })
          param(write, 3, 4, 'Bool', { literal: action.notify !== false })
          append(write)
        } else if (action.kind === 'sendClientScriptSignal') {
          const all = action.target === 'AllPlayers'
          if (all) {
            const loop = step(509, 510)
            param(loop, 3, 0, 'EntityList', { link: source(query(248)), variant: 1 })
            param(loop, 4, 0, 'Entity', { variant: 1 })
            append(loop)
          }
          const send = signal(action.signalName, true)
          param(send, 3, 0, 'Entity', { link: all ? source(tail) : entity(action.target) })
          action.params.forEach((raw, j) => {
            const arg = argument(raw, schema(action.signalName)[j].type)
            param(send, 3, j + 1, arg.type, arg)
          })
          if (all) { flow(tail, send); outlet = 1 } else append(send)
        } else append(request(action))
      }
      y += height + 1000
    } catch (error) {
      throw new Error(`规则 ${rule.id}${actionIndex < 0 ? '' : ` / 动作 ${actionIndex + 1}`}：${error.message}`)
    }
  }
  return { filename: `${name}.gia`, encoding: 'base64', mimeType: 'application/octet-stream',
    data: graph.encode(name, options.graphId).toString('base64'), warnings: [...warnings],
    selection: { entityType: owner, ruleCount: rules.length, nodeCount: graph.nodes.length } }
}
