"""Build the GitHub Pages site into the given directory: python -B site/build.py _site

Pages are written here in one place; images are copied from the plugin's own assets and samples.
"""
import json, html, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1])
BASE = 'https://savormundane.github.io/miliastra-wonderland-plugin/'
GH = 'https://github.com/savormundane/miliastra-wonderland-plugin'
BLOB = GH + '/blob/main/'
NPM = 'https://www.npmjs.com/package/dsh-miliastra-wonderland'
# Google Search Console 验证码（meta 标签 content 的值）；留空则不输出。
GOOGLE_SITE_VERIFICATION = 'hsC_CDnnFEdUbAC4tRTvli8yMLtsVorJyDsXQHVncFA'
# Bing Webmaster Tools 验证码（msvalidate.01 的 content 值）；留空则不输出。
BING_SITE_VERIFICATION = '845B43DC7F872A64A17A115576893AFC'
CSS = r'''
:root{color-scheme:light dark;--navy:#181D46;--night:linear-gradient(135deg,#102C5A 0%,#181D46 46%,#381F56 100%);--teal:#2CE0C2;--gold:#FFC341;--bg:light-dark(#ffffff,#0f1530);--ink:light-dark(#181D46,#eceef8);--mut:light-dark(#4f5478,#aab0cf);--line:light-dark(#e1e4f0,#2b3360);--soft:light-dark(#f4f5fb,#19203f)}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.75 -apple-system,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif;overflow-x:clip}
a{color:inherit;text-decoration-color:var(--teal);text-decoration-thickness:2px;text-underline-offset:3px}
a:hover{color:light-dark(#00806F,var(--teal))}
a:focus-visible,button:focus-visible{outline:3px solid var(--teal);outline-offset:2px}
.w{max-width:1100px;margin:0 auto;padding:0 20px}
.nav{background:var(--navy);color:#fff;border-bottom:1px solid #2b3360}
.nav .w{display:flex;flex-wrap:wrap;gap:6px 22px;align-items:center;min-height:60px;padding-block:8px}
.nav a{text-decoration:none;font-size:15px}.nav .brand{display:flex;gap:10px;align-items:center;font-weight:700;font-size:17px;margin-right:auto}
.nav img{width:30px;height:30px}
.hero{background:var(--night);color:#fff;padding:36px 0 52px}
.hero .w{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);gap:40px;align-items:center}
.hero h1{font-size:clamp(32px,5vw,50px);line-height:1.12;margin:0 0 16px}
.hero p{color:#d9dcf0;margin:0 0 22px;max-width:36em}
.hero img{width:100%;height:auto;border-radius:14px;display:block;border:1px solid #3a3f73}
.btns{display:flex;flex-wrap:wrap;gap:12px}
.btn{display:inline-flex;align-items:center;min-height:46px;padding:0 20px;border-radius:10px;background:var(--gold);color:var(--navy);font-weight:700;text-decoration:none}
.btn.ghost{background:transparent;color:#fff;border:1.5px solid var(--teal)}
.btn:hover{color:var(--navy);filter:brightness(1.05)}.btn.ghost:hover{color:#fff;background:rgba(44,224,194,.12)}
.page{padding:40px 0 64px}
.page h1{font-size:clamp(28px,4.4vw,42px);line-height:1.15;margin:0 0 14px}
.lead{font-size:18px;color:var(--mut);max-width:42em;margin:0 0 24px}
h2{font-size:26px;line-height:1.25;margin:48px 0 14px}
h3{font-size:19px;margin:28px 0 8px}
section+section{border-top:1px solid var(--line)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:16px}
.card{display:block;padding:20px;border-radius:12px;background:var(--soft);text-decoration:none;border:1px solid var(--line)}
.card b{display:block;font-size:18px;margin-bottom:6px}.card span{color:var(--mut);font-size:15px;line-height:1.6;display:block}
.card:hover{border-color:var(--gold)}
blockquote{margin:16px 0;padding:14px 18px;background:var(--soft);border-left:4px solid var(--teal);border-radius:0 10px 10px 0}
code{font-family:ui-monospace,Consolas,monospace;font-size:.9em;background:var(--soft);padding:1px 5px;border-radius:5px;overflow-wrap:anywhere}
pre{background:var(--navy);color:#eceef8;padding:16px;border-radius:10px;overflow-x:auto;font-size:14px;line-height:1.6}
pre code{background:none;padding:0;color:inherit}
table{border-collapse:collapse;width:100%;font-size:15px;margin:12px 0}
th,td{border-bottom:1px solid var(--line);padding:10px 8px;text-align:left;vertical-align:top}
th{color:var(--mut);font-weight:600}
.scroll{overflow-x:auto}
ol li,ul li{margin:6px 0}
figure{margin:20px 0}figure img{max-width:100%;height:auto;border-radius:10px;border:1px solid var(--line)}figcaption{font-size:14px;color:var(--mut);margin-top:6px}
.faq dt{font-weight:700;font-size:18px;margin-top:26px}.faq dd{margin:6px 0 0}
.more{margin-top:28px;padding:18px 20px;border-radius:12px;border:1px solid var(--line)}
.crumbs{font-size:14px;color:var(--mut);margin-bottom:12px}.crumbs a{color:var(--mut)}
footer{background:var(--navy);color:#c4c8e3;font-size:14px;padding:28px 0}
footer .w{display:flex;flex-wrap:wrap;gap:10px 24px}footer a{color:#fff}
@media(max-width:800px){.hero .w{grid-template-columns:minmax(0,1fr)}.nav .w a:not(.brand){font-size:14px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
'''
NAV = [('', '首页'), ('ai.html', 'AI 制作'), ('tutorials/', '教程'), ('dsh.html', 'DSH 安装'), ('faq.html', '常见问题')]

def page(path, title, desc, body, *, h1=None, crumbs=None, ld=None, search=None, hero=None):
    depth = path.count('/')
    up = '../' * depth
    canon = BASE + (path[:-10] if path.endswith('index.html') else path)
    nav = ''.join(f'<a href="{up}{href}">{label}</a>' for href, label in NAV[1:])
    crumb = ''
    if crumbs:
        crumb = '<nav class="crumbs" aria-label="位置">' + ' / '.join(f'<a href="{up}{h}">{l}</a>' for h, l in crumbs) + '</nav>'
    ld = list(ld or [])
    if crumbs:
        trail = [(BASE + h, l) for h, l in crumbs] + [(canon, h1 or title)]
        ld.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": url} for i, (url, name) in enumerate(trail, 1)]})
    lds = ''.join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    verify = f'\n<meta name="google-site-verification" content="{html.escape(GOOGLE_SITE_VERIFICATION)}">' if GOOGLE_SITE_VERIFICATION and not depth and path == 'index.html' else ''
    if BING_SITE_VERIFICATION and not depth and path == 'index.html':
        verify += f'\n<meta name="msvalidate.01" content="{html.escape(BING_SITE_VERIFICATION)}">'
    main = hero if hero else f'<main class="page"><div class="w">{crumb}<h1>{h1 or title}</h1>{body}</div></main>'
    if hero: main = hero + f'<main class="page"><div class="w">{body}</div></main>'
    doc = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{canon}">
<meta property="og:type" content="website"><meta property="og:title" content="{html.escape(title)}"><meta property="og:description" content="{html.escape(desc)}"><meta property="og:url" content="{canon}"><meta property="og:image" content="{BASE}img/social.png"><meta property="og:locale" content="zh_CN">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="1200"><meta property="og:image:alt" content="千星奇域开发插件的金色四角星和青绿色飘带">
<meta name="theme-color" content="#181D46">{verify}
<link rel="icon" href="{up}img/icon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{up}style.css">{lds}
</head><body>
<header class="nav"><div class="w"><a class="brand" href="{up}"><img src="{up}img/icon.svg" alt="" width="30" height="30">千星奇域开发插件</a>{nav}<a href="{GH}">GitHub</a></div></header>
{main}
<footer><div class="w"><span>千星奇域开发插件（Miliastra Wonderland）是开源的非官方插件，采用 GPL-3.0 许可。</span><a href="{GH}">GitHub 仓库</a><a href="{GH}/releases/latest">下载与版本</a><a href="{GH}/issues/new/choose">反馈问题</a></div></footer>
</body></html>
'''
    out = OUT / path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding='utf-8')
    return canon

def q(t): return f'<blockquote>{t}</blockquote>'
urls = []

# ---------- index ----------
hero = f'''<div class="hero"><div class="w"><div>
<h1>用 AI 制作和开发原神「千星奇域」关卡</h1>
<p>千星奇域开发插件（Miliastra Wonderland）是面向千星奇域创作者的开源 AI 开发插件，可在 ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH）中使用。用中文和 AI 对话，就能查节点和 Lua API、写节点图、排查 Lua 报错、审阅关卡 GIL、制作界面素材，再把做好的文件导入千星奇域编辑器。</p>
<div class="btns"><a class="btn" href="#安装">安装插件</a><a class="btn ghost" href="ai.html">AI 制作流程</a><a class="btn ghost" href="tutorials/">看教程</a><a class="btn ghost" href="{GH}">GitHub</a></div>
</div><figure style="margin:0"><img src="img/tic-tac-toe.png" width="1600" height="900" alt="用插件做出的同屏双人井字棋：X 在第一行获胜，棋盘下方有「再来一局」按钮。"><figcaption style="color:#b9c6d8">一句话做出的井字棋，来自插件的软件回放截图。</figcaption></figure>
</div></div>'''
body = f'''
<section><h2 id="能做什么">能做什么</h2>
<p>第一次用 AI 做千星奇域关卡，可以先看<a href="ai.html">千星奇域 AI 制作与开发的完整流程</a>。</p>
<div class="grid">
<a class="card" href="tutorials/node-graph.html"><b>写节点图</b><span>查节点端口和事件，检查节点图或复合节点，把 Graph Code 源码编译成可导入的 GIA。</span></a>
<a class="card" href="tutorials/lua-errors.html"><b>排查 Lua 报错</b><span>指出出错的行号和原因，核对 Lua API 参数类型，改好后再检查一遍。</span></a>
<a class="card" href="tutorials/gil-review.html"><b>审阅并另存关卡</b><span>查看 GIL 里对象的原值和引用，先出修改计划，确认后另存副本并核对差异。</span></a>
<a class="card" href="tutorials/png-assets.html"><b>制作界面素材</b><span>按控件预算把 PNG 做成界面图标或分层动画，预览效果，生成可挂载的 Lua。</span></a>
<a class="card" href="tutorials/tic-tac-toe.html"><b>从一句话做原型</b><span>说清玩法和操作，做出可试玩的第一版，再接着改规则或接进已有关卡。</span></a>
<a class="card" href="faq.html#知识库"><b>当知识库用</b><span>直接问节点、Lua API 或平台规则，节点端口和 Lua API 可以离线查。</span></a>
</div></section>
<section><h2 id="安装">安装</h2>
<div class="scroll"><table><thead><tr><th>客户端</th><th>怎么装</th></tr></thead><tbody>
<tr><td>ChatGPT/Codex、Claude</td><td>在「插件 → 添加市场」输入 <code>savormundane/miliastra-wonderland-plugin</code>，再安装 Miliastra Wonderland</td></tr>
<tr><td>DeepSeek Harness（DSH）</td><td>在「插件 → 添加插件」输入 <code>dsh-miliastra-wonderland</code>，装好后点「立即启用」。<a href="dsh.html">DSH 千星奇域插件安装步骤</a></td></tr>
<tr><td>其他 Agent Plugins 客户端</td><td>在支持 GitHub 市场的客户端添加 <code>savormundane/miliastra-wonderland-plugin</code></td></tr>
</tbody></table></div>
<p>完整的本地工具需要 Windows x64。也可以用命令行或下载 ZIP 本地安装。 <a href="{BLOB}docs/installation.md">安装指南</a> · <a href="{BLOB}docs/installation.md#运行要求">运行要求</a> · <a href="{BLOB}docs/troubleshooting.md">常见问题与报错</a></p>
</section>
<section><h2 id="怎么开始">三种开始方式</h2>
<h3>当知识库用</h3><p>不用准备工程文件，直接问。</p>
{q('千星奇域的服务端「创建实体」节点怎么用？请列出输入和输出端口，注明适用版本和资料来源。')}
<h3>从零做原型</h3><p>打开一个空文件夹作为工程，说清玩法和操作。</p>
{q('做一个两个人在同一屏幕轮流下的井字棋。三子连线获胜，下满可平局，结束后能再来一局。给我试玩，并保留可编辑的工程。')}
<h3>看懂和修改已有项目</h3><p>打开已有工程，告诉助手你想弄清楚什么、打算改什么。</p>
{q('先只读检查这份 GIL，说明入口机关和节点图、脚本的关系，再为把入口机关的等待值改为 12 准备修改计划，等我确认后另存并核对差异。')}
</section>
<section><h2>常见问题</h2>
<p>会不会改坏关卡、支不支持 Mac、要不要联网、是不是官方插件……都在<a href="faq.html">常见问题</a>里。</p></section>
'''
ld_app = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "千星奇域开发插件",
          "alternateName": ["千星奇域插件", "Miliastra Wonderland", "dsh-miliastra-wonderland"],
          "description": "面向原神「千星奇域」创作者的开源 AI 开发插件，可在 ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH）中使用：查节点和 Lua API、写节点图、排查 Lua 报错、审阅关卡 GIL、制作界面素材。",
          "applicationCategory": "DeveloperApplication", "operatingSystem": "Windows x64",
          "license": "https://www.gnu.org/licenses/gpl-3.0.html", "isAccessibleForFree": True,
          "offers": {"@type": "Offer", "price": "0", "priceCurrency": "CNY"},
          "url": BASE, "codeRepository": GH, "downloadUrl": GH + "/releases/latest", "inLanguage": "zh-CN",
          "sameAs": [GH, NPM]}
ld_site = {"@context": "https://schema.org", "@type": "WebSite", "name": "千星奇域插件",
           "alternateName": ["千星奇域开发插件", "Miliastra Wonderland"], "url": BASE, "inLanguage": "zh-CN"}
urls.append(page('index.html', '千星奇域插件：用 AI 制作和开发原神千星奇域关卡',
    '千星奇域插件（千星奇域开发插件）是开源的 AI 开发工具，可在 ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH）中使用：用中文让 AI 制作关卡原型、写节点图、排查 Lua 报错、审阅关卡 GIL、制作界面素材。',
    body, hero=hero, ld=[ld_site, ld_app]))

# ---------- FAQ ----------
faqs = [
 ('ai', '能用 AI 开发千星奇域关卡吗？要先会写代码吗？', '可以。插件让 AI 助手调用本机工具查节点、写 Lua、编译节点图、检查和另存关卡。用中文说清玩法或要改的地方就能开始，代码由助手来写。导入编辑器、在游戏里试玩和最后的取舍仍由你来做。', [('ai.html', 'AI 制作与开发流程')]),
 ('客户端', '支持哪些 AI 客户端？', 'ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH），以及支持 Agent Plugins 的其他客户端。Claude 网页对话只能读 Skill 说明，要调用本地工具需在 Cowork 或 Claude Code 里使用。', [(BLOB + 'docs/installation.md', '安装指南')]),
 ('dsh', 'DSH 怎么安装千星奇域插件？', '在 DeepSeek Harness 的「插件 → 添加插件」中输入 dsh-miliastra-wonderland，安装后点「立即启用」。DSH 0.3 需要插件 1.4.5 或更新版本。', [('dsh.html', 'DSH 安装与使用')]),
 ('节点图', '能用 AI 写千星奇域节点图吗？', '能。助手可以查节点端口和事件，检查节点图或复合节点，再把 Graph Code 源码编译成可导入的 GIA。要挂到已有关卡上时，会先给出修改计划等你确认。', [('tutorials/node-graph.html', '用 AI 写节点图')]),
 ('lua', '千星奇域 Lua 报错怎么查？', '把脚本或关卡交给助手，它会指出出错的行号和原因，检查 API 参数类型，改好后再检查一遍。', [('tutorials/lua-errors.html', '排查 Lua 报错')]),
 ('安全', '会不会改坏我的关卡？', '改 GIL 前，助手先给出修改计划和预计差异，你确认后才另存为新文件，原文件保持不变。另存后会核对 SHA-256 和前后差异。导入编辑器前，仍建议自己再看一遍。', [('tutorials/gil-review.html', '审阅并另存 GIL')]),
 ('mac', '支持 Mac 吗？需要联网吗？', '完整的本地工具只支持 Windows x64。在 macOS 或 Linux 上只能读 Skill 里的资料。首次启动准备依赖时可能需要联网，之后查询随包资料可以离线进行。', [(BLOB + 'docs/installation.md#运行要求', '运行要求')]),
 ('mcp', '能接入其他 MCP 客户端吗？', '能。插件自带本地 stdio MCP 服务，支持本地 MCP 的客户端都可以手动接入。', [(BLOB + 'docs/mcp.md', '本地 MCP 服务')]),
 ('知识库', '不建工程，能直接问节点和 Lua API 吗？', '能。节点端口、Lua API 和随包的规则要点可以直接问，也能离线查。部分平台资料只收录了索引和官方链接，细节需要点开原文查看。', [('#', '')]),
 ('官方', '是官方插件吗？收费吗？', '不是官方插件。插件本身开源（GPL-3.0），不收费。所用的 AI 客户端按各自的方式计费。', []),
]
def links(ls): 
    ls = [l for l in ls if l[1]]
    return (' <a href="' + ls[0][0] + '">' + ls[0][1] + '</a>') if ls else ''
body = '<p class="lead">关于千星奇域开发插件最常被问到的问题。没找到答案的话，可以在 GitHub 上<a href="' + GH + '/discussions">交流与建议</a>。</p><dl class="faq">' + ''.join(
    f'<dt id="{i}">{qq}</dt><dd>{html.escape(a)}{links(l)}</dd>' for i, qq, a, l in faqs) + '</dl>'
ld_faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": qq, "acceptedAnswer": {"@type": "Answer", "text": a}} for _, qq, a, _ in faqs]}
urls.append(page('faq.html', '常见问题：千星奇域 AI 开发插件', '千星奇域开发插件常见问题：能不能用 AI 开发千星奇域关卡、支持哪些 AI 客户端、DSH 怎么安装、能否写节点图、Lua 报错怎么查、会不会改坏关卡。', body, h1='常见问题', ld=[ld_faq], crumbs=[('', '首页')]))


# ---------- AI 制作与开发 ----------
body = f'''<p class="lead">千星奇域插件让 ChatGPT/Codex、Claude 或 DeepSeek Harness（DSH）里的 AI 助手调用你电脑上的本地工具：查节点和 Lua API、写节点图、写和检查 Lua、审阅并另存关卡、制作界面素材。你用中文说清想做什么，代码由助手来写和检查。</p>
<h2 id="分工">AI 做什么，你做什么</h2>
<div class="grid">
<div class="card"><b>AI 助手负责</b><span>查真实的节点端口、事件和 Lua API；写 Graph Code 并编译成 GIA；写 Lua 并按报错修好；先出关卡修改计划，确认后另存副本并核对差异；按控件预算把 PNG 做成界面素材；不开编辑器先生成预览画面。</span></div>
<div class="card"><b>你负责</b><span>说清玩法、操作和要改的地方；审阅并确认修改计划；把做好的 GIL 或 GIA 导入千星奇域编辑器，在游戏里试玩，决定留什么、改什么。</span></div>
</div>
<h2 id="流程">从一句话到可导入的关卡</h2>
<ol>
<li><b>安装插件。</b>ChatGPT/Codex、Claude 从 GitHub 市场安装，DSH 按 npm 包名安装。完整的本地工具需要 Windows x64。 <a href="./#安装">安装方法</a> · <a href="dsh.html">DSH 千星奇域插件</a></li>
<li><b>打开工程目录。</b>从零做原型就打开一个空文件夹；改已有关卡就打开放着 GIL 的工程，并在会话里授权这个目录。</li>
<li><b>用一句话说清玩法。</b>写明谁来玩、怎么操作、什么时候算赢、结束后怎么办。</li>
</ol>
{q('帮我做一个同屏双人井字棋。X 先手，两个人用鼠标轮流落子。三子连线获胜，下满还没连线就平局。我要能再来一局，也要能接着改规则。')}
<ol start="4">
<li><b>让助手生成并检查。</b>节点图先检查端口和参数再编译；Lua 先查语法再核对 API 参数；改 GIL 前先给出修改计划，确认后另存新文件，原文件不动。</li>
<li><b>导入编辑器试玩。</b>把生成的 GIL 或 GIA 导入千星奇域编辑器，在游戏里走一遍。游戏内显示和真机帧率需要你自己确认。</li>
</ol>
<figure><img src="img/tic-tac-toe.png" width="1600" height="900" alt="用插件做出的同屏双人井字棋：X 在第一行获胜，棋盘下方有「再来一局」按钮。" loading="lazy"><figcaption>上面那句话做出的井字棋，来自插件的软件回放截图。 <a href="tutorials/tic-tac-toe.html">完整教程</a></figcaption></figure>
<h2 id="例子">能用 AI 做的几类事</h2>
<div class="grid">''' + ''.join(f'<a class="card" href="tutorials/{f}"><b>{t}</b><span>{d}</span></a>' for f, t, d in [
 ('tic-tac-toe.html', '做玩法原型', '一句话做出可试玩的第一版，再改规则、接进已有大厅。'),
 ('node-graph.html', '写节点图', '查节点签名，写 Graph Code，检查端口后编译成 GIA。'),
 ('lua-errors.html', '排查 Lua 报错', '找到出错行号，核对 API 参数类型，修好后复检。'),
 ('gil-review.html', '修改已有关卡', '只读定位对象，确认修改计划后另存副本并核对差异。'),
 ('png-assets.html', '制作界面素材', '按控件预算把 PNG 做成图标或动画，生成可挂载的 Lua。'),
]) + f'''</div>
<h2 id="限制">开始前要知道的</h2>
<ul>
<li>完整的本地工具只支持 Windows x64。在 macOS 或 Linux 上只能读 Skill 里的资料。</li>
<li>这是开源的非官方插件（GPL-3.0），插件本身不收费；所用的 AI 客户端按各自的方式计费。</li>
<li>插件不会直接改写你的原关卡文件，但导入编辑器前仍建议自己再看一遍。</li>
</ul>
<p>更多问题见<a href="faq.html">常见问题</a>。</p>'''
urls.append(page('ai.html', '千星奇域 AI 制作与开发：用 AI 做原神千星奇域关卡的完整流程',
    '用千星奇域插件让 AI 制作和开发原神千星奇域关卡：AI 助手查节点和 Lua API、写节点图、修 Lua 报错、审阅并另存 GIL，你负责说清玩法、确认修改和在编辑器里试玩。',
    body, h1='用 AI 制作和开发千星奇域关卡', crumbs=[('', '首页')]))

# ---------- DSH ----------
body = f'''<p class="lead">DeepSeek Harness（DSH）用户可以直接按 npm 包名安装千星奇域开发插件，在对话里查节点和 Lua API、检查关卡文件、制作节点图和图元素材。</p>
<h2>安装</h2>
<ol><li>打开 DeepSeek Harness 的「插件 → 添加插件」。</li>
<li>在「包名或地址」里输入 <code>dsh-miliastra-wonderland</code>。</li>
<li>装好后点「立即启用」。</li></ol>
<p>DSH 0.3 需要插件 1.4.5 或更新版本。以前用 GitHub 地址装过的，先卸载旧条目，再按包名重新安装。 <a href="https://www.npmjs.com/package/dsh-miliastra-wonderland">npm 包页</a></p>
<h2>运行要求</h2>
<ul><li>完整的本地工具需要 Windows x64。</li><li>Node.js 24.9 或以上，并满足所用 DSH 版本自己的 Node.js 要求。</li><li>插件会自动准备 Python，也可以用你已有的 Python 环境；第一次准备依赖可能需要联网。</li></ul>
<p><a href="{BLOB}docs/installation.md#运行要求">完整运行要求</a></p>
<h2>处理自己的项目</h2>
<p>问节点、Lua API 这类随包资料可以直接问；要检查或生成文件时，先在会话里选择并授权工程目录。</p>
<ul><li><b>改关卡。</b>提供 GIL 和要改的对象，先看原值、引用和预计差异，确认后另存副本。 <a href="tutorials/gil-review.html">教程</a></li>
<li><b>做节点图。</b>提供 Graph Code 源码，检查端口与参数，再编译出独立的 GIA。 <a href="tutorials/node-graph.html">教程</a></li>
<li><b>调界面。</b>指出 Lua 文件或 GIL 里的脚本名，按报错行和 API 说明改好后复检；也可以从 PNG 和控件预算做出图标或分层动画。 <a href="tutorials/lua-errors.html">Lua 教程</a> · <a href="tutorials/png-assets.html">素材教程</a></li></ul>
<h2>装好了却用不了</h2>
<p>在支持斜杠命令的 DSH 对话框里输入 <code>/miliastra-check</code>，可以直接看到本地运行检查的结果，MCP 启动失败时也能用。提示插件与当前版本不兼容时，先在插件详情里看已安装的版本：插件 1.4.4 及更早版本无法在 DSH 0.3 加载。 <a href="{BLOB}docs/troubleshooting.md">常见问题与报错</a></p>
'''
dsh_faqs = [
 ('dsh-版本', '千星奇域插件支持哪些 DSH 版本？', '插件声明支持 DSH 0.2.2-rc.5 及以上、0.4 以下的版本。每次提交都会在 DSH 0.2.2-rc.5、0.2.3-alpha.2 和 0.3.0-rc.1 上实际安装并加载测试。DSH 0.3 需要插件 1.4.5 或更新版本。'),
 ('dsh-包名', 'DSH 千星奇域插件的 npm 包名是什么？', 'dsh-miliastra-wonderland。在 DeepSeek Harness 里按这个包名安装即可，不需要填 GitHub 地址。'),
 ('dsh-更新', '在 DSH 里怎么更新千星奇域插件？', '在支持更新的 DSH 版本里打开插件详情，检查并安装新版。以前用 GitHub 地址安装的，先卸载旧条目，再按 npm 包名重新安装并启用。'),
 ('dsh-区别', '在 DSH 里用和在 ChatGPT/Codex、Claude 里用有什么不同？', '能做的事一样，都是同一套 Skill 和本地工具。区别在安装方式：DSH 按 npm 包名安装，其他客户端从 GitHub 市场安装。DSH 还能在对话框里输入 /miliastra-check 直接查看安装自检。'),
]
body += '<h2 id="dsh-常见问题">DSH 常见问题</h2><dl class="faq">' + ''.join(
    f'<dt id="{i}">{qq}</dt><dd>{html.escape(a)}</dd>' for i, qq, a in dsh_faqs) + '</dl>'
body += '<p>想先了解 AI 能帮你做到哪一步，看<a href="ai.html">千星奇域 AI 制作与开发</a>。</p>'
ld_dsh = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": qq, "acceptedAnswer": {"@type": "Answer", "text": a}} for _, qq, a in dsh_faqs]}
urls.append(page('dsh.html', 'DSH 千星奇域插件：在 DeepSeek Harness 中安装原神千星奇域开发插件', 'DSH 千星奇域插件安装和使用：在 DeepSeek Harness 中输入 npm 包名 dsh-miliastra-wonderland 并启用，然后用中文查节点、写节点图、排查 Lua、审阅关卡。附支持的 DSH 版本和更新方法。', body, h1='在 DeepSeek Harness（DSH）中使用千星奇域插件', ld=[ld_dsh], crumbs=[('', '首页')]))

# ---------- tutorials ----------
TUT = [
 ('tic-tac-toe.html', '从一句话做出千星奇域井字棋', '一句话做出可试玩的同屏双人井字棋，接着改先手、再接进已有大厅关卡。'),
 ('node-graph.html', '用 AI 写千星奇域节点图', '从玩法流程到 Graph Code 源码，查节点签名、检查端口，再编译成可导入的 GIA。'),
 ('lua-errors.html', '千星奇域 Lua 报错排查', '找到语法错误的行号，核对 Lua API 参数类型，修好后再检查一遍。'),
 ('gil-review.html', '审阅并另存千星奇域关卡 GIL', '只读查找关卡对象，生成修改计划，确认后另存副本并核对前后差异。'),
 ('png-assets.html', '把 PNG 做成千星奇域界面素材', '按控件预算把图片做成界面图标或翼缘动画，预览后生成可挂载的 Lua。'),
]
body = '<p class="lead">每篇都给了可以直接发给 AI 的请求和应该看到的结果。开始前先<a href="../#安装">安装插件</a>；做关卡或素材时，把样例文件复制到已授权的工程目录，并准备一个单独的输出目录。</p><div class="grid">' + ''.join(
    f'<a class="card" href="{f}"><b>{t}</b><span>{d}</span></a>' for f, t, d in TUT) + f'''</div>
<div class="more">不知道从哪篇开始，先看<a href="../ai.html">千星奇域 AI 制作与开发</a>。完整的教程、样例文件和终端复现命令都在 GitHub 上的<a href="{BLOB}samples/creator-demos/README.md">创作者教程</a>。</div>'''
urls.append(page('tutorials/index.html', '千星奇域开发教程：用 AI 做关卡、节点图和 Lua', '千星奇域开发插件教程：从一句话做井字棋、用 AI 写节点图、排查 Lua 报错、审阅并另存关卡 GIL、把 PNG 做成界面素材。', body, h1='千星奇域开发教程', crumbs=[('', '首页')]))

def tut(fname, h1, desc, body, src):
    body += f'<div class="more">完整步骤、样例文件和终端复现命令见 GitHub 上的<a href="{BLOB}{src}">原教程</a>。<br>另见：<a href="../ai.html">千星奇域 AI 制作与开发</a> · <a href="../dsh.html">DSH 千星奇域插件</a> · <a href="../faq.html">常见问题</a></div>'
    urls.append(page('tutorials/' + fname, h1 + ' · 千星奇域开发插件', desc, body, h1=h1, crumbs=[('', '首页'), ('tutorials/', '教程')]))

tut('tic-tac-toe.html', '从一句话做出千星奇域井字棋', '用千星奇域开发插件，一句话做出可试玩的同屏双人井字棋关卡，再改先手、接进已有大厅。', f'''
<p class="lead">装好插件后，打开一个空文件夹作为工程，用一句话说清玩法。</p>
<h2>做出来给我玩</h2>
{q('帮我做一个同屏双人井字棋。X 先手，两个人用鼠标轮流落子。三子连线获胜，下满还没连线就平局。我要能再来一局，也要能接着改规则。')}
<p>助手先创建可编辑的棋盘工程，再生成 <code>level.gil</code>。客户端能执行终端命令的话，还可以打开本地试玩窗口：点格子落子，占用的格子不能再下，胜方连成的三格会变色，点「再来一局」清空棋盘。</p>
<figure><img src="../img/tic-tac-toe.png" width="1600" height="900" alt="X 在第一行获胜，棋盘下方有「再来一局」按钮。" loading="lazy"><figcaption>首版 GIL 的一次软件回放。本地试玩窗口需要 Windows 桌面。</figcaption></figure>
<h2>改一下，其他照旧</h2>
{q('把先手换成 O。保留棋盘外观、配色、胜负规则和重开按钮。第一版留着，我想用同样的走法比较。')}
<p>助手只改棋盘脚本里的先手设置，另存第二版。两版按同样的走法落子，首版显示「X 获胜」，第二版显示「O 获胜」，棋盘外观完全一样。</p>
<h2>接进另一个关卡</h2>
{q('把刚才 O 先手的棋盘接到这个大厅，保留大厅原来的标题和脚本。先告诉我准备挂在哪，等我确认再另存。')}
<p>提供目标 GIL 后，助手找到实际的客户端容器，把棋盘列进修改计划。你确认后得到新的关卡副本，大厅原有内容保留。要在游戏里确认显示和操作，把副本导入编辑器走一局。</p>
''', 'samples/creator-demos/board/README.md')

tut('node-graph.html', '用 AI 写千星奇域节点图', '用千星奇域开发插件让 AI 查节点签名、写 Graph Code、检查端口并编译成可导入编辑器的 GIA 节点图。', f'''
<p class="lead">插件把节点图写成 Graph Code（Python 写法的图源码），由工具检查端口和参数，再编译成能导入千星奇域编辑器的 GIA。你负责说清玩法，助手负责查节点和写源码。</p>
<h2>1. 说清流程</h2>
<p>写明从事件入口、条件、状态读写到动作的完整流程，以及完成、失败和重置时怎么处理。注明目标实体、变量类型、信号字段、哪些请求由客户端发出、哪些结果由服务端确认。下面是一个示例请求：</p>
{q('我想做到：玩家击破场景里的物件时加 1 分。帮我查需要用到哪些服务端节点和事件，写成节点图源码，检查端口后编译成 GIA。')}
<h2>2. 查真实的节点签名</h2>
<p>助手会查询实际的节点、端口和类型，再对照官方说明。比如击破物件加分，可以查「实体销毁时」，按官方说明把事件监听放到关卡实体上，用事件源识别被击破的对象。检查报告会注明每个节点对应的官方章节。</p>
<h2>3. 检查</h2>
<p>写好的图源码先用 <code>graph_check</code> 检查。诊断会给出文件、行号和端口，按提示修正即可。</p>
<h2>4. 编译成 GIA</h2>
<p>检查通过后用 <code>graph_build</code> 编译。结果会列出每个 GIA 的路径、SHA-256 校验值，以及实际读回的图 ID、名称和节点数。</p>
<h2>5. 挂到已有关卡</h2>
<p>需要加进已有 GIL 时，助手先核对原关卡里的图 ID 和依赖，生成修改计划，等你确认后另存新文件，再核对实体挂载。原关卡不会被直接改写。 <a href="gil-review.html">审阅并另存 GIL</a></p>
<p>可以先跑一次检查，确认端口和参数都对，再在编辑器里导入试玩。</p>
''', 'references/graph-code/node-graph-workflow.md')

tut('lua-errors.html', '千星奇域 Lua 报错排查', '用千星奇域开发插件排查 Lua 报错：找到语法错误的行号、核对 Lua API 参数类型，修好后再检查一遍。', f'''
<p class="lead">把脚本交给助手，它会指出出错的行号和原因，核对 API 参数类型，改好后再查一遍。只给读取权限时，修复代码会在对话里给你，不会改动工程。</p>
<h2>语法错误</h2>
<p>把下面两行保存为已授权工程中的 <code>button.lua</code>：</p>
<pre><code>local function on_click()
    print("clicked")</code></pre>
{q('请查出 button.lua 为什么报错，给我原始行号和修复代码，另外保存并复检。保留我的源文件。')}
<p>检查结果是 <code>lua_syntax</code>：编译器在第 3 行读到文件结束，缺少关闭第 1 行函数的 <code>end</code>。修复版另存为 <code>button-fixed.lua</code>，再检查一遍，语法通过。</p>
<pre><code>local function on_click()
    print("clicked")
end</code></pre>
<h2>语法通过，但调用写错了</h2>
<p>比如脚本里写了 <code>script:EnableUpdate("false")</code>。让助手核对这个调用的参数，它会发现第一个参数是字符串，而随包的 API 签名要求布尔值。改成 <code>script:EnableUpdate(false)</code> 后，语法和 API 两项检查都通过。</p>
<p>要确认界面能不能响应点击，可以接着跑<a href="{BLOB}samples/beyond-button/README.md">按钮点击预览</a>，不开编辑器就能看到预览画面和 Lua 日志。</p>
''', 'samples/creator-demos/lua/README.md')

tut('gil-review.html', '审阅并另存千星奇域关卡 GIL', '用千星奇域开发插件只读查找关卡对象，生成 GIL 修改计划，确认后另存副本并核对 SHA-256 和前后差异。', f'''
<p class="lead">插件改关卡时不直接改原文件：先只读定位，再给出修改计划，你确认后才另存为新文件，并核对前后差异。下面用仓库里的合成样例 <code>entrance.gil</code> 演示。</p>
<h2>只读查找关卡对象</h2>
{q('请用千星奇域插件只读查看当前工程的 entrance.gil。查找 ActivationDelay，告诉我变量定义属于哪个模板、场景中哪个实例继承它，以及识别到的引用关系。')}
<p>结果：这个变量的默认值是 7，由一个入口机关模板定义，场景里有一个实例继承它。只想了解关卡的话，到这里就够了。</p>
<h2>先出修改计划</h2>
{q('请把当前工程 entrance.gil 中入口机关模板的 ActivationDelay 默认值改为 12。先定位变量、所属模板和继承它的实例，给出待审计划和允许修改的范围。等我确认后再另存。')}
<p>助手生成修改计划，并记下原文件的 SHA-256。看计划时确认里面只有这一项修改。</p>
<h2>确认后另存</h2>
{q('我确认刚才的计划。请按这份计划把 entrance.gil 另存为 edited/level.gil。核对原文件的 SHA-256、前后差异和写入值，并告诉我怎么用另存文件。')}
<div class="scroll"><table><thead><tr><th>检查项</th><th>结果</th></tr></thead><tbody>
<tr><td>原文件</td><td>SHA-256 与应用前一致，没有被改动</td></tr>
<tr><td>另存文件</td><td>SHA-256 与计划预计的结果一致</td></tr>
<tr><td>前后差异</td><td>只有 ActivationDelay 从 7 改成 12</td></tr>
<tr><td>重新读取</td><td>从磁盘读回的值与计划相同，引用检查通过</td></tr>
</tbody></table></div>
<p>最后把另存的 GIL 导入编辑器，检查变量值和实际挂载。</p>
''', 'samples/creator-demos/gil/README.md')

tut('png-assets.html', '把 PNG 做成千星奇域界面素材', '用千星奇域开发插件按控件预算把 PNG 做成界面图标或翼缘动画，比较矩形和文本框方案，生成可挂载的 Lua 并预览。', f'''
<p class="lead">插件可以把一张 PNG 用矩形、文本框等界面控件拼出来：按你给的控件预算比较几种拼法，预览效果，再生成可挂载的 Lua 脚本。</p>
<h2>翠鸟胸针</h2>
<p>把一枚 192 × 192 的透明胸针放进 96 × 96 的图标位，整个界面最多还能放 240 个控件。</p>
<figure><img src="../img/kingfisher-comparison.png" width="668" height="309" alt="同为 96 × 96 的翠鸟三种做法：左为 3350 个矩形逐像素重绘，中为 240 个矩形拟合，右为 115 个文本框执行挂载 Lua 后的素材预览；下排把同一处鸟翼放大三倍。" loading="lazy"><figcaption>左：3350 个矩形逐像素还原；中：240 个矩形；右：115 个文本框。</figcaption></figure>
{q('把 kingfisher.png 做成 96 × 96 的界面胸针。我扣除已有控件和预留后，最多还能增加 240 个。请比较矩形和文本框，给我看翼缘细节，再用我提供的文本框模板索引生成挂载脚本并运行软件预览。')}
<p>240 个矩形会把鸟翼上的金线并进色块；115 个文本框每行都能分段着色，金线和喙尖仍然看得清，用的控件还更少。</p>
<h2>接入自己的关卡</h2>
<ol><li>在编辑器的「界面控件组库 → 客户端控件模板」里建一个以文本框为根的模板，记下索引。</li>
<li>把生成的 Lua 第一行里的模板索引换成你的索引。</li>
<li>把脚本映射到居中的客户端容器，试玩时检查翼缘、喙尖和字行接缝。</li></ol>
<p>同一只翠鸟还可以加一道沿金边滑动的高光动画，播放时只移动一个父容器，不重写文字。游戏内显示和真机帧率仍需自己试玩确认。</p>
''', 'samples/creator-demos/png/README.md')

# ---------- robots, sitemap, llms ----------
(OUT / 'robots.txt').write_text(f'User-agent: *\nAllow: /\n\nSitemap: {BASE}sitemap.xml\n', encoding='utf-8')
(OUT / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
    ''.join(f'  <url><loc>{u}</loc></url>\n' for u in urls) + '</urlset>\n', encoding='utf-8')
RAW = 'https://raw.githubusercontent.com/savormundane/miliastra-wonderland-plugin/main/'
(OUT / 'llms.txt').write_text(f'''# 千星奇域开发插件（Miliastra Wonderland）

> 也叫千星奇域插件。面向原神「千星奇域」（Miliastra Wonderland）创作者的开源、非官方 AI 开发插件，可在 ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH）中使用。用中文和 AI 对话，就能查节点和 Lua API、写节点图（Graph Code 编译为 GIA）、排查 Lua 报错、审阅并另存关卡 GIL、按控件预算制作界面素材。完整本地工具需要 Windows x64。许可证 GPL-3.0-only，插件本身不收费。

- 仓库：{GH}
- DSH 安装：在 DeepSeek Harness「插件 → 添加插件」输入 npm 包名 dsh-miliastra-wonderland 并启用；DSH 0.3 需要插件 1.4.5 或更新版本。
- ChatGPT/Codex、Claude：在「插件 → 添加市场」输入 savormundane/miliastra-wonderland-plugin。

## 网站

- [首页]({BASE})：插件简介和安装
- [千星奇域 AI 制作与开发]({BASE}ai.html)：用 AI 做关卡的完整流程，AI 和你各自负责什么
- [DSH 千星奇域插件]({BASE}dsh.html)：在 DeepSeek Harness 中安装和使用，支持的 DSH 版本
- [常见问题]({BASE}faq.html)

## 文档

- [README]({RAW}README.md)：插件简介、安装、快速开始和常见问题
- [安装指南]({RAW}docs/installation.md)：运行要求、各客户端安装、更新卸载和安装自检
- [常见问题与报错]({RAW}docs/troubleshooting.md)：按现象和按报错代码排查
- [本地 MCP 服务]({RAW}docs/mcp.md)：手动连接 MCP、工具参数和超时设置
- [运行环境]({RAW}docs/runtime-environment.md)：Python、工程目录和输出目录

## 教程

- [创作者教程目录]({RAW}samples/creator-demos/README.md)
- [从一句话做井字棋]({RAW}samples/creator-demos/board/README.md)
- [节点图制作流程]({RAW}references/graph-code/node-graph-workflow.md)
- [排查 Lua 报错]({RAW}samples/creator-demos/lua/README.md)
- [审阅并另存 GIL]({RAW}samples/creator-demos/gil/README.md)
- [PNG 转图元素材]({RAW}samples/creator-demos/png/README.md)

## Optional

- [技术参考目录]({RAW}references/README.md)
- [版本记录]({RAW}CHANGELOG.md)
''', encoding='utf-8')
(OUT / 'style.css').write_text(CSS.strip() + '\n', encoding='utf-8')
(OUT / '.nojekyll').write_text('', encoding='utf-8')
IMAGES = {'assets/icon.svg': 'icon.svg', 'assets/logo.png': 'logo.png', 'site/social.png': 'social.png',
          'samples/creator-demos/board/preview.png': 'tic-tac-toe.png',
          'samples/creator-demos/png/kingfisher-comparison.png': 'kingfisher-comparison.png'}
(OUT / 'img').mkdir(parents=True, exist_ok=True)
for source, name in IMAGES.items():
    shutil.copyfile(ROOT / source, OUT / 'img' / name)
print('\n'.join(urls))
