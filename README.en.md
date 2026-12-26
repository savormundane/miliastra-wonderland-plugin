<div align="center">

<img src="assets/icon.svg" width="96" height="96" alt="">

# Miliastra Wonderland Plugin

**An AI-assisted development plugin for creators of Genshin Impact's Miliastra Wonderland** · [Getting-started site](https://savormundane.github.io/miliastra-wonderland-plugin/en/)

Language: **English** | [简体中文](README.md)

[![Latest release](https://img.shields.io/github/v/release/savormundane/miliastra-wonderland-plugin?label=release)](https://github.com/savormundane/miliastra-wonderland-plugin/releases/latest) [![npm](https://img.shields.io/npm/v/dsh-miliastra-wonderland?label=DSH%20package)](https://www.npmjs.com/package/dsh-miliastra-wonderland) [![License](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE) [![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20x64-lightgrey)](docs/installation.md#运行要求)

</div>

Miliastra Wonderland is an unofficial, open-source and free AI development plugin for creators of Genshin Impact's Miliastra Wonderland. It works in ChatGPT/Codex, Claude, DeepSeek Harness (DSH) and other clients that support Agent Plugins. Talk to the AI to look up nodes and Lua APIs, write node graphs, fix Lua errors, review GIL level files and make UI assets, then import the results into the Miliastra Wonderland editor.

> [!TIP]
> **New here?** The [getting-started site](https://savormundane.github.io/miliastra-wonderland-plugin/en/) has step-by-step installation, follow-along tutorials, a [glossary](https://savormundane.github.io/miliastra-wonderland-plugin/en/glossary.html) and a [FAQ](https://savormundane.github.io/miliastra-wonderland-plugin/en/faq.html). No programming background needed.
>
> **Made something?** To help improve the plugin and help other creators build, you are welcome to share your levels, assets and node graphs (GIL and GIA files) on the [Asset Hub](https://savormundane.github.io/miliastra-wonderland-hub/en/share.html).

[Install](#install) · [Quick start](#quick-start) · [More documentation](#more-documentation) · [Getting-started site](https://savormundane.github.io/miliastra-wonderland-plugin/en/)

## What it can do

| Skill | Tasks |
| --- | --- |
| [Miliastra Editor](skills/miliastra-editor/SKILL.md) | Look up platform rules, the client Lua API, and model, template, sound and effect resources; locate objects in a project; turn one sentence into a playable prototype; write and check UI Lua and try it in the software preview; build static scenery. |
| [Miliastra Graph Code](skills/miliastra-graph-code/SKILL.md) | Look up node signatures, ports and events; write and check server and client node graphs and composite nodes, and compile them to GIA; mount them into an existing level when needed. |
| [Miliastra GIL](skills/miliastra-gil/SKILL.md) | Inspect objects, variables and references in GIL levels and GIA resources; audit types, references and editor limits; compare two versions; wire node graphs, scripts and UI into an existing level, then review the edit plan, save a separate copy and verify it. |
| [Miliastra Assets](skills/miliastra-assets/SKILL.md) | Turn PNG or GEIMG layers into UI icons and layered pseudo-L2D animations; compare quality and control count within a control budget; preview the result and generate mountable Lua. |

| 2D: an image becomes a UI icon | 3D: whitebox shapes become a mech |
| --- | --- |
| [![The same kingfisher brooch made three ways. Left: 3350 rectangles redrawn pixel by pixel. Middle: 240 fitted shapes. Right: an asset preview of 115 text boxes drawn by the mount script. The bottom row enlarges the same part of the wing.](samples/creator-demos/png/kingfisher-comparison.png)](samples/creator-demos/png/README.md#翠鸟胸针) | [![Three 3D previews of the same original mech. Left: its 994 whitebox parts pulled apart by component. Middle: the whole mech as one element, holding a lantern halberd and a shield. Right: a close-up of the head and chest, with sloped armor made of triangular prisms and cuboids.](samples/creator-demos/mech/preview.png)](samples/creator-demos/mech/README.md) |

[From the kingfisher image to a wing-edge animation](samples/creator-demos/png/README.md#翠鸟胸针) · [Build a mech from whitebox shapes](samples/creator-demos/mech/README.md) · [Review a GIL and save a copy](samples/creator-demos/gil/README.md#审阅并另存) · [Fix Lua errors](samples/creator-demos/lua/README.md)

Linked documentation is in Chinese.

## Install

The plugin supports three protocols: **Agent Plugins, Claude and DSH**. [Protocols and clients](docs/installation.md#安装协议与客户端)

| Client | Install from a marketplace |
| --- | --- |
| ChatGPT/Codex/Claude | In "Plugins → Add marketplace", enter `savormundane/miliastra-wonderland-plugin` |
| DeepSeek Harness | In "Plugins → Add plugin", enter `dsh-miliastra-wonderland` |
| Agent Plugins | Add `savormundane/miliastra-wonderland-plugin` in a client that supports GitHub marketplaces, or import the [ZIP](https://github.com/savormundane/miliastra-wonderland-plugin/releases/latest) |

**Other ways to install.** [Local install](docs/installation.md#本地安装) · [CLI install](docs/installation.md#cli-安装)

Runs on Windows x64 and Linux x86_64 (glibc). [Linux setup](docs/installation.md#linux-和云端环境) · [Requirements](docs/installation.md#运行要求) · [Installation check](docs/installation.md#安装自检)

**Current version `1.7.1`**. [Release and downloads](https://github.com/savormundane/miliastra-wonderland-plugin/releases/tag/v1.7.1) · [Changelog](CHANGELOG.md)

## Quick start

Once the plugin is enabled, start a session that can call local tools and pick one of these three ways in.

### Use it as a reference

Ask about nodes, the Lua API or platform rules directly. No project files are needed.
Node ports, the Lua API and the bundled rule notes can be looked up offline. Some platform material is only indexed with links to the official pages, so details there require opening the original.

> I want a door to open 3 seconds after the player steps on a trap. How should I wire the node graph, and what are the common pitfalls?

### Build a prototype from scratch

Open an empty folder as the project and describe the gameplay and controls in one sentence to get a first version.

> Make Moon Chess. The computer opponent, the Damselette, and I take turns placing moons on a 3×3 night sky, and the first to line up three of their own moons wins. Each side keeps at most three moons; placing a fourth makes that side's oldest moon set. Fill the whole screen, keep score, and start a new round afterwards. Let me play it, and keep an editable project.

[Start with your own gameplay](references/workflows/staged-production.md#从一句话到可试玩的客户端原型) · [Play Moon Chess, change a rule, add it to a lobby](samples/creator-demos/moon/README.md)

### Audit, understand and edit an existing project

Open an existing project, point to the level file or source code, and say what you want to understand or change.

> On my level, reaching the finish sometimes doesn't count as clearing it. Find out what's wrong, fix it and save a separate copy for me.

## Contributing

What the plugin aims to do, and what it doesn't, is described in the [vision](VISION.md).

- Share techniques, project experience or new ideas. [Discussions](https://github.com/savormundane/miliastra-wonderland-plugin/discussions)
- For errors, unexpected results or wrong reference material, include the plugin version and steps to reproduce. [Report an issue](https://github.com/savormundane/miliastra-wonderland-plugin/issues/new/choose)
- Platform material, public samples, documentation fixes and code are all welcome. [Contributing guide](.github/CONTRIBUTING.md)
- Report security issues through the private channel. [Security policy](.github/SECURITY.md)

## More documentation

Documentation is in Chinese.

- **Getting started.** Step-by-step installation, follow-along tutorials, a glossary and a FAQ. [Getting-started site](https://savormundane.github.io/miliastra-wonderland-plugin/en/) · [FAQ](https://savormundane.github.io/miliastra-wonderland-plugin/en/faq.html)
- **User documentation.** Installation, troubleshooting, project binding, MCP and terminal tools. [Documentation index](docs/README.md)
- **How it works.** The plugin's parts, how level edits avoid damaging the original file, how far the tools can verify, and all 28 MCP tools. [How it works](docs/how-it-works.md)
- **Tutorials and samples.** Moon Chess, level review, Lua debugging and image-to-primitive conversion. [Tutorial index](samples/creator-demos/README.md)
- **Technical reference.** Platform sources, file formats, tool workflows and verification scope. [Reference index](references/README.md)

## Acknowledgements

**Node graphs and simulation**

- Thanks to Ayaya_Miliastra_Editor for laying the groundwork for the node graph toolchain. [Ayaya_Miliastra_Editor](https://github.com/AyayaXiaowang/Ayaya_Miliastra_Editor)
- Thanks to miliastra-beyond-simulator for offline simulation and interface preview. [miliastra-beyond-simulator](https://github.com/1475505/miliastra-beyond-simulator)
- Thanks to miliastra-search for organizing node IDs, ports and enums. [miliastra-search](https://github.com/klee-windtrace/miliastra-search)

**Platform material and assets**

- Thanks to Miliastra-knowledge for organizing platform material. [Miliastra-knowledge](https://github.com/1475505/Miliastra-knowledge)
- Thanks to genshin-miliastra-mcp for organizing sound, effect material and scene samples. [genshin-miliastra-mcp](https://github.com/8itlab/genshin-miliastra-mcp)
- Thanks to miliastra-2d-lua-skill for indexing interface images and sounds. [miliastra-2d-lua-skill](https://github.com/HarukaTea/miliastra-2d-lua-skill)

**File formats and generation**

- Thanks to UGC-File-Generate-Utils for sharing tools that generate GIA and GIL files from code. [UGC-File-Generate-Utils](https://github.com/luern0313/UGC-File-Generate-Utils)
- Thanks to miliastra-crazyworld-3d-modeling for its whitebox modeling method, design guides and measured sizes, and for publishing notes on whitebox element GIA fields. [miliastra-crazyworld-3d-modeling](https://github.com/FurinaWai77/miliastra-crazyworld-3d-modeling)

<details>
<summary>Past references & inspiration</summary>

**Platform material and assets**

- Thanks to 没空放肆 for sharing GEIMG primitive material and pseudo-L2D examples; the plugin imports primitives exported from GEIMG directly. [GEIMG Wiki](https://docs.lumkfs.cn/GEIMG-WIKI/)

**File formats and generation**

- Thanks to genshin-miliastra-file-format for documenting the binary format of Miliastra Wonderland export files. [genshin-miliastra-file-format](https://github.com/script-1024/genshin-miliastra-file-format)
- Thanks to miliastra-gil-toolkit for publishing how embedded scripts and node graphs are read from GIL files. [miliastra-gil-toolkit](https://github.com/azkbzxf/miliastra-gil-toolkit)
- Thanks to Miliastra-image-editor-webui for publishing how interface image-group GIA files are written. [Miliastra-image-editor-webui](https://github.com/duduk233/Miliastra-image-editor-webui)
- Thanks to qianxing-pintu-algorithm for sharing the idea of splitting rounded rectangles, capsules and polygons into basic shapes. [qianxing-pintu-algorithm](https://github.com/333zzz33364/qianxing-pintu-algorithm)
- Thanks to Miliastra-toolbox-primitive-shape for sharing how GIA files convert between classic and beyond mode. [Miliastra-toolbox-primitive-shape](https://github.com/duduk233/Miliastra-toolbox-primitive-shape)
- Thanks to XingGou for sharing research on static GIA and coordinate conversion. [XingGou](https://github.com/Crazyfourrrrrrrrrrr/XingGou)
- Thanks to Miliastra-Tools for sharing the white-box pivot approach. [Miliastra-Tools](https://github.com/Ayn1631/Miliastra-Tools)
- Thanks to miliastra-3d-model-to-gia for publishing element GIA samples exported by the editor. [miliastra-3d-model-to-gia](https://github.com/Interverse/miliastra-3d-model-to-gia)

</details>

## License

This is an unofficial, community-maintained plugin and the plugin itself is free. Its own code is licensed under GPL-3.0-only. Bundled third-party code, material and assets keep their own rights and licenses.

[License](LICENSE) · [Source list](PUBLIC_SOURCES.json) · [Third-party notices](THIRD_PARTY_NOTICES.md)
