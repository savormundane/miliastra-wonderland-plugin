import { lua, lauxlib, to_luastring as sl } from '../wasm/index.js'

// Recorded playbacks use two streams. Keep Number multiplication in the
// 31-bit LCG, and xoshiro128** with rejection sampling for larger ranges.
function randomStream() {
  let seed, words
  function fraction() {
    if (seed === undefined) return Math.random()
    seed = (1103515245 * seed + 12345) & 0x7fffffff
    return seed / 0x80000000
  }
  function initWords(word) {
    words = Array.from({ length: 4 }, () => {
      word = (word + 0x9e3779b9) >>> 0
      let t = Math.imul(word ^ (word >>> 16), 0x85ebca6b)
      t = Math.imul(t ^ (t >>> 13), 0xc2b2ae35)
      return (t ^ (t >>> 16)) >>> 0
    })
  }
  const rotl = (x, k) => (x << k) | (x >>> (32 - k))
  function next() {
    const s = words
    const result = Math.imul(rotl(s[1] * 5, 7), 9) >>> 0
    const t = s[1] << 9
    s[2] ^= s[0]
    s[3] ^= s[1]
    s[1] ^= s[2]
    s[0] ^= s[3]
    s[2] ^= t
    s[3] = rotl(s[3], 11)
    return BigInt(result)
  }
  function randomseed(L) {
    seed = (lauxlib.luaL_checknumber(L, 1) | 0) || 1
    initWords(seed)
    fraction()
    next()
    return 0
  }
  function random(L) {
    const n = lua.lua_gettop(L)
    const f = fraction()
    if (!n) {
      lua.lua_pushnumber(L, f)
      return 1
    }
    const low = n === 1 ? 1 : lua.lua_tointegerx(L, 1)
    const high = lua.lua_tointegerx(L, n)
    if (n <= 2 && typeof low === 'number' && typeof high === 'number'
      && low >= -0x80000000 && high <= 0x7fffffff && low <= high && high - low <= 0x7fffffff) {
      lua.lua_pushinteger(L, low + Math.floor(f * (high - low + 1)))
      return 1
    }
    // The former wide-range path consumed one extra draw before validation.
    if (words) next()
    else Math.random()
    if (n > 2) throw new Error("wrong number of arguments to 'random'")
    if (low === false || high === false) {
      throw new Error(`bad argument #${low === false ? 1 : n} to 'random' (number has no integer representation)`)
    }
    const span = BigInt(high) - BigInt(low) + 1n
    if (span <= 0n) throw new Error("bad argument #1 to 'random' (interval is empty)")
    if (span > 1n << 63n) throw new Error("bad argument #1 to 'random' (interval too large)")
    if (!words) initWords((Math.random() * 0x100000000) >>> 0 || 1)
    const limit = (1n << 64n) - (1n << 64n) % span
    let draw
    do { draw = (next() << 32n) | next() } while (draw >= limit)
    lua.lua_pushinteger(L, BigInt(low) + draw % span)
    return 1
  }
  return { random, randomseed }
}

// WASI has no host timezone database. Use the local calendar for os.time and
// os.date, UTC for ! formats, and UTC day arithmetic to avoid DST rounding.
const weekdays = 'Sunday Monday Tuesday Wednesday Thursday Friday Saturday'.split(' ')
const months = 'January February March April May June July August September October November December'.split(' ')
const pad = (n, width = 2, fill = '0') => String(n).padStart(width, fill)
const composites = { c: '%a %b %e %H:%M:%S %Y', D: '%m/%d/%y', F: '%Y-%m-%d', r: '%I:%M:%S %p', R: '%H:%M', T: '%H:%M:%S', x: '%m/%d/%y', X: '%H:%M:%S' }

function dayNumber(year, month, day) {
  // Date.UTC treats years 0..99 as 1900..1999.
  return new Date(0).setUTCFullYear(year, month - 1, day) / 86400000
}

function parts(date, utc) {
  const read = field => date[utc ? `getUTC${field}` : `get${field}`]()
  const year = read('FullYear'), month = read('Month') + 1, day = read('Date')
  const standardOffset = Math.max(new Date(year, 0, 1).getTimezoneOffset(), new Date(year, 6, 1).getTimezoneOffset())
  return {
    year, month, day, hour: read('Hours'), min: read('Minutes'), sec: read('Seconds'),
    wday: read('Day') + 1, yday: dayNumber(year, month, day) - dayNumber(year, 1, 1) + 1,
    isdst: !utc && date.getTimezoneOffset() < standardOffset,
  }
}

function writeDate(L, index, fields) {
  for (const [key, value] of Object.entries(fields)) {
    if (key === 'isdst') lua.lua_pushboolean(L, value)
    else lua.lua_pushinteger(L, value)
    lua.lua_setfield(L, index, sl(key))
  }
}

function formatDate(format, date, utc, p) {
  const sunday = p.wday - 1, monday = (sunday + 6) % 7
  const hour12 = p.hour % 12 || 12
  const replace = (_, spec) => {
    if (Object.hasOwn(composites, spec)) return expand(composites[spec])
    switch (spec) {
      case '%': return '%'
      case 'a': return weekdays[sunday].slice(0, 3)
      case 'A': return weekdays[sunday]
      case 'b': case 'h': return months[p.month - 1].slice(0, 3)
      case 'B': return months[p.month - 1]
      case 'C': return pad(Math.floor(p.year / 100))
      case 'd': return pad(p.day)
      case 'e': return pad(p.day, 2, ' ')
      case 'g': case 'G': case 'V': {
        // The Thursday determines the ISO week year.
        const thursday = dayNumber(p.year, p.month, p.day) + 3 - monday
        const year = new Date(thursday * 86400000).getUTCFullYear()
        if (spec === 'V') return pad(1 + Math.floor((thursday - dayNumber(year, 1, 1)) / 7))
        return spec === 'g' ? pad(year % 100) : year
      }
      case 'H': return pad(p.hour)
      case 'I': return pad(hour12)
      case 'j': return pad(p.yday, 3)
      case 'k': return pad(p.hour, 2, ' ')
      case 'l': return pad(hour12, 2, ' ')
      case 'm': return pad(p.month)
      case 'M': return pad(p.min)
      case 'n': return '\n'
      case 'p': return p.hour < 12 ? 'AM' : 'PM'
      case 'P': return p.hour < 12 ? 'am' : 'pm'
      case 's': return date.getTime() / 1000
      case 'S': return pad(p.sec)
      case 't': return '\t'
      case 'u': return monday + 1
      case 'U': return pad(Math.floor((p.yday + 6 - sunday) / 7))
      case 'w': return sunday
      case 'W': return pad(Math.floor((p.yday + 6 - monday) / 7))
      case 'y': return pad(((p.year % 100) + 100) % 100)
      case 'Y': return p.year
      case 'z': {
        const offset = utc ? 0 : -date.getTimezoneOffset()
        return (offset < 0 ? '-' : '+') + pad(Math.floor(Math.abs(offset) / 60)) + pad(Math.abs(offset) % 60)
      }
      case 'Z': {
        if (utc) return 'UTC'
        const tokens = new Intl.DateTimeFormat('en-US', { timeZoneName: 'short' }).formatToParts(date)
        return tokens.find(token => token.type === 'timeZoneName')?.value || ''
      }
      default: throw new Error(`invalid conversion specifier '%${spec}'`)
    }
  }
  const expand = text => text.replace(/%[EO]?([\s\S]|$)/g, replace)
  return expand(format)
}

function date(L) {
  let format = '%c'
  if (!lua.lua_isnoneornil(L, 1)) {
    if (!lua.lua_isstring(L, 1)) throw new Error("bad argument #1 to 'date' (string expected)")
    format = lua.lua_tostring(L, 1)
  }
  const seconds = lua.lua_isnoneornil(L, 2) ? Math.floor(Date.now() / 1000) : lua.lua_tointegerx(L, 2)
  if (seconds === false) throw new Error("bad argument #2 to 'date' (number has no integer representation)")
  const when = new Date(Number(seconds) * 1000)
  if (Number.isNaN(when.getTime())) throw new Error('date result cannot be represented in this installation')
  const utc = format.startsWith('!')
  if (utc) format = format.slice(1)
  const fields = parts(when, utc)
  if (format === '*t') {
    lua.lua_createtable(L, 0, 9)
    writeDate(L, -2, fields)
  } else lua.lua_pushstring(L, sl(formatDate(format, when, utc, fields)))
  return 1
}

function time(L) {
  if (lua.lua_isnoneornil(L, 1)) {
    lua.lua_pushinteger(L, Math.floor(Date.now() / 1000))
    return 1
  }
  if (lua.lua_type(L, 1) !== lua.LUA_TTABLE) throw new Error("bad argument #1 to 'time' (table expected)")
  function field(key, fallback) {
    lua.lua_getfield(L, 1, sl(key))
    const missing = lua.lua_isnil(L, -1)
    const value = lua.lua_tointegerx(L, -1)
    lua.lua_pop(L, 1)
    if (missing && fallback !== undefined) return fallback
    if (missing) throw new Error(`field '${key}' missing in date table`)
    if (value === false) throw new Error(`field '${key}' is not an integer`)
    if (Math.abs(Number(value)) > 0x3fffffff) throw new Error(`field '${key}' is out-of-bound`)
    return Number(value)
  }
  const when = new Date(0)
  when.setFullYear(field('year'), field('month') - 1, field('day'))
  when.setHours(field('hour', 12), field('min', 0), field('sec', 0), 0)
  if (Number.isNaN(when.getTime())) throw new Error('time result cannot be represented in this installation')
  writeDate(L, 1, parts(when, false))
  lua.lua_pushinteger(L, when.getTime() / 1000)
  return 1
}

export function installStandardLibrary(L) {
  // Scripts in one runtime share the stream. Independent previews and players
  // must not consume each other's random draws or inherit old session seeds.
  L.vm.random ??= randomStream()
  for (const [name, functions] of [['math', L.vm.random], ['os', { date, time }]]) {
    lua.lua_getglobal(L, sl(name))
    for (const [key, fn] of Object.entries(functions)) {
      lua.lua_pushcfunction(L, fn)
      lua.lua_setfield(L, -2, sl(key))
    }
    lua.lua_pop(L, 1)
  }
}
