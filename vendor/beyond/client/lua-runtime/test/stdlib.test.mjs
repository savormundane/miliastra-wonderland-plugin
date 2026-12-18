import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createRuntime } from '../src/index.js'

const pad = (value, width = 2) => String(value).padStart(width, '0')

function localDateText(seconds) {
  const date = new Date(seconds * 1000)
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} `
    + `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

function localOffsetText(seconds) {
  const offset = -new Date(seconds * 1000).getTimezoneOffset()
  const sign = offset < 0 ? '-' : '+'
  return sign + pad(Math.floor(Math.abs(offset) / 60)) + pad(Math.abs(offset) % 60)
}

function localDateFields(seconds) {
  const date = new Date(seconds * 1000)
  const start = Date.UTC(date.getFullYear(), 0, 1)
  const current = Date.UTC(date.getFullYear(), date.getMonth(), date.getDate())
  return {
    year: date.getFullYear(),
    month: date.getMonth() + 1,
    day: date.getDate(),
    hour: date.getHours(),
    minute: date.getMinutes(),
    second: date.getSeconds(),
    wday: date.getDay() + 1,
    yday: Math.floor((current - start) / 86400000) + 1,
  }
}

function mount(t, source, params = {}) {
  const runtime = createRuntime()
  t.after(() => runtime.destroy())
  const root = runtime.addRoot({ name: 'Root', kind: 'container', active: true })
  runtime.mountScript({ path: 'stdlib', control: root, params, source })
  assert.deepEqual(runtime.mountErrors, [])
  return runtime
}

test('independent previews keep their own seeded small and wide draws', (t) => {
  const source = `
    math.randomseed(42)
    function Draw() return math.random(100), math.random(1, 1 << 40) end
  `
  const a = mount(t, source), b = mount(t, source)
  for (const rt of [a, b]) {
    const script = rt.mountedScripts[0]
    assert.deepEqual([...script.invoke('Draw', [])], [52, 1077241962143])
    // The wide draw also advances the old 31-bit stream (52, 92, 70).
    assert.equal(script.invoke('Draw', [])[0], 70)
  }
})

test('random integer draws stay exact across the signed 64-bit range', (t) => {
  mount(t, `
    function OnStart()
      math.randomseed(7)
      local min, max = math.mininteger, math.maxinteger

      local upper = math.random(0, max)
      assert(math.type(upper) == 'integer' and upper >= 0 and upper <= max)
      local lower = math.random(min, -1)
      assert(math.type(lower) == 'integer' and lower >= min and lower <= -1)

      assert(math.random(min, min) == min)
      assert(math.random(max, max) == max)

      local around = math.random(-(1 << 40), 1 << 40)
      assert(math.type(around) == 'integer' and around >= -(1 << 40) and around <= (1 << 40))

      assert(not pcall(math.random, 5, 1))
      assert(not pcall(math.random, min, max))
      assert(not pcall(math.random, 1, 2, 3))
      assert(not pcall(math.random, 1.5))
    end
  `)
})

test('os.date renders local time, UTC and the official conversion set', (t) => {
  const seconds = 1704067200 // 2024-01-01 00:00:00 UTC
  const local = localDateFields(seconds)
  mount(t, `
    local seconds = 1704067200
    function OnStart()
      assert(os.date('!%Y-%m-%d %H:%M:%S', seconds) == '2024-01-01 00:00:00')
      assert(os.date('%Y-%m-%d %H:%M:%S', seconds) == script:GetParam('localText'))
      assert(os.date('%z', seconds) == script:GetParam('localOffset'))

      local localTable = os.date('*t', seconds)
      local utcTable = os.date('!*t', seconds)
      assert(localTable.year == script:GetParam('localYear'))
      assert(localTable.month == script:GetParam('localMonth'))
      assert(localTable.day == script:GetParam('localDay'))
      assert(localTable.hour == script:GetParam('localHour'))
      assert(localTable.min == script:GetParam('localMinute'))
      assert(localTable.sec == script:GetParam('localSecond'))
      assert(localTable.wday == script:GetParam('localWday'))
      assert(localTable.yday == script:GetParam('localYday'))
      assert(type(localTable.isdst) == 'boolean')
      assert(utcTable.year == 2024 and utcTable.month == 1 and utcTable.day == 1)
      assert(utcTable.hour == 0 and utcTable.min == 0 and utcTable.sec == 0)
      assert(utcTable.wday == 2 and utcTable.yday == 1 and utcTable.isdst == false)

      assert(os.date('!%a|%A|%b|%B|%e|%j|%U|%W|%V|%u|%w', seconds)
        == 'Mon|Monday|Jan|January| 1|001|00|01|01|1|1')
      assert(os.date('!%D|%F|%R|%T|%r|%c', seconds)
        == '01/01/24|2024-01-01|00:00|00:00:00|12:00:00 AM|Mon Jan  1 00:00:00 2024')
      assert(os.date('!%s|%G-%g-%V|%z', seconds) == '1704067200|2024-24-01|+0000')
      assert(os.date('!%EY|%Om', seconds) == '2024|01')
      assert(os.date('', seconds) == '')
      assert(os.date('%c', seconds) == os.date('%a %b %e %H:%M:%S %Y', seconds))
      assert(type(os.date('!%Z', seconds)) == 'string')
      assert(not pcall(os.date, '%Q', seconds))
    end
  `, {
    localText: localDateText(seconds),
    localOffset: localOffsetText(seconds),
    localYear: local.year,
    localMonth: local.month,
    localDay: local.day,
    localHour: local.hour,
    localMinute: local.minute,
    localSecond: local.second,
    localWday: local.wday,
    localYday: local.yday,
  })
})

test('os.time converts local date tables and normalizes their fields', (t) => {
  const midnight = Math.floor(new Date(2024, 0, 1, 0, 0, 0).getTime() / 1000)
  const noon = Math.floor(new Date(2024, 0, 1, 12, 0, 0).getTime() / 1000)
  mount(t, `
    function OnStart()
      assert(os.time({ year = 2024, month = 1, day = 1, hour = 0 }) == script:GetParam('midnight'))
      assert(os.time({ year = 2024, month = 1, day = 1 }) == script:GetParam('noon'))

      local value = { year = 2024, month = 13, day = 1, hour = 0 }
      local epoch = os.time(value)
      assert(value.year == 2025 and value.month == 1 and value.day == 1)
      assert(epoch == os.time({ year = 2025, month = 1, day = 1, hour = 0 }))

      local roundTrip = { year = 2024, month = 1, day = 1, hour = 0, min = 0, sec = 0 }
      local back = os.date('*t', os.time(roundTrip))
      assert(back.year == 2024 and back.month == 1 and back.day == 1)
      assert(back.hour == 0 and back.min == 0 and back.sec == 0)

      local now = os.time()
      assert(math.type(now) == 'integer' and math.abs(now - os.time()) <= 5)
      assert(not pcall(os.time, { month = 1, day = 1 }))
      assert(not pcall(os.time, { year = 2024, month = 1, day = 1.5 }))
    end
  `, { midnight, noon })
})

test('os.clock and os.difftime stay available from the WASM build', (t) => {
  mount(t, `
    function OnStart()
      assert(type(os.clock()) == 'number')
      assert(os.difftime(1704067230, 1704067200) == 30)
    end
  `)
})
