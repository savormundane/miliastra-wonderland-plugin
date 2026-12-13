Build Genshin Impact Miliastra Wonderland levels in DeepSeek Harness: look up nodes and Lua APIs, inspect level files, and create graphs and assets.

## Try a node lookup

Enable the plugin and send this request in a session that can run local tools.

> Use Miliastra Wonderland to find the server-side Create Entity node. List its inputs and outputs, with the version they apply to.

Look for a `nodes_lookup` call that lists Target GUID as an input and Flow out as an output. You can query the bundled reference data right away. Select and authorize your project directory when a task needs to read or write files.

## Work with your project

- **Edit a level.** Select a GIL and an object. Review the current value, references and proposed changes, then save a separate copy and inspect what was read back.
- **Build a graph.** Supply Graph Code, check its ports and arguments, and compile a standalone GIA. To mount it in an existing level, review a level edit plan.
- **Work on a UI.** Select a Lua file or a named script in a GIL, find the failing line and check the fix against the API catalogue. To make an icon or animation, supply an image and a control budget and preview the output of the mountable script.

## Local tools

In a DSH session with slash commands, enter `/miliastra-check` to run the plugin's installation check. It works without a model call and can diagnose an MCP startup failure.

The full toolset targets Windows x64. Setting up dependencies for the first time may require a network connection. [Supported versions and requirements](https://github.com/savormundane/miliastra-wonderland-plugin/blob/main/docs/installation.md#运行要求) · [Installation checks](https://github.com/savormundane/miliastra-wonderland-plugin/blob/main/docs/installation.md#安装自检) · [Creator tutorials](https://github.com/savormundane/miliastra-wonderland-plugin/tree/main/samples/creator-demos)
