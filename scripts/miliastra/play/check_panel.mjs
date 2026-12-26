// Decode in Node. The browser receives only the serialized control tree used by this test.
import {readFileSync} from 'node:fs'
import * as lua from '../../../vendor/beyond/client/lua-runtime/src/index.js'
import * as studio from '../../../vendor/beyond/studio/play/session.js'
import {compileProject} from '../../../vendor/beyond/studio/play/compile.js'
import {studioProject} from '../../studio_gil.mjs'
import {checkPanel} from './panel.mjs'

const data = JSON.parse(readFileSync(0, 'utf8'))
const {project} = await studioProject(data.subtree)
const {root, device, canvasWidth, canvasHeight} = compileProject(project.assets?.server ?? project)
const templates = project.assets?.client ? compileProject(project.assets.client).templates : []
data.layout = JSON.parse(JSON.stringify({root, device, canvasWidth, canvasHeight, templates}))
const checks = checkPanel(data, {...lua, ...studio})
process.stdout.write(JSON.stringify({level:data.level, layout:data.layout, checks}))
