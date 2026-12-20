// Call only offline GIL methods. Never start the server or discover a live save.
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';

async function main() {
  const root = process.env.MILIASTRA_MCP;
  if (!root || !path.isAbsolute(root)) throw Error('Set MILIASTRA_MCP to the absolute path of genshin-miliastra-mcp');
  const registry = pathToFileURL(path.join(root, 'src', 'tool-registry.mjs'));
  const {toolRegistry, invokeTool} = await import(registry.href);
  const {tool, args, source, output} = JSON.parse(fs.readFileSync(0, 'utf8'));
  const defs = toolRegistry({workspace: process.cwd()}).filter(d =>
    /^scene_(add_|set_|update_prefab$|get_|list_)/.test(d.name) &&
    d.name !== 'scene_set_client_script' && d.shape.mapPath);
  if (!source) {
    if (!tool) return defs.map(d => d.name);
    const def = defs.find(d => d.name === tool);
    if (!def) throw Error('Unknown offline GIL tool');
    const {zodToJsonSchema} = createRequire(registry)('zod-to-json-schema');
    const schema = zodToJsonSchema(def.schema);
    delete schema.properties.mapPath;
    delete schema.properties.outputName;
    return {tool, description: def.description, schema};
  }
  const def = defs.find(d => d.name === tool);
  if (!def || 'mapPath' in args || 'outputName' in args) throw Error('Unsupported tool or reserved path argument');
  const input = {...args, mapPath: source};
  if (def.shape.outputName) input.outputName = 'candidate';
  const result = await invokeTool(def, input);
  const data = result.structuredContent;
  if (result.isError || !data) throw Error(JSON.stringify(data || result.content));
  if (def.shape.outputName) {
    const file = path.join(process.cwd(), 'scenes', 'saves', 'candidate.gil');
    if (data.mapPath !== file) throw Error('Tool did not return the expected copy');
    fs.copyFileSync(file, output, fs.constants.COPYFILE_EXCL);
  } else {
    fs.copyFileSync(source, output, fs.constants.COPYFILE_EXCL);
  }
  delete data.mapPath;
  if (data.source === source) delete data.source;
  return data;
}

try {
  process.stdout.write(JSON.stringify(await main()));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
