// The same game interpreter as the browser, without the renderer.
import {readFileSync} from 'node:fs'
import * as lua from '../../../vendor/beyond/client/lua-runtime/src/index.js'
import {checkCase} from './journey.mjs'

const data = JSON.parse(readFileSync(0,'utf8'))
for (const test of data.tests) checkCase(data, test, lua)
process.stdout.write(JSON.stringify({checked:data.tests.length, level:data.id.level_sha256}))
