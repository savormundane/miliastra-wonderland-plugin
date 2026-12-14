"""Build the GitHub Pages site into the given directory: python -B site/build.py _site

Pages are written here in one place; images are copied from the plugin's own assets and samples.
"""
import json, html, re, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1])
BASE = 'https://savormundane.github.io/miliastra-wonderland-plugin/'
GH = 'https://github.com/savormundane/miliastra-wonderland-plugin'
HUB = 'https://savormundane.github.io/miliastra-wonderland-hub/'
BLOB = GH + '/blob/main/'
NPM = 'https://www.npmjs.com/package/dsh-miliastra-wonderland'
# Google Search Console 验证码（meta 标签 content 的值）；留空则不输出。
GOOGLE_SITE_VERIFICATION = 'hsC_CDnnFEdUbAC4tRTvli8yMLtsVorJyDsXQHVncFA'
# Bing Webmaster Tools 验证码（msvalidate.01 的 content 值）；留空则不输出。
BING_SITE_VERIFICATION = '845B43DC7F872A64A17A115576893AFC'
CSS = r'''
:root{color-scheme:light dark;--navy:#181D46;--night:linear-gradient(135deg,#102C5A 0%,#181D46 46%,#381F56 100%);--teal:#2CE0C2;--gold:#FFC341;--bg:light-dark(#ffffff,#0f1530);--ink:light-dark(#181D46,#eceef8);--mut:light-dark(#4f5478,#aab0cf);--line:light-dark(#e1e4f0,#2b3360);--soft:light-dark(#f4f5fb,#19203f);--acc:light-dark(#00806F,var(--teal))}
*{box-sizing:border-box;min-width:0}
html{scroll-padding-top:20px}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.75 -apple-system,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif;overflow-x:clip}
a{color:inherit;text-decoration-color:var(--teal);text-decoration-thickness:2px;text-underline-offset:3px}
a:hover{color:var(--acc)}
a:focus-visible,button:focus-visible{outline:3px solid var(--teal);outline-offset:2px}
.w{max-width:1100px;margin:0 auto;padding:0 20px}
.nav{background:var(--navy);color:#fff;border-bottom:1px solid #2b3360}
.nav .w{display:flex;flex-wrap:wrap;column-gap:24px;align-items:center;min-height:60px}
.nav a{text-decoration:none;font-size:15px}.nav .brand{display:flex;gap:10px;align-items:center;font-weight:700;font-size:17px;margin-right:auto;padding:12px 0}
.nav img{width:30px;height:30px}
.links{display:flex;gap:22px;overflow-x:auto;scrollbar-width:none}
.links a{white-space:nowrap;color:#d9dcf0;padding:4px 0;border-bottom:2px solid transparent}
.links a:hover{color:#fff}.links a[aria-current]{color:#fff;border-bottom-color:var(--gold)}
.hero{background:var(--night);color:#fff;padding:56px 0 64px}
.hero .w{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,.65fr);gap:48px;align-items:center}
.hero h1{font-size:clamp(32px,5vw,50px);line-height:1.15;margin:0 0 18px;text-wrap:balance}
.hero p{color:#d9dcf0;margin:0 0 26px;max-width:36em}
.hero figure{margin:0;text-align:center}.hero figcaption{color:#b9c6d8}
.btns{display:flex;flex-wrap:wrap;gap:12px;align-items:center}
.btn{display:inline-flex;align-items:center;min-height:46px;padding:0 22px;border-radius:10px;background:var(--gold);color:var(--navy);font-weight:700;text-decoration:none}
.btn.ghost{background:transparent;color:#fff;border:1.5px solid var(--teal)}
.btn:hover{color:var(--navy);filter:brightness(1.05)}.btn.ghost:hover{color:#fff;background:rgba(44,224,194,.12)}
.btns .text{color:#d9dcf0;font-size:15px;margin-left:6px}.btns .text:hover{color:#fff}
.shot img{display:block;width:100%;max-width:340px;height:auto;aspect-ratio:5/6;object-fit:cover;filter:drop-shadow(0 14px 32px rgba(8,10,40,.4))}
.hero .shot img{margin:0 auto}
figure.shot{margin:28px 0}figure.shot img{max-width:300px;border:0;border-radius:0;filter:drop-shadow(0 8px 20px rgba(24,29,70,.18))}
.band{padding:64px 0}.band.alt{background:var(--soft)}.band.alt .card{background:var(--bg)}
.head{max-width:52em;margin-bottom:28px}.head h2{margin:0 0 8px}.head p{margin:0;color:var(--mut)}
.page{padding:40px 0 72px}
.doc{display:grid;grid-template-columns:minmax(0,1fr) 210px;gap:64px;align-items:start}
.page h1{font-size:clamp(28px,4.4vw,42px);line-height:1.2;margin:0 0 14px}
.lead{font-size:18px;color:var(--mut);margin:0 0 8px}
h1,h2{text-wrap:balance}
h2{font-size:26px;line-height:1.3;margin:52px 0 14px}
h3{font-size:19px;margin:28px 0 8px}
.toc{position:sticky;top:24px;font-size:14px;line-height:1.5;border-left:1px solid var(--line);padding-left:18px;margin-top:6px}
.toc b{display:block;color:var(--mut);font-size:13px;letter-spacing:.04em;margin-bottom:6px}
.toc ol{list-style:none;padding:0;margin:0}.toc li{margin:0}
.toc a{display:block;padding:5px 0;color:var(--mut);text-decoration:none}.toc a:hover{color:var(--ink)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,280px),1fr));gap:18px}
.card{display:flex;flex-direction:column;gap:6px;padding:22px;border-radius:14px;background:var(--soft);text-decoration:none;border:1px solid var(--line)}
.card b{display:block;font-size:18px;line-height:1.4}.card>span{color:var(--mut);font-size:15px;line-height:1.65;display:block}
a.card{transition:transform .15s,border-color .15s}a.card b::after{content:" →";color:var(--acc)}
a.card:hover{border-color:var(--gold);transform:translateY(-2px);color:inherit}
.card blockquote{margin:auto 0 0;font-size:15px;line-height:1.65}
.rows{counter-reset:r;border:1px solid var(--line);border-radius:14px;overflow:hidden;margin:16px 0}
.row{display:grid;grid-template-columns:auto minmax(0,1fr) auto;column-gap:18px;padding:16px 20px;text-decoration:none;border-top:1px solid var(--line)}
.row:first-child{border-top:0}.row:hover{background:var(--soft);color:inherit}
.row::before{counter-increment:r;content:counter(r,decimal-leading-zero);grid-row:1/3;font-weight:700;color:var(--acc);font-variant-numeric:tabular-nums;line-height:1.75}
.row b{grid-column:2;font-size:17px}.row span{grid-column:2;color:var(--mut);font-size:15px;line-height:1.6}
.row::after{content:"→";grid-column:3;grid-row:1/3;align-self:center;color:var(--mut)}
.steps{list-style:none;counter-reset:s;padding:0;margin:20px 0}
.steps>li{counter-increment:s;position:relative;padding:0 0 26px 54px;margin:0}
.steps>li::before{content:counter(s);position:absolute;left:0;top:0;width:34px;height:34px;border-radius:50%;background:light-dark(var(--navy),#2b3360);color:var(--gold);display:grid;place-items:center;font-weight:700;font-size:15px}
.steps>li::after{content:"";position:absolute;left:16px;top:40px;bottom:6px;width:2px;background:var(--line)}
.steps>li:last-child{padding-bottom:0}.steps>li:last-child::after{display:none}
.steps>li>b:first-child{display:block;font-size:18px;line-height:34px}
blockquote{margin:16px 0;padding:14px 18px;background:var(--soft);border-left:4px solid var(--teal);border-radius:0 10px 10px 0}
.prompt::before{content:"对 AI 说";display:block;font-size:12px;font-weight:700;letter-spacing:.06em;color:var(--acc);line-height:28px;margin:-4px 0 4px}
code{font-family:ui-monospace,Consolas,monospace;font-size:.9em;background:var(--soft);padding:1px 5px;border-radius:5px;overflow-wrap:anywhere}
pre{background:var(--navy);color:#eceef8;padding:16px;border-radius:10px;overflow-x:auto;font-size:14px;line-height:1.6}
pre code{background:none;padding:0;color:inherit}
.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:12px;margin:16px 0}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{border-bottom:1px solid var(--line);padding:11px 14px;text-align:left;vertical-align:top}
th{color:var(--mut);font-weight:600;background:var(--soft)}tr:last-child td{border-bottom:0}
ol li,ul li{margin:6px 0}
figure{margin:20px 0}figure img{max-width:100%;height:auto;border-radius:10px;border:1px solid var(--line)}figcaption{font-size:14px;color:var(--mut);margin-top:10px}
.faq{margin:24px 0 0}.faq dt{font-weight:700;font-size:18px;line-height:1.5;padding-top:22px;border-top:1px solid var(--line)}.faq dt:first-child{border-top:0;padding-top:0}.faq dd{margin:8px 0 22px}
.more{margin-top:36px;padding:18px 20px;border-radius:12px;background:var(--soft);border:1px solid var(--line)}
.crumbs{font-size:14px;color:var(--mut);margin-bottom:10px}.crumbs a{color:var(--mut);text-decoration:none}.crumbs a:hover{color:var(--ink);text-decoration:underline}
.cta{text-align:center}.cta .head{margin:0 auto 22px}.cta .btns{justify-content:center}.cta .btn.ghost{color:var(--ink)}
footer{background:var(--navy);color:#c4c8e3;font-size:14px;padding:28px 0}
footer .w{display:flex;flex-wrap:wrap;gap:12px 24px;justify-content:space-between;align-items:baseline}footer nav{display:flex;flex-wrap:wrap;gap:4px 8px;color:#7d84b0}footer a{color:#fff}
.nw{white-space:nowrap}
.eyebrow{display:inline-block;font-size:13px;font-weight:700;letter-spacing:.06em;color:var(--teal);margin-bottom:12px}
.chips{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 26px;padding:0;list-style:none;font-size:14px}
.chips li{margin:0;padding:3px 12px;border-radius:999px;border:1px solid rgba(255,255,255,.22);background:rgba(255,255,255,.06);color:#eceef8}
.chips .lbl{border:0;background:none;padding:0 4px 0 0;color:#b9c6d8}
.prompt{position:relative}
.copy{font:600 12px/1 inherit;font-family:inherit;padding:6px 10px;border-radius:7px;border:1px solid var(--line);background:var(--bg);color:var(--mut);cursor:pointer}
.copy:hover{color:var(--ink);border-color:var(--teal)}.copy.ok{color:var(--acc);border-color:var(--teal)}
.prompt .copy{position:absolute;top:10px;right:10px}.cmd+.cmd{margin-top:8px}.client .cmd{margin:8px 0}.client h4{font-size:16px;margin:18px 0 6px}.client h3+h4{margin-top:10px}details.client{padding:0}details.client>summary{cursor:pointer;padding:14px 20px;list-style-position:inside}details.client>summary b{font-size:17px}details.client[open]>summary{border-bottom:1px solid var(--line)}details.client>:not(summary){margin-left:20px;margin-right:20px}details.client>.src{margin-bottom:16px}
.cmd{position:relative;display:flex;align-items:center;gap:8px;padding:6px 6px 6px 10px;border-radius:8px;background:light-dark(#fff,#0f1530);border:1px solid var(--line)}
.band.alt .cmd{background:var(--soft)}
.cmd code{flex:1;background:none;padding:0;font-size:13.5px}
.cmd .copy{flex:none}
.demo{padding:0;overflow:hidden}
.demo .media{display:grid;place-items:center;height:230px;background:#192B34;overflow:hidden}
.demo .media img{display:block;max-width:100%;max-height:100%;width:auto;height:auto;border:0;border-radius:0}
.demo .body{display:flex;flex-direction:column;gap:6px;padding:18px 22px 22px}.demo .body span{color:var(--mut);font-size:15px;line-height:1.65}
.demo pre{margin:0;width:100%;height:100%;border-radius:0;background:#192B34;font-size:13.5px;line-height:1.7;padding:22px 24px;color:#dfe6ea}
.demo pre .c{color:#8fa3ad}.demo pre del{color:#ff9b8a;text-decoration:line-through}.demo pre ins{color:#7fe3b0;text-decoration:none}
.tag{display:inline-block;font-size:12px;font-weight:700;line-height:1.5;padding:1px 8px;border-radius:999px;background:light-dark(#e3f7f2,#173a3a);color:var(--acc);vertical-align:2px;white-space:nowrap}
.tag.gray{background:var(--soft);color:var(--mut);border:1px solid var(--line)}
.chips a{color:inherit;text-decoration:none}.chips a:hover{color:#fff}.chips .more-c{border-style:dashed;border-color:var(--teal);color:var(--teal)}
.cl{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,170px),1fr));gap:10px;margin:14px 0 8px;padding:0;list-style:none}
.cl li{margin:0}.cl a{display:flex;flex-direction:column;gap:2px;height:100%;padding:12px 14px;border:1px solid var(--line);border-radius:12px;text-decoration:none;background:var(--bg)}
.cl a:hover{border-color:var(--gold);color:inherit}.cl b{font-size:16px;line-height:1.35}.cl span{font-size:13px;color:var(--mut);line-height:1.5}
.cl a.dash{border-style:dashed}
.client{border:1px solid var(--line);border-radius:14px;padding:20px 22px;margin:16px 0;scroll-margin-top:16px}
.client h3{margin:0 0 4px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}.client>p{margin:6px 0}
.client ol{margin:8px 0;padding-left:1.3em}.client .src{font-size:14px;color:var(--mut);margin:10px 0 0}
.note{font-size:15px;color:var(--mut);border-left:3px solid var(--gold);padding:2px 0 2px 14px;margin:14px 0}
.itabs{border:1px solid var(--line);border-radius:14px;background:var(--bg);overflow:hidden}
.tl{display:flex;gap:4px;padding:6px;overflow-x:auto;scrollbar-width:thin;background:var(--soft);border-bottom:1px solid var(--line)}
.tl button{flex:none;font:inherit;font-size:15px;white-space:nowrap;padding:8px 14px;min-height:42px;border:0;border-radius:9px;background:none;color:var(--mut);cursor:pointer}
.tl button:hover{color:var(--ink)}.tl button[aria-selected=true]{background:var(--bg);color:var(--ink);font-weight:700;box-shadow:0 1px 3px rgba(24,29,70,.12)}
.tp{padding:20px 22px}.tp h3{margin:0 0 8px;font-size:18px}.tp ol{margin:0 0 10px;padding-left:1.3em}.tp .cmd{margin:8px 0}.tp>p{margin:8px 0 0;font-size:15px;color:var(--mut)}.tp>p.plain{color:inherit;font-size:inherit}
.itabs:not(.on) .tl{display:none}.itabs:not(.on) .tp+.tp{border-top:1px solid var(--line)}
.prep{display:flex;flex-wrap:wrap;gap:6px;grid-column:2;margin-top:6px}.prep i{font-style:normal;font-size:13px;padding:1px 9px;border-radius:999px;background:var(--soft);border:1px solid var(--line);color:var(--mut)}
.row .prep{grid-row:3}
.pn{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:28px}.pn a{display:block;padding:14px 16px;border:1px solid var(--line);border-radius:12px;text-decoration:none}
.pn a:hover{border-color:var(--gold);color:inherit}.pn small{display:block;color:var(--mut);font-size:13px}.pn .nx{text-align:right;grid-column:2}
footer .cols{display:flex;flex-wrap:wrap;gap:10px 28px}
@media(max-width:960px){.doc{grid-template-columns:minmax(0,1fr)}.toc{display:none}}
@media(max-width:800px){.hero{padding:32px 0 40px}.hero .w{grid-template-columns:minmax(0,1fr);gap:24px}.hero .shot img{max-width:180px}.hero figcaption{font-size:13px}.band{padding:44px 0}}
@media(max-width:700px){.nav .brand{padding:12px 0 4px}.links{flex-basis:100%;flex-wrap:wrap;gap:2px 18px;padding-bottom:8px;overflow:visible}.links a{font-size:14px}h2{font-size:23px}.pn{grid-template-columns:minmax(0,1fr)}.pn .nx{grid-column:1}.client{padding:16px}.tp{padding:16px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
'''
JS = r'''
// 给「对 AI 说」的示例请求和安装命令加复制按钮；没有脚本时页面照常可读。
(function () {
  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise(function (ok, fail) {
      var t = document.createElement('textarea');
      t.value = text; t.setAttribute('readonly', ''); t.style.position = 'fixed'; t.style.opacity = '0';
      document.body.appendChild(t); t.select();
      try { document.execCommand('copy') ? ok() : fail(); } catch (e) { fail(e); }
      document.body.removeChild(t);
    });
  }
  function add(box, text, label) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'copy'; b.textContent = '复制'; b.setAttribute('aria-label', label);
    b.addEventListener('click', function () {
      copy(text).then(function () { b.textContent = '已复制'; b.classList.add('ok'); },
                      function () { b.textContent = '请手动复制'; });
      clearTimeout(b._t); b._t = setTimeout(function () { b.textContent = '复制'; b.classList.remove('ok'); }, 1800);
    });
    box.appendChild(b);
  }
  document.querySelectorAll('.prompt').forEach(function (q) { add(q, q.textContent.trim(), '复制这段请求'); });
  document.querySelectorAll('.cmd').forEach(function (c) { add(c, c.querySelector('code').textContent.trim(), '复制命令'); });
})();
// 首页安装区的客户端切换。没有脚本时所有客户端依次排开。
(function () {
  document.querySelectorAll('.itabs').forEach(function (box) {
    var tabs = [].slice.call(box.querySelectorAll('[role=tab]'));
    function show(t, focus) {
      tabs.forEach(function (b) {
        var on = b === t;
        b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1;
        document.getElementById(b.getAttribute('aria-controls')).hidden = !on;
      });
      if (focus) t.focus();
    }
    tabs.forEach(function (b, i) {
      b.addEventListener('click', function () { show(b); });
      b.addEventListener('keydown', function (e) {
        var j = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : null;
        if (j === null) return;
        e.preventDefault(); show(tabs[(j + tabs.length) % tabs.length], true);
      });
    });
    box.classList.add('on'); show(tabs[0]);
  });
})();
// 地址里带着某个折叠项的锚点（比如 install.html#cursor）时，自动展开它。
(function () {
  function open() {
    var id = decodeURIComponent(location.hash.slice(1)), d = id && document.getElementById(id);
    if (d && d.tagName === 'DETAILS') { d.open = true; d.scrollIntoView(); }
  }
  window.addEventListener('hashchange', open); open();
})();
'''
NAV = [('', '首页'), ('install.html', '安装'), ('ai.html', 'AI 制作'), ('tutorials/', '教程'), ('glossary.html', '名词解释'), ('faq.html', '常见问题')]

def toc_items(body):
    """Give every <h2> an id (its own text) and return [(id, text)] for the on-page table of contents."""
    items = []
    def fix(m):
        attrs, inner = m.group(1), m.group(2)
        text = re.sub(r'<[^>]+>', '', inner).strip()
        hid = re.search(r'id="([^"]+)"', attrs)
        hid = hid.group(1) if hid else re.sub(r'\s+', '-', text)
        items.append((hid, text))
        return f'<h2 id="{hid}">{inner}</h2>'
    return re.sub(r'<h2([^>]*)>(.*?)</h2>', fix, body), items

def page(path, title, desc, body, *, h1=None, crumbs=None, ld=None, search=None, hero=None, toc=None):
    depth = path.count('/')
    up = BASE if path == '404.html' else '../' * depth
    home = up or './'
    canon = BASE + (path[:-10] if path.endswith('index.html') else path)
    def cur(href): return ' aria-current="page"' if path == href or (href.endswith('/') and path.startswith(href)) else ''
    nav = ''.join(f'<a href="{up}{href}"{cur(href)}>{label}</a>' for href, label in NAV[1:])
    crumb = ''
    if crumbs:
        crumb = '<nav class="crumbs" aria-label="位置">' + ' / '.join(f'<a href="{up + h if h else home}">{l}</a>' for h, l in crumbs) + '</nav>'
    ld = list(ld or [])
    if crumbs:
        trail = [(BASE + h, l) for h, l in crumbs] + [(canon, h1 or title)]
        ld.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": url} for i, (url, name) in enumerate(trail, 1)]})
    lds = ''.join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    verify = f'\n<meta name="google-site-verification" content="{html.escape(GOOGLE_SITE_VERIFICATION)}">' if GOOGLE_SITE_VERIFICATION and not depth and path == 'index.html' else ''
    if BING_SITE_VERIFICATION and not depth and path == 'index.html':
        verify += f'\n<meta name="msvalidate.01" content="{html.escape(BING_SITE_VERIFICATION)}">'
    if hero:
        main = hero + f'<main>{body}</main>'
    else:
        body, items = toc_items(body)
        items = toc if toc is not None else items
        aside = ''
        if len(items) >= 2:
            aside = '<nav aria-label="本页目录"><b>本页目录</b><ol>' + ''.join(f'<li><a href="#{i}">{html.escape(t)}</a></li>' for i, t in items) + '</ol></nav>'
        main = f'<main class="page"><div class="w doc"><article>{crumb}<h1>{h1 or title}</h1>{body}</article><aside class="toc">{aside}</aside></div></main>'
    doc = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{canon}">
<meta property="og:type" content="website"><meta property="og:title" content="{html.escape(title)}"><meta property="og:description" content="{html.escape(desc)}"><meta property="og:url" content="{canon}"><meta property="og:image" content="{BASE}img/social-card.jpg"><meta property="og:locale" content="zh_CN">
<meta property="og:image:width" content="1280"><meta property="og:image:height" content="640"><meta property="og:image:alt" content="千星奇域开发插件：用中文和 AI 一起做原神「千星奇域」关卡">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#181D46">{verify}{'<meta name="robots" content="noindex">' if path == '404.html' else ''}
<link rel="icon" href="{up}img/favicon.svg" type="image/svg+xml"><link rel="icon" href="{up}img/favicon-48.png" type="image/png" sizes="48x48">
<link rel="apple-touch-icon" href="{up}img/apple-touch-icon.png"><link rel="manifest" href="{up}site.webmanifest">
<link rel="stylesheet" href="{up}style.css">{lds}
</head><body>
<header class="nav"><div class="w"><a class="brand" href="{home}"><img src="{up}img/icon.svg" alt="" width="30" height="30">千星奇域开发插件</a><nav class="links" aria-label="主导航">{nav}<a href="{HUB}">资产中心</a><a href="{GH}">GitHub</a></nav></div></header>
{main}
<footer><div class="w"><span>千星奇域开发插件（Miliastra Wonderland）是社区维护的开源非官方插件，采用 GPL-3.0 许可，插件本身免费。</span><div class="cols"><nav aria-label="上手"><a href="{up}install.html">安装</a> · <a href="{up}tutorials/">教程</a> · <a href="{up}ai.html">AI 制作</a></nav><nav aria-label="帮助"><a href="{up}faq.html">常见问题</a> · <a href="{up}glossary.html">名词解释</a> · <a href="{up}dsh.html">DSH</a></nav><nav aria-label="项目"><a href="{HUB}">资产中心</a> · <a href="{HUB}share.html">分享作品</a> · <a href="{GH}">GitHub</a> · <a href="{GH}/releases/latest">下载与版本</a> · <a href="{GH}/issues/new/choose">反馈问题</a></nav></div></div></footer>
<script src="{up}site.js" defer></script>
</body></html>
'''
    out = OUT / path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding='utf-8')
    return canon

def q(t): return f'<blockquote class="prompt">{t}</blockquote>'
urls = []

# ---------- 客户端 ----------
# 「实测」是每次发版都会装一遍的客户端；「兼容」是支持同一插件标准（Agent Plugins）、但没有逐一实测的客户端。
# 兼容客户端的菜单名称各家会改，这里只写到「去哪类设置里、填什么」，细节链接到它们的官方说明。
REPO = 'savormundane/miliastra-wonderland-plugin'
ZIP = GH + '/releases/latest'
def cmd(t): return f'<div class="cmd"><code>{t}</code></div>'
# 主推三家：每次发版都会实际安装、调用一遍。其余兼容 Agent Plugins 标准的客户端统一放进「更多」。
MAIN = [
 ('chatgpt', 'ChatGPT / Codex', '桌面版和 Codex CLI', f'''<h4>桌面版</h4><ol><li>打开「插件」，找到 <b>Miliastra Wonderland</b> 市场，安装同名插件。</li>
<li>列表里还没有这个市场的话，先在终端运行下面这条命令登记，再重新打开插件页。</li></ol>{cmd('codex plugin marketplace add ' + REPO)}
<h4>Codex CLI</h4><p>在终端依次运行，再用 <code>codex plugin list</code> 确认已启用。</p>{cmd('codex plugin marketplace add ' + REPO)}{cmd('codex plugin add miliastra-wonderland@miliastra-wonderland')}''',
  [('https://learn.chatgpt.com/docs/plugins', 'ChatGPT 插件说明'), ('https://learn.chatgpt.com/docs/developer-commands', 'Codex CLI 插件命令')]),
 ('claude', 'Claude / Claude Code', '桌面版（Cowork）和 Claude Code', f'''<h4>Claude 桌面版</h4><ol><li>打开「自定义 → 插件 → 添加市场」，选从仓库添加，粘贴：</li></ol>{cmd(REPO)}<ol start="2"><li>在列表里找到 <b>Miliastra Wonderland</b>，点安装。</li></ol>
<p>要让 AI 处理电脑上的文件，请在 Cowork 里用；网页聊天只能读到插件的说明。公司或学校账号限制了插件市场的话，要请管理员放开。</p>
<h4>Claude Code</h4><p>在终端运行：</p>{cmd('claude plugin marketplace add ' + REPO)}{cmd('claude plugin install miliastra-wonderland@miliastra-wonderland')}
<p>也可以在 Claude Code 对话里输入 <code>/plugin marketplace add {REPO}</code>，再输入 <code>/plugin install miliastra-wonderland@miliastra-wonderland</code>。</p>''',
  [('https://support.claude.com/en/articles/13837440-use-plugins-in-claude', 'Claude 插件说明'), ('https://code.claude.com/docs/en/plugins/install', 'Claude Code 插件说明')]),
 ('dsh', 'DeepSeek Harness（DSH）', '按包名安装', f'''<ol><li>打开「插件 → 添加插件」，在「包名或地址」里粘贴：</li></ol>{cmd('dsh-miliastra-wonderland')}<ol start="2"><li>装好后点「立即启用」，开一个新对话。</li></ol>
<p>以前用 GitHub 地址装过的，先卸载旧的，再按包名重装。 <a href="dsh.html">DSH 详细说明和版本要求</a></p>''',
  [(NPM, 'npm 包页面')]),
]
MORE = [
 ('vscode', 'VS Code / GitHub Copilot', f'''<ol><li>确认设置里开启了 <code>chat.plugins.enabled</code>。公司账号可能由管理员统一设置。</li>
<li>打开命令面板，运行「Chat: Install Plugin from Source」，填入仓库地址：</li></ol>{cmd(GH)}<p>第一次从新来源安装时，VS Code 会问你是否信任，确认即可。</p>''', ('https://code.visualstudio.com/docs/copilot/customization/agent-plugins', 'VS Code 插件说明')),
 ('cursor', 'Cursor', f'''<ol><li>在 Cursor 的插件设置里，选择从 GitHub 仓库添加，填入：</li></ol>{cmd(REPO)}<ol start="2"><li>安装 <b>Miliastra Wonderland</b>，然后开一个新的 Agent 对话。</li></ol>''', ('https://cursor.com/docs/plugins', 'Cursor 插件说明')),
 ('kiro', 'Kiro', f'''<ol><li>打开 Powers 面板，添加自定义 Power，选择从 GitHub 导入，填入仓库地址：</li></ol>{cmd(GH)}<p>也可以<a href="{ZIP}">下载 ZIP</a> 解压，选里面有 <code>plugin.json</code> 的那个文件夹安装。</p>''', ('https://kiro.dev/docs/powers/installation/', 'Kiro Powers 安装说明')),
 ('antigravity', 'Google Antigravity', f'''<ol><li>在插件（Plugins）设置里选择从 GitHub 地址安装，填入：</li></ol>{cmd(GH)}<p>也可以<a href="{ZIP}">下载 ZIP</a> 解压后，从本地文件夹安装。</p>''', ('https://antigravity.google/docs/plugins', 'Antigravity 插件说明')),
 ('zcode', '智谱 ZCode', f'''<ol><li><a href="{ZIP}">下载 ZIP</a> 并解压到一个单独的文件夹。</li>
<li>在设置的「插件」页添加市场，选择刚才解压的文件夹，然后安装 <b>Miliastra Wonderland</b>。</li><li>开一个新会话。</li></ol>''', None),
 ('other', '其他客户端', f'''<p>支持 Agent Plugins 插件标准、又能启动本地 MCP 的客户端，一般都能装：能填 GitHub 地址就填 <code>{REPO}</code>；只能导入文件的话，<a href="{ZIP}">下载 ZIP</a>，直接导入或解压后选有 <code>plugin.json</code> 的文件夹。</p>''', ('https://agent-plugins.org/', 'Agent Plugins 标准')),
]
MORE_NAMES = '、'.join(n for i, n, _, _ in MORE if i != 'other')
CLIENT_LIST = 'ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH），以及其他兼容 Agent Plugins 的客户端'

# ---------- index ----------
DL = GH + '/raw/main/'
hero = f'''<div class="hero"><div class="w"><div>
<span class="eyebrow">Miliastra Wonderland · 开源 · 免费</span>
<h1>用 AI 制作和开发<span class="nw">原神「千星奇域」关卡</span></h1>
<p>用中文告诉 AI 你想做什么，它帮你查资料、写节点图和脚本、检查和修改关卡文件。做好的文件导入千星奇域编辑器，就能进游戏试玩。不会写代码也能用。</p>
<ul class="chips"><li class="lbl">可在这些客户端里用</li>''' + ''.join(f'<li><a href="install.html#{i}">{n}</a></li>' for i, n in [('chatgpt', 'ChatGPT/Codex'), ('claude', 'Claude'), ('dsh', 'DeepSeek Harness（DSH）')]) + '''<li class="more-c"><a href="install.html#更多">更多 →</a></li></ul>
<div class="btns"><a class="btn" href="#安装">安装插件</a><a class="btn ghost" href="ai.html">看看怎么用</a><a class="text" href="tutorials/">或先看教程 →</a></div>
</div><figure class="shot"><img src="img/tic-tac-toe.png" width="1600" height="900" alt="用插件做出的同屏双人井字棋：X 在第一行获胜，棋盘下方有「再来一局」按钮。"><figcaption>一句话做出的井字棋，来自插件的软件回放截图。</figcaption></figure>
</div></div>'''
def band(sid, title, intro, inner, cls=''):
    head = f'<div class="head"><h2 id="{sid}">{title}</h2>' + (f'<p>{intro}</p>' if intro else '') + '</div>'
    return f'<section class="band{cls}"><div class="w">{head}{inner}</div></section>'
body = band('能做什么', '能做什么', '遇到不认识的词，比如 GIL、节点图、Lua，可以查<a href="glossary.html">名词解释</a>。', '''<div class="grid">
<a class="card" href="tutorials/tic-tac-toe.html"><b>从一句话做出小游戏</b><span>说清怎么玩、怎么操作、什么时候算赢，AI 做出能试玩的第一版，之后接着改。</span></a>
<a class="card" href="tutorials/node-graph.html"><b>写节点图</b><span>说出想要的效果，比如「踩到机关 3 秒后开门」。AI 查好要用的节点，连好图，转成能导入编辑器的文件。</span></a>
<a class="card" href="tutorials/lua-errors.html"><b>修好脚本报错</b><span>脚本报错时，AI 告诉你是第几行、为什么错，改好后再检查一遍。</span></a>
<a class="card" href="tutorials/gil-review.html"><b>改已有的关卡</b><span>AI 先读你的关卡，说清打算改哪里。你同意后，它把改好的版本存成新文件，原文件不动。</span></a>
<a class="card" href="tutorials/png-assets.html"><b>把图片做成界面素材</b><span>把一张图片做成游戏界面里的图标或小动画，先看预览，满意了再用。</span></a>
<a class="card" href="faq.html#知识库"><b>随时提问</b><span>节点怎么用、Lua 怎么写、平台有什么限制，直接问就行，不用先建工程。</span></a>
</div>''')
body += band('效果', '做出来的样子', '下面都是插件实际做出来的结果。点卡片可以看是怎么做的。', f'''<div class="grid">
<a class="card demo" href="tutorials/png-assets.html"><div class="media"><img src="img/kingfisher-comparison.png" width="668" height="309" alt="同为 96 × 96 的翠鸟三种做法：3350 个矩形逐像素重绘、240 个矩形拟合、115 个文本框挂载 Lua 实绘；下排放大同一处鸟翼。" loading="lazy"></div>
<div class="body"><b>图片变成界面图标</b><span>一只翠鸟胸针，用 115 个文本框拼出来。翅膀上的金线和鸟嘴都还清楚，比用 240 个方块拼得更好。</span></div></a>
<a class="card demo" href="tutorials/png-assets.html#动画"><div class="media"><img src="img/kingfisher-motion.webp" width="492" height="221" alt="左侧为 96 × 96 的翠鸟，右侧四倍放大主翼。暖白高光沿金边滑向翼根，稍停后回到翼尖。" loading="lazy"></div>
<div class="body"><b>给图标加动画</b><span>让一道高光沿着翅膀的金边来回滑动。</span></div></a>
<a class="card demo" href="tutorials/lua-errors.html"><div class="media"><pre><code><span class="c">-- 第 3 行：少了一个 end</span>
local function on_click()
    print("clicked")
<ins>end</ins>

<span class="c">-- 这里要填 false，不是文字 "false"</span>
script:EnableUpdate(<del>"false"</del><ins>false</ins>)</code></pre></div>
<div class="body"><b>修好脚本报错</b><span>少写了 end、参数类型填错，AI 都能找出来，并直接给出改好的代码。</span></div></a>
</div>''', ' alt')
body += band('准备', '开始前你需要', '三样东西，缺一样都用不起来。', '''<div class="grid">
<div class="card"><b>1. 一台 Windows 电脑</b><span>64 位的 Windows，再装上 Node.js 和 uv 两个免费小工具。Mac 和 Linux 上 AI 只能查资料，不能帮你生成或修改文件。 <a href="install.html#准备">怎么装</a></span></div>
<div class="card"><b>2. 一个 AI 客户端</b><span>ChatGPT/Codex、Claude 或 DeepSeek Harness（DSH）选一个。Claude 要用 Claude Code 或 Cowork，网页聊天只能查资料。其他支持插件的客户端也能用，见<a href="install.html#更多">更多客户端</a>。</span></div>
<div class="card"><b>3. 千星奇域编辑器</b><span>AI 做好的文件要导入编辑器，再进游戏试玩。最后好不好玩，还是要你自己玩过才知道。</span></div>
</div>''')
TABS = [('chatgpt', 'ChatGPT/Codex'), ('claude', 'Claude'), ('dsh', 'DSH')]
tabs = ''.join(f'<button type="button" role="tab" id="t-{i}" aria-controls="p-{i}" aria-selected="false">{n}</button>' for i, n in TABS) + '<button type="button" role="tab" id="t-more" aria-controls="p-more" aria-selected="false">更多</button>'
panels = ''.join(f'<div class="tp" role="tabpanel" id="p-{i}" aria-labelledby="t-{i}"><h3>{n}</h3>{steps}</div>' for i, n, _, steps, _ in MAIN)
panels += f'''<div class="tp" role="tabpanel" id="p-more" aria-labelledby="t-more"><h3>更多客户端</h3><p class="plain">{MORE_NAMES}，以及其他兼容 Agent Plugins 的客户端，都能装这个插件。每个客户端的步骤见<a href="install.html#更多">安装页</a>。</p>
<p class="plain">客户端只能导入文件的话，<a href="{ZIP}">下载 ZIP</a>，直接导入，或者解压后选有 <code>plugin.json</code> 的文件夹。</p></div>'''
body += band('安装', '安装', f'选你用的 AI 客户端。装好后开一个新对话就能用。装之前先确认电脑上有 <a href="install.html#准备">Node.js 和 uv</a>，装不上看<a href="install.html#装不上">这里</a>。',
    f'<div class="itabs"><div class="tl" role="tablist" aria-label="选择 AI 客户端">{tabs}</div>{panels}</div>', ' alt')
body += band('怎么开始', '三种开始方式', '装好之后，按你现在想做的事选一种。可以直接复制下面的话发给 AI，再改成你自己的情况。', f'''<div class="grid">
<div class="card"><b>先问怎么做</b><span>还没建工程也能问：该用哪些节点、Lua 怎么写、有什么限制。</span>{q('我想让玩家踩到机关后过 3 秒再开门，节点图该怎么连？有哪些容易踩的坑？')}</div>
<div class="card"><b>从零做一个小游戏</b><span>新建一个空文件夹，在 AI 客户端里打开它，再说清玩法和操作。</span>{q('做一个两个人在同一屏幕轮流下的井字棋。三子连线获胜，下满可平局，结束后能再来一局。给我试玩，并保留可编辑的工程。')}</div>
<div class="card"><b>改自己的关卡</b><span>打开关卡所在的文件夹，说想改哪里。AI 先给你看修改计划，你确认后它另存一份，原文件不动。</span>{q('我这关玩家走到终点有时候不算通关，帮我找找是哪里出了问题，改好后另存一份给我。')}</div>
</div>''')
body += band('常见问题', '还有疑问？', '会不会改坏关卡、支不支持 Mac、要不要联网、是不是官方插件……都在常见问题里。', '<div class="btns"><a class="btn" href="faq.html">看常见问题</a><a class="btn ghost" href="glossary.html">名词解释</a></div>', ' alt cta')
ld_app = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "千星奇域开发插件",
          "alternateName": ["千星奇域插件", "Miliastra Wonderland", "dsh-miliastra-wonderland"],
          "description": "面向原神「千星奇域」创作者的开源 AI 开发插件，可在 " + CLIENT_LIST + "中使用：查节点和 Lua API、写节点图、排查 Lua 报错、审阅关卡 GIL、制作界面素材。",
          "applicationCategory": "DeveloperApplication", "operatingSystem": "Windows x64",
          "license": "https://www.gnu.org/licenses/gpl-3.0.html", "isAccessibleForFree": True,
          "offers": {"@type": "Offer", "price": "0", "priceCurrency": "CNY"},
          "url": BASE, "codeRepository": GH, "downloadUrl": GH + "/releases/latest", "inLanguage": "zh-CN",
          "sameAs": [GH, NPM]}
ld_site = {"@context": "https://schema.org", "@type": "WebSite", "name": "千星奇域插件",
           "alternateName": ["千星奇域开发插件", "Miliastra Wonderland"], "url": BASE, "inLanguage": "zh-CN"}
urls.append(page('index.html', '千星奇域插件：用 AI 制作和开发原神千星奇域关卡',
    '千星奇域插件（千星奇域开发插件）是开源的 AI 开发工具，可在 ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH）等客户端中使用：用中文让 AI 制作关卡原型、写节点图、排查 Lua 报错、审阅关卡 GIL、制作界面素材。',
    body, hero=hero, ld=[ld_site, ld_app]))

# ---------- 安装 ----------
def srcs(docs): return '<p class="src">官方说明：' + ' · '.join(f'<a href="{u}">{t}</a>' for u, t in docs) + '</p>' if docs else ''
cl = '<ul class="cl">' + ''.join(f'<li><a href="#{i}"><b>{n}</b><span>{sub}</span></a></li>' for i, n, sub, _, _ in MAIN) + \
     '<li><a class="dash" href="#更多"><b>更多</b><span>' + MORE_NAMES.replace('、', ' · ') + ' 等</span></a></li></ul>'
blocks = ''.join(f'<section class="client" id="{i}"><h3>{n}</h3>{steps}{srcs(docs)}</section>' for i, n, _, steps, docs in MAIN)
more = ''.join(f'<details class="client" id="{i}"><summary><b>{n}</b></summary>{steps}{srcs([doc] if doc else [])}</details>' for i, n, steps, doc in MORE)
body = f'''<p class="lead">三步：准备好电脑，在你的 AI 客户端里装上插件，开一个新对话确认能用。</p>
<h2 id="客户端">支持的客户端</h2>
<p>主要支持下面三家，每次发新版都会实际装一遍、调用一遍工具。其他支持插件的客户端见「更多」。</p>
{cl}
<p class="note">要让 AI 生成和修改文件，客户端得能运行电脑上的工具（本地 MCP）。只能网页聊天的，比如 Claude 网页版、DeepSeek 网页版，只能用插件里的资料回答问题。</p>
<h2 id="准备">先准备电脑</h2>
<p>插件的工具在你自己的电脑上运行，需要一台 64 位 Windows 电脑，再装两个免费的小工具。都装过的话可以跳过。</p>
<ol class="steps">
<li><b>装 Node.js</b>到 <a href="https://nodejs.org/zh-cn/download">Node.js 官网</a>下载 LTS 版安装，要 22 或更新的版本；用 DSH 的话要 24.9 或更新。也可以在 PowerShell 里运行：{cmd('winget install OpenJS.NodeJS.LTS')}</li>
<li><b>装 uv</b>uv 会自动帮插件准备好 Python，你不用自己装 Python。在 PowerShell 里运行：{cmd('powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"')}<a href="https://docs.astral.sh/uv/getting-started/installation/">uv 安装说明</a></li>
<li><b>重新打开 AI 客户端</b>刚装的工具要重开客户端才认得到。第一次用插件时，uv 会下载需要的组件，要联网，可能等一两分钟。</li>
</ol>
<h2 id="步骤">安装步骤</h2>
{blocks}
<h2 id="更多">更多客户端</h2>
<p>下面这些客户端支持同一个插件标准（Agent Plugins），也能装上千星奇域插件。没有逐一实测，菜单名称以客户端自己的说明为准。点开看步骤。</p>
{more}
<h2 id="zip">下载 ZIP 安装</h2>
<p>客户端不支持从 GitHub 添加，或者你想固定用某个版本：到<a href="{ZIP}">下载页</a>下载 <b>Agent Plugins Windows x64 ZIP</b>。客户端能导入 ZIP 就直接导入；只能选文件夹的话，解压到一个单独的文件夹，选里面有 <code>plugin.json</code> 的那一层。</p>
<p>想用 PowerShell 一键安装并登记到 Codex 或 Claude Code，见<a href="{BLOB}docs/installation.md#用-powershell-安装本地-zip">安装指南</a>。</p>
<h2 id="确认">装好后确认一下</h2>
<p>开一个新对话，直接问：</p>
{q('检查一下千星奇域插件能不能用：工具连上了没有，Python 和工程文件夹都准备好了吗？')}
<p>AI 会运行插件的自检，告诉你哪些正常、哪些还缺。用 DSH 的话，也可以在对话框里输入 <code>/miliastra-check</code>，不用等 AI 回复就能看到结果。</p>
<h2 id="更新">更新和卸载</h2>
<ul><li><b>从市场或 GitHub 装的</b>：在客户端的插件页更新或卸载。更新后开一个新对话。</li>
<li><b>DSH</b>：打开插件详情，检查并安装新版本。</li>
<li><b>ZIP 装的</b>：下载新版 ZIP 重新导入。旧版文件夹先别删，新版有问题还能换回去。</li></ul>
<p>卸载插件不会动你的工程文件夹。没有指定输出文件夹的话，做好的文件存在插件自己的数据目录里，卸载前先把要留的复制出来。</p>
<h2 id="装不上">装不上或用不了</h2>
<div class="scroll"><table><thead><tr><th>看到的情况</th><th>先试试</th></tr></thead><tbody>
<tr><td>插件列表里找不到</td><td>核对粘贴的地址是 <code>{REPO}</code>，确认市场已经添加成功。</td></tr>
<tr><td>装好了，但 AI 说调用不了工具</td><td>确认插件已启用，开一个新对话。还不行就按上面「装好后确认一下」问 AI，或看客户端日志里的报错。</td></tr>
<tr><td>提示 Node.js 版本太低，或找不到 uv</td><td>回到<a href="#准备">先准备电脑</a>装好，再<b>完全关掉</b>客户端重开。</td></tr>
<tr><td>第一次启动等太久、超时</td><td>第一次要下载组件。等一会儿再开新对话试一次；网络慢的话见<a href="{BLOB}docs/runtime-environment.md#使用-pypi-镜像">使用国内镜像</a>。</td></tr>
<tr><td>日志里有 <code>[runtime.xxx]</code> 这样的代码</td><td>按代码查<a href="{BLOB}docs/troubleshooting.md#按报错代码查">报错对照表</a>。</td></tr>
</tbody></table></div>
<p>还是不行，到 GitHub <a href="{GH}/issues/new/choose">反馈问题</a>，附上自检结果和报错原文。</p>'''
urls.append(page('install.html', '安装千星奇域插件：ChatGPT/Codex、Claude、DeepSeek Harness（DSH）',
    '千星奇域开发插件安装教程：准备 Node.js 和 uv，在 ChatGPT/Codex、Claude、Claude Code、DeepSeek Harness（DSH）里安装，以及 VS Code、Cursor、Kiro 等更多客户端和 ZIP 安装，装好后自检和常见问题。',
    body, h1='安装千星奇域插件', crumbs=[('', '首页')],
    toc=[('客户端', '支持的客户端'), ('准备', '先准备电脑'), ('步骤', '安装步骤'), ('更多', '更多客户端'), ('zip', '下载 ZIP 安装'), ('确认', '装好后确认一下'), ('更新', '更新和卸载'), ('装不上', '装不上或用不了')]))

# ---------- 名词解释 ----------
terms = [
 ('千星奇域', '千星奇域', '原神里的关卡创作玩法。玩家可以用官方编辑器自己做关卡和小游戏，发布给别人玩。'),
 ('编辑器', '千星奇域编辑器', '官方用来做关卡的电脑程序。插件做好的文件，最后都要导入这里，再进游戏试玩。'),
 ('AI客户端', 'AI 客户端', '你和 AI 聊天用的软件，比如 ChatGPT/Codex、Claude、DeepSeek Harness（DSH）。插件装在它里面。'),
 ('插件', '插件', '装进 AI 客户端的扩展。装上以后，AI 才能用你电脑上的工具：查千星奇域的资料，读写你的关卡文件。'),
 ('工程', '工程（工程文件夹）', '放关卡文件的文件夹。AI 只能读写你允许它访问的文件夹，这一步叫「授权」。从零开始做的话，新建一个空文件夹就行。'),
 ('GIL', 'GIL 文件', '整个关卡的文件，扩展名是 .gil，可以导入千星奇域编辑器。AI 改关卡时改的就是它。'),
 ('GIA', 'GIA 文件', '单独的一份资源，扩展名是 .gia，比如一张节点图。导入编辑器后，挂到关卡里的某个物体上。'),
 ('节点图', '节点图', '编辑器里用「连线」写游戏逻辑的方式。每个方块叫一个节点，用线把它们连起来，比如「玩家进入区域 → 等 3 秒 → 打开门」。'),
 ('端口', '端口', '节点上接线的口，分输入和输出。接错了，节点图就运行不对。'),
 ('Graph-Code', 'Graph Code', '用文字写节点图的方式。AI 先用文字写好节点图，再由插件转换成编辑器能导入的 GIA 文件。你一般不用看它。'),
 ('Lua', 'Lua', '一种编程语言。千星奇域里用它写界面脚本，比如「按钮被点了以后做什么」。'),
 ('API', 'Lua API', '编辑器提供给 Lua 脚本的现成功能，每个功能要求填的东西（参数）都有规定。比如该填 false 的地方写成了 "false"，就会出错。'),
 ('控件', '控件', '游戏界面上的一个元素，比如一个文本框、一个矩形、一张图片。一个界面能放的控件数量有上限。'),
 ('修改计划', '修改计划', 'AI 改关卡之前，先列出「打算改哪里、从什么改成什么」。你看过并同意后，它才会动手。'),
 ('另存', '另存', '把改好的关卡存成一个新文件，原来的文件保持不变。改坏了也能回到原来的版本。'),
 ('软件预览', '软件预览', '不用打开编辑器，插件在电脑上模拟一遍，先给你看大概的样子。真正的效果仍要导入编辑器、进游戏确认。'),
 ('Skill', 'Skill', '插件里写给 AI 看的说明书，告诉它千星奇域的规则和做事步骤。'),
 ('MCP', 'MCP', 'AI 客户端调用电脑上工具的一种通用方式。正常安装插件不用管它，只有手动接入其他客户端时才会用到。'),
 ('DSH', 'DSH', 'DeepSeek Harness 的简称，一个能装插件的 AI 客户端。'),
 ('Agent-Plugins', 'Agent Plugins', '一种通用的 AI 插件格式。按这个格式做的插件，在 Cursor、VS Code、Kiro 等支持它的客户端里都能装。千星奇域插件就是按它做的。'),
 ('Node.js', 'Node.js 和 uv', '插件在你电脑上运行要用到的两个免费工具。Node.js 负责启动插件，uv 负责准备 Python。装一次就行。'),
]
body = '<p class="lead">用插件时常会看到这些词。不用一次记住，遇到了再回来查。</p><dl class="faq">' + ''.join(
    f'<dt id="{i}">{t}</dt><dd>{d}</dd>' for i, t, d in terms) + '</dl><p>还有看不懂的地方，可以到 GitHub 上<a href="' + GH + '/discussions">提问</a>。</p>'
ld_terms = {"@context": "https://schema.org", "@type": "DefinedTermSet", "name": "千星奇域开发常用名词", "hasDefinedTerm": [
    {"@type": "DefinedTerm", "name": t, "description": d} for _, t, d in terms]}
urls.append(page('glossary.html', '名词解释：GIL、GIA、节点图、Lua 是什么 · 千星奇域开发插件', '千星奇域开发常用名词解释：GIL 和 GIA 文件、节点图和端口、Lua 和 Lua API、控件、修改计划、另存、Skill、MCP 分别是什么意思。', body, h1='名词解释', ld=[ld_terms], crumbs=[('', '首页')], toc=[(i, t) for i, t, _ in terms]))

# ---------- FAQ ----------
faqs = [
 ('ai', '不会写代码，能用 AI 做千星奇域关卡吗？', '能。你用中文说清想做什么、想改哪里，代码由 AI 来写和检查。你要做的是：说清楚想要什么，看一眼 AI 的修改计划，把做好的文件导入编辑器，进游戏试玩。', [('ai.html', '看看完整流程')]),
 ('名词', 'GIL、GIA、节点图、Lua 这些词是什么意思？', 'GIL 是整个关卡的文件，GIA 是单独的一份资源（比如一张节点图），节点图是用连线写游戏逻辑的方式，Lua 是写界面脚本的编程语言。', [('glossary.html', '名词解释')]),
 ('客户端', '支持哪些 AI 客户端？', '主要支持 ChatGPT/Codex、Claude/Claude Code 和 DeepSeek Harness（DSH），每次发版都会实测。VS Code（GitHub Copilot）、Cursor、Kiro、Google Antigravity、智谱 ZCode 等支持 Agent Plugins 插件标准的客户端也能安装。网页聊天（比如 Claude 网页版）只能查资料，不能处理文件。', [('install.html#更多', '更多客户端的安装步骤')]),
 ('准备', '安装前电脑要准备什么？', '一台 64 位 Windows 电脑，装好 Node.js（22 或更新，DSH 要 24.9 或更新）和 uv。uv 会自动准备 Python，你不用自己装 Python。', [('install.html#准备', '一步步准备')]),
 ('装好了吗', '怎么知道插件装好了？', '开一个新对话，问 AI「检查一下千星奇域插件能不能用」。它会运行插件的自检，告诉你哪些正常、哪些还缺。DSH 里也可以直接输入 /miliastra-check。', [('install.html#确认', '装好后确认')]),
 ('dsh', 'DSH 怎么安装千星奇域插件？', '在 DeepSeek Harness 里打开「插件 → 添加插件」，输入 dsh-miliastra-wonderland，装好后点「立即启用」。DSH 0.3 需要插件 1.4.5 或更新的版本。', [('dsh.html', 'DSH 安装与使用')]),
 ('节点图', '能用 AI 写千星奇域节点图吗？', '能。说出想要的效果，AI 会查好要用的节点，连好图，检查接线，再转成能导入编辑器的 GIA 文件。要放进已有关卡时，会先给你看修改计划。', [('tutorials/node-graph.html', '用 AI 写节点图')]),
 ('lua', 'Lua 脚本报错怎么办？', '把脚本交给 AI。它会告诉你是第几行、为什么错，给出改好的代码，再检查一遍确认没问题。', [('tutorials/lua-errors.html', '修好 Lua 报错')]),
 ('安全', '会不会改坏我的关卡？', '不会直接改你的原文件。AI 先给出修改计划，你同意后，它把改好的版本存成一个新文件，并自动核对：原文件没被动过，新文件只改了计划里的地方。导入编辑器前，还是建议你自己再看一眼。', [('tutorials/gil-review.html', '安全地改关卡')]),
 ('mac', '支持 Mac 吗？需要联网吗？', '完整功能只支持 64 位 Windows。在 Mac 或 Linux 上，AI 只能查插件里的资料，不能生成或修改文件。第一次启动时 uv 要下载组件，需要联网，之后查资料可以不联网。AI 客户端本身是否要联网，看各家的规定。', [(BLOB + 'docs/installation.md#运行要求', '详细运行要求')]),
 ('知识库', '不建工程，能直接问节点和 Lua 吗？', '能。节点有哪些输入输出、Lua 功能怎么调用、平台有什么限制，都可以直接问。有少数平台资料插件里只存了官方链接，AI 会把链接给你，细节要点开原文看。', []),
 ('mcp', '我用的客户端不在列表里，能用吗？', '支持 Agent Plugins 插件标准的，按安装页「更多客户端」的方法装：填 GitHub 地址，或导入 ZIP。只支持本地 MCP、不支持插件的客户端，也可以手动接入插件自带的 MCP 服务，这一步需要一些技术基础。', [(BLOB + 'docs/mcp.md', '手动接入说明')]),
 ('隐私', '我的关卡文件会被上传吗？', '插件的工具在你自己的电脑上运行，只读写你允许的文件夹，不会把文件传给插件作者。不过 AI 在对话里读到的内容（比如它查看的文件片段）会发给你所用 AI 客户端的服务商，按那家的隐私规则处理。', []),
 ('预览', '软件预览和游戏里看到的不一样怎么办？', '软件预览是插件在电脑上模拟出来的，用来先看个大概。字体、帧率和真实贴图以游戏里为准。把游戏里看到的情况描述给 AI，或附上截图，让它按实际效果再调。', [('glossary.html#软件预览', '什么是软件预览')]),
 ('更新', '插件怎么更新？', '从市场或 GitHub 装的，在客户端的插件页更新；DSH 在插件详情里检查新版本；ZIP 装的下载新版重新导入。更新后开一个新对话。', [('install.html#更新', '更新和卸载')]),
 ('官方', '是官方插件吗？收费吗？', '不是官方插件，是社区做的开源项目（GPL-3.0 许可），插件本身免费。你用的 AI 客户端按它自己的方式收费。', []),
]
def links(ls):
    ls = [l for l in ls if l[1]]
    return (' <a href="' + ls[0][0] + '">' + ls[0][1] + '</a>') if ls else ''
body = '<p class="lead">关于千星奇域开发插件最常被问到的问题。没找到答案的话，可以在 GitHub 上<a href="' + GH + '/discussions">提问</a>。</p><dl class="faq">' + ''.join(
    f'<dt id="{i}">{qq}</dt><dd>{html.escape(a)}{links(l)}</dd>' for i, qq, a, l in faqs) + '</dl>'
ld_faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": qq, "acceptedAnswer": {"@type": "Answer", "text": a}} for _, qq, a, _ in faqs]}
urls.append(page('faq.html', '常见问题：千星奇域 AI 开发插件', '千星奇域开发插件常见问题：不会写代码能不能用 AI 做千星奇域关卡、支持哪些 AI 客户端、安装前要准备什么、怎么确认装好了、会不会改坏关卡、关卡文件会不会被上传。', body, h1='常见问题', ld=[ld_faq], crumbs=[('', '首页')], toc=[(i, qq) for i, qq, _, _ in faqs]))


# ---------- AI 制作与开发 ----------
body = f'''<p class="lead">装上插件后，ChatGPT/Codex、Claude 或 DeepSeek Harness（DSH）里的 AI 就能用你电脑上的工具：查千星奇域的资料，写节点图和脚本，检查和修改关卡文件。你用中文说想做什么，它来动手。</p>
<h2 id="分工">AI 做什么，你做什么</h2>
<div class="grid">
<div class="card"><b>AI 负责</b><span>查节点和 Lua 的真实用法，写节点图和脚本，按报错修好；改关卡前先列出修改计划，你同意后另存新文件并自动核对；把图片做成界面素材；不开编辑器先给你看预览。</span></div>
<div class="card"><b>你负责</b><span>说清想做什么、想改哪里；看一眼修改计划，同意了再让它动手；把做好的文件导入编辑器，进游戏试玩，决定留什么、改什么。</span></div>
</div>
<h2 id="流程">从一句话到能导入的关卡</h2>
<ol class="steps">
<li><b>安装插件</b>准备一台 64 位 Windows 电脑，装好 Node.js 和 uv，再在你的 AI 客户端里装上插件。ChatGPT/Codex、Claude 从插件市场装，DSH 按包名装，其他客户端填 GitHub 地址或导入 ZIP。 <a href="install.html">安装步骤</a></li>
<li><b>打开一个文件夹</b>从零开始做，就新建一个空文件夹；改已有的关卡，就打开放着关卡文件（GIL）的文件夹。AI 客户端会问你是否允许访问，选允许。</li>
<li><b>用一句话说清玩法</b>写明谁来玩、怎么操作、什么时候算赢、结束后怎么办。说得越具体，第一版越接近你想要的。
{q('帮我做一个同屏双人井字棋。X 先手，两个人用鼠标轮流落子。三子连线获胜，下满还没连线就平局。我要能再来一局，也要能接着改规则。')}</li>
<li><b>等 AI 做好并检查</b>节点图会先检查接线再转换，脚本会先查语法再核对用法。要改已有关卡时，它会先给你看修改计划，你同意后才另存新文件，原文件不动。</li>
<li><b>导入编辑器试玩</b>把做好的 GIL 或 GIA 文件导入千星奇域编辑器，进游戏玩一遍。游戏里的显示效果和流畅度，要你自己看过才算数。</li>
</ol>
<figure class="shot"><img src="img/tic-tac-toe.png" width="1600" height="900" alt="用插件做出的同屏双人井字棋：X 在第一行获胜，棋盘下方有「再来一局」按钮。" loading="lazy"><figcaption>上面那句话做出的井字棋，来自插件的软件回放截图。 <a href="tutorials/tic-tac-toe.html">完整教程</a></figcaption></figure>
<h2 id="例子">还能让 AI 做这些</h2>
<div class="rows">''' + ''.join(f'<a class="row" href="tutorials/{f}"><b>{t}</b><span>{d}</span></a>' for f, t, d in [
 ('tic-tac-toe.html', '做小游戏原型', '一句话做出能试玩的第一版，再改规则、放进别的关卡。'),
 ('node-graph.html', '写节点图', '说出想要的效果，AI 连好图，转成能导入的文件。'),
 ('lua-errors.html', '修好 Lua 报错', '找到出错的那一行，改好后再检查一遍。'),
 ('gil-review.html', '改已有的关卡', '先看修改计划，同意后另存新文件，原文件不动。'),
 ('png-assets.html', '把图片做成界面素材', '做成图标或小动画，先看预览再决定。'),
]) + f'''</div>
<h2 id="限制">开始前要知道的</h2>
<ul>
<li>完整功能只支持 64 位 Windows。在 Mac 或 Linux 上，AI 只能查资料，不能生成或修改文件。</li>
<li>这是社区做的开源插件，不是官方的，插件本身免费；AI 客户端按它自己的方式收费。</li>
<li>插件不会直接改你的原关卡文件，但导入编辑器前，还是建议你自己再看一眼。</li>
</ul>
<p>看不懂的词可以查<a href="glossary.html">名词解释</a>，其他问题见<a href="faq.html">常见问题</a>。</p>'''
urls.append(page('ai.html', '千星奇域 AI 制作与开发：用 AI 做原神千星奇域关卡的完整流程',
    '用千星奇域插件让 AI 制作和开发原神千星奇域关卡：AI 查节点和 Lua、写节点图、修 Lua 报错、按计划另存关卡，你负责说清玩法、确认修改和在编辑器里试玩。',
    body, h1='用 AI 制作和开发千星奇域关卡', crumbs=[('', '首页')]))

# ---------- DSH ----------
body = f'''<p class="lead">如果你用的是 DeepSeek Harness（DSH），按包名就能装上千星奇域开发插件。装好后，在对话里就能查节点和 Lua、写节点图、检查和修改关卡文件。</p>
<h2>安装</h2>
<ol class="steps"><li><b>打开插件页</b>在 DeepSeek Harness 里打开「插件 → 添加插件」。</li>
<li><b>输入包名</b>在「包名或地址」里粘贴 <code>dsh-miliastra-wonderland</code>，点安装。</li>
<li><b>启用</b>装好后点「立即启用」，然后开一个新对话。</li></ol>
<p>DSH 0.3 需要插件 1.4.5 或更新的版本。以前用 GitHub 地址装过的，先把旧的卸载，再按包名重新装。 <a href="{NPM}">npm 包页面</a></p>
<h2>电脑要求</h2>
<ul><li>64 位 Windows 电脑。</li><li>装好 Node.js 24.9 或更新的版本（DSH 自己也需要它）。没有的话，到 Node.js 官网下载安装即可。</li><li>装好 uv。插件用它自动准备 Python，你不用自己装 Python。第一次准备时要联网。 <a href="install.html#准备">Node.js 和 uv 怎么装</a></li></ul>
<p><a href="{BLOB}docs/installation.md#运行要求">完整运行要求</a></p>
<h2>开始用</h2>
<p>只是提问（节点怎么用、Lua 怎么写）的话，直接问就行。要让 AI 生成或修改文件，先在对话里选择你的工程文件夹，并允许它访问。</p>
<ul><li><b>改关卡</b>：告诉 AI 关卡文件和要改的地方。它先给你看修改计划，同意后另存一份，原文件不动。 <a href="tutorials/gil-review.html">教程</a></li>
<li><b>做节点图</b>：说出想要的效果，AI 连好图，检查后转成能导入的 GIA 文件。 <a href="tutorials/node-graph.html">教程</a></li>
<li><b>修脚本、做界面</b>：把报错的 Lua 脚本交给 AI 修；或者把图片做成界面图标和小动画。 <a href="tutorials/lua-errors.html">Lua 教程</a> · <a href="tutorials/png-assets.html">素材教程</a></li></ul>
<h2>装好了却用不了</h2>
<p>在 DSH 的对话框里输入 <code>/miliastra-check</code>，会显示插件的自检结果，哪里出了问题一看就知道。提示「插件与当前版本不兼容」的话，先在插件详情里看装的是哪个版本：1.4.4 及更早的版本没法在 DSH 0.3 上用，更新到最新版即可。 <a href="{BLOB}docs/troubleshooting.md">常见报错</a></p>
'''
dsh_faqs = [
 ('dsh-版本', '千星奇域插件支持哪些 DSH 版本？', '支持 DSH 0.2.2-rc.5 及以上、0.4 以下的版本。每次更新都会在 DSH 0.2.2-rc.5、0.2.3-alpha.2 和 0.3.0-rc.1 上实际安装测试。DSH 0.3 需要插件 1.4.5 或更新的版本。'),
 ('dsh-包名', 'DSH 千星奇域插件的包名是什么？', 'dsh-miliastra-wonderland。在 DeepSeek Harness 里按这个名字安装就行，不用填 GitHub 地址。'),
 ('dsh-更新', '在 DSH 里怎么更新千星奇域插件？', '打开插件详情，检查并安装新版本。以前用 GitHub 地址装的，先卸载旧的，再按包名重新安装并启用。'),
 ('dsh-区别', '在 DSH 里用和在 ChatGPT/Codex、Claude 里用有什么不同？', '能做的事完全一样。区别只在安装方式：DSH 按包名安装，其他客户端从插件市场安装。另外 DSH 可以输入 /miliastra-check 直接看自检结果。'),
]
body += '<h2 id="dsh-常见问题">DSH 常见问题</h2><dl class="faq">' + ''.join(
    f'<dt id="{i}">{qq}</dt><dd>{html.escape(a)}</dd>' for i, qq, a in dsh_faqs) + '</dl>'
body += '<p>想先了解 AI 能帮你做到哪一步，看<a href="ai.html">千星奇域 AI 制作与开发</a>。</p>'
ld_dsh = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": qq, "acceptedAnswer": {"@type": "Answer", "text": a}} for _, qq, a in dsh_faqs]}
urls.append(page('dsh.html', 'DSH 千星奇域插件：在 DeepSeek Harness 中安装原神千星奇域开发插件', 'DSH 千星奇域插件安装和使用：在 DeepSeek Harness 中输入包名 dsh-miliastra-wonderland 并启用，然后用中文查节点、写节点图、修 Lua、改关卡。附支持的 DSH 版本和更新方法。', body, h1='在 DeepSeek Harness（DSH）中使用千星奇域插件', ld=[ld_dsh], crumbs=[('', '首页'), ('install.html', '安装')]))

# ---------- tutorials ----------
TUT = [
 ('tic-tac-toe.html', '从一句话做出千星奇域井字棋', '一句话做出能试玩的双人井字棋，再改先手、放进别的关卡。', ['一个空文件夹', '接进大厅时：大厅的 GIL']),
 ('node-graph.html', '用 AI 写千星奇域节点图', '说出想要的效果，AI 查节点、连好图，转成能导入编辑器的文件。', ['想要的效果', '放进关卡时：你的 GIL']),
 ('lua-errors.html', '千星奇域 Lua 报错怎么修', '找到出错的那一行和原因，改好后再检查一遍。', ['报错的 Lua 文件，或两行示例代码']),
 ('gil-review.html', '安全地修改千星奇域关卡', '先看修改计划，同意后另存新文件，原文件一点不动。', ['示例关卡 entrance.gil（可下载）']),
 ('png-assets.html', '把图片做成千星奇域界面素材', '把图片做成界面图标或小动画，先看预览再决定。', ['一张 PNG 图片', '界面还能放多少个控件']),
]
body = '<p class="lead">每篇都告诉你两件事：发什么话给 AI，以及你应该看到什么。开始前先<a href="../install.html">装好插件</a>；看不懂的词可以查<a href="../glossary.html">名词解释</a>。</p><div class="rows">' + ''.join(
    f'<a class="row" href="{f}"><b>{t}</b><span>{d}</span><span class="prep">' + ''.join(f'<i>{x}</i>' for x in prep) + '</span></a>' for f, t, d, prep in TUT) + f'''</div>
<div class="more">不知道从哪篇开始，先看<a href="../ai.html">千星奇域 AI 制作与开发</a>。想看更技术的版本（工具参数、命令行复现），见 GitHub 上的<a href="{BLOB}samples/creator-demos/README.md">创作者教程</a>。</div>'''
urls.append(page('tutorials/index.html', '千星奇域开发教程：用 AI 做关卡、节点图和 Lua', '千星奇域开发插件教程：从一句话做井字棋、用 AI 写节点图、修好 Lua 报错、安全地修改关卡、把图片做成界面素材。', body, h1='千星奇域开发教程', crumbs=[('', '首页')]))

def tut(fname, h1, desc, body, src):
    k = [t[0] for t in TUT].index(fname)
    pn = ''
    if k > 0: pn += f'<a class="pv" href="{TUT[k-1][0]}"><small>← 上一篇</small>{TUT[k-1][1]}</a>'
    if k < len(TUT) - 1: pn += f'<a class="nx" href="{TUT[k+1][0]}"><small>下一篇 →</small>{TUT[k+1][1]}</a>'
    prep = '<p class="note">准备：' + '；'.join(TUT[k][3]) + '。</p>'
    m = re.match(r'\s*(<p class="lead">.*?</p>)', body, re.S)
    body = (m.group(1) + prep + body[m.end():]) if m else prep + body
    body += f'<nav class="pn" aria-label="上一篇和下一篇">{pn}</nav>'
    body += f'<div class="more">想看更技术的版本（工具参数、命令行复现），见 GitHub 上的<a href="{BLOB}{src}">原教程</a>。<br>另见：<a href="../ai.html">千星奇域 AI 制作与开发</a> · <a href="../glossary.html">名词解释</a> · <a href="../faq.html">常见问题</a></div>'
    urls.append(page('tutorials/' + fname, h1 + ' · 千星奇域开发插件', desc, body, h1=h1, crumbs=[('', '首页'), ('tutorials/', '教程')]))

tut('tic-tac-toe.html', '从一句话做出千星奇域井字棋', '用千星奇域开发插件，一句话做出能试玩的同屏双人井字棋关卡，再改先手、放进已有的大厅。', f'''
<p class="lead">装好插件后，新建一个空文件夹，在 AI 客户端里打开它，然后用一句话说清玩法。</p>
<h2>做出来给我玩</h2>
{q('帮我做一个同屏双人井字棋。X 先手，两个人用鼠标轮流落子。三子连线获胜，下满还没连线就平局。我要能再来一局，也要能接着改规则。')}
<p>AI 会先建好棋盘的工程，再生成关卡文件 <code>level.gil</code>。如果你的 AI 客户端能运行命令，还可以让它打开一个试玩窗口：点格子落子，已经下过的格子不能再下，赢的一方连成的三格会变色，点「再来一局」清空棋盘。</p>
<figure class="shot"><img src="../img/tic-tac-toe.png" width="1600" height="900" alt="X 在第一行获胜，棋盘下方有「再来一局」按钮。" loading="lazy"><figcaption>第一版的软件回放截图。试玩窗口只能在 Windows 上打开。</figcaption></figure>
<h2>改一下，其他照旧</h2>
{q('把先手换成 O。保留棋盘外观、配色、胜负规则和重开按钮。第一版留着，我想用同样的走法比较。')}
<p>AI 只改「谁先下」这一处，另存成第二版。两版按同样的顺序落子：第一版显示「X 获胜」，第二版显示「O 获胜」，棋盘长得一模一样。</p>
<h2>放进另一个关卡</h2>
{q('把刚才 O 先手的棋盘接到这个大厅，保留大厅原来的标题和脚本。先告诉我准备挂在哪，等我确认再另存。')}
<p>把大厅的关卡文件给 AI，它会找到界面里适合放棋盘的位置，写进修改计划给你看。你同意后，得到一份新的关卡文件，大厅原来的内容都还在。最后把它导入编辑器，进游戏下一局确认。</p>
''', 'samples/creator-demos/board/README.md')

tut('node-graph.html', '用 AI 写千星奇域节点图', '用千星奇域开发插件让 AI 查节点、写节点图、检查接线，再转成能导入编辑器的 GIA 文件。', f'''
<p class="lead">节点图是编辑器里用连线写游戏逻辑的方式。你只要说清想要什么效果，AI 会查好要用的节点、连好图，检查没问题后，转成能导入编辑器的 GIA 文件。</p>
<h2>1. 说清你想要什么</h2>
<p>说清楚：什么时候开始（比如「玩家击破物件时」），要判断什么，要改什么数据，最后发生什么。也说一下出错或重来时怎么办。</p>
{q('我想做到：玩家击破场景里的物件时加 1 分。帮我查需要用到哪些节点和事件，写成节点图，检查接线后转成 GIA 文件。')}
<h2>2. AI 查真实的节点</h2>
<p>AI 不会凭印象瞎写，而是去查节点真正的输入、输出和类型，再对照官方说明。比如「击破物件加分」，它会用「实体销毁时」这个事件，按官方说明把它放在关卡上，再判断被击破的是不是那个物件。结果里会注明每个节点出自官方文档的哪一节。</p>
<h2>3. 检查接线</h2>
<p>写好以后，AI 会先检查一遍：线有没有接错口，填的值类型对不对。有问题会告诉你在哪一行、哪个端口，并直接改好。</p>
<h2>4. 转成 GIA 文件</h2>
<p>检查通过后，AI 把节点图转成 GIA 文件，告诉你文件存在哪里、里面有几个节点。把这个文件导入编辑器，挂到对应的物体上就能用。</p>
<h2>5. 放进已有的关卡</h2>
<p>如果要直接放进已有的关卡文件（GIL），AI 会先给你看修改计划，你同意后它另存一份新文件，原关卡不动。 <a href="gil-review.html">安全地修改关卡</a></p>
''', 'references/graph-code/node-graph-workflow.md')

tut('lua-errors.html', '千星奇域 Lua 报错怎么修', '用千星奇域开发插件修 Lua 报错：找到出错的行号和原因，检查参数类型，改好后再检查一遍。', f'''
<p class="lead">把报错的脚本交给 AI，它会告诉你是第几行、为什么错，给出改好的代码，再检查一遍。如果你只允许 AI 读文件、不允许写，它会把改好的代码直接发给你，不动你的文件。</p>
<h2>例 1：少写了一个 end</h2>
<p>在工程文件夹里新建一个 <code>button.lua</code>，内容是下面两行：</p>
<pre><code>local function on_click()
    print("clicked")</code></pre>
{q('请查出 button.lua 为什么报错，给我原始行号和修复代码，另外保存并复检。保留我的源文件。')}
<p>AI 会告诉你：读到第 3 行文件就结束了，第 1 行开始的函数缺少表示结束的 <code>end</code>。它把改好的版本存成 <code>button-fixed.lua</code>，再检查一遍，确认没问题。</p>
<pre><code>local function on_click()
    print("clicked")
end</code></pre>
<h2>例 2：没有报错，但参数填错了</h2>
<p>有些错误不会马上报出来。比如脚本里写了 <code>script:EnableUpdate("false")</code>：这里要的是 <code>false</code>（是/否），却填成了带引号的文字 <code>"false"</code>。让 AI 检查这一行，它会对照插件里的 Lua 功能说明找出问题，改成 <code>script:EnableUpdate(false)</code> 后再检查，两项都通过。</p>
<p>想确认按钮点了以后有没有反应，可以接着看<a href="{BLOB}samples/beyond-button/README.md">按钮点击预览</a>，不用开编辑器就能看到界面和日志。</p>
''', 'samples/creator-demos/lua/README.md')

tut('gil-review.html', '安全地修改千星奇域关卡', '用千星奇域开发插件修改关卡 GIL：AI 先只读查看，给出修改计划，你同意后另存新文件，并自动核对原文件没被改动。', f'''
<p class="lead">AI 改关卡时不会直接动你的原文件，而是分三步：先只看不改，再给你看修改计划，你同意后存成一个新文件，并自动核对改得对不对。下面用一个示例关卡 <a href="{DL}samples/creator-demos/gil/entrance.gil">entrance.gil</a>（点击下载）来演示，把它放进你的工程文件夹就能跟着做。</p>
<h2>1. 先只看，不改</h2>
{q('请用千星奇域插件只读查看当前工程的 entrance.gil。查找 ActivationDelay，告诉我变量定义属于哪个模板、场景中哪个实例继承它，以及识别到的引用关系。')}
<p>ActivationDelay 是这个关卡里入口机关的等待时间。AI 会告诉你：它现在是 7，定义在一个入口机关的模板里，场景里有一个机关用了这个模板。只想看懂关卡的话，到这一步就够了。</p>
<h2>2. 给出修改计划</h2>
{q('请把当前工程 entrance.gil 中入口机关模板的 ActivationDelay 默认值改为 12。先定位变量、所属模板和继承它的实例，给出待审计划和允许修改的范围。等我确认后再另存。')}
<p>AI 列出修改计划：要改哪一项、从什么改成什么。你看一眼，确认里面只有这一处修改。</p>
<h2>3. 同意后另存</h2>
{q('我确认刚才的计划。请按这份计划把 entrance.gil 另存为 edited/level.gil。核对原文件的 SHA-256、前后差异和写入值，并告诉我怎么用另存文件。')}
<p>AI 把改好的关卡存成 <code>edited/level.gil</code>，然后自动核对：</p>
<div class="scroll"><table><thead><tr><th>核对什么</th><th>结果</th></tr></thead><tbody>
<tr><td>原文件</td><td>和改之前一模一样，没被动过</td></tr>
<tr><td>新文件</td><td>和修改计划预计的结果一致</td></tr>
<tr><td>改了哪里</td><td>只有 ActivationDelay 从 7 变成 12</td></tr>
<tr><td>重新读一遍</td><td>新文件里读出来的值和计划相同，其他引用也都正常</td></tr>
</tbody></table></div>
<p>最后把新的 GIL 导入编辑器，看一下这个值和机关是否正常。</p>
''', 'samples/creator-demos/gil/README.md')

tut('png-assets.html', '把图片做成千星奇域界面素材', '用千星奇域开发插件把 PNG 图片做成界面图标或小动画：比较不同拼法、先看预览，再生成能直接用的 Lua 脚本。', f'''
<p class="lead">千星奇域的界面不能直接放任意图片，但可以用很多小控件（矩形、文本框）把图片拼出来。插件会比较几种拼法，给你看预览，再生成一份 Lua 脚本，挂到界面上就能显示。</p>
<h2>翠鸟胸针</h2>
<p>目标：把一枚 192 × 192 的翠鸟胸针（<a href="{DL}samples/creator-demos/png/kingfisher.png">下载原图</a>）缩小放进 96 × 96 的图标位。界面上能放的控件有上限，假设最多还能用 240 个。</p>
<figure><img src="../img/kingfisher-comparison.png" width="668" height="309" alt="同为 96 × 96 的翠鸟三种做法：左为 3350 个矩形逐像素重绘，中为 240 个矩形拟合，右为 115 个文本框执行挂载 Lua 后的素材预览；下排把同一处鸟翼放大三倍。" loading="lazy"><figcaption>左：3350 个矩形，每个像素一个，只用来对比；中：240 个矩形；右：115 个文本框。</figcaption></figure>
{q('把 kingfisher.png 做成 96 × 96 的界面胸针。我扣除已有控件和预留后，最多还能增加 240 个。请比较矩形和文本框，给我看翼缘细节，再用我提供的文本框模板索引生成挂载脚本并运行软件预览。')}
<p>结果：240 个矩形会把翅膀上的金线糊成色块；115 个文本框每一行都能分段上色，金线和鸟嘴还看得清，用的控件还更少。</p>
<h2>放进自己的关卡</h2>
<ol><li>在编辑器的「界面控件组库 → 客户端控件模板」里，新建一个以文本框为根的模板，记下它的编号（模板索引）。</li>
<li>打开 AI 生成的 Lua 脚本，把第一行里的模板编号换成你自己的。</li>
<li>把脚本挂到界面中间放胸针的位置，进游戏看看翅膀边缘、鸟嘴和每行之间的接缝。</li></ol>
<h2 id="动画">让翅膀的金线动起来</h2>
<p>同一只翠鸟还可以加一道沿着金边滑动的高光。播放时只移动一个外层容器，不用重画整只鸟。</p>
<figure><img src="../img/kingfisher-motion.webp" width="492" height="221" alt="左侧为 96 × 96 的翠鸟，右侧四倍放大主翼。暖白高光沿金边滑向翼根，稍停后回到翼尖。" loading="lazy"><figcaption>软件预览的循环动画。游戏里的显示和流畅度，还要你进游戏确认。</figcaption></figure>
{q('保留这只翠鸟的喙尖、眼睛和羽翼细线，让一道珠光沿金边滑动。整屏最多 240 个控件，包含胸针的挂载根。给我挂载 Lua 和一段循环预览，告诉我播放时到底更新了什么。')}
''', 'samples/creator-demos/png/README.md')


# ---------- 404 ----------
page('404.html', '找不到这个页面 · 千星奇域开发插件', '页面不存在。', f'''<p class="lead">这个地址没有页面，可能是链接写错了，或者页面换了位置。</p>
<div class="grid"><a class="card" href="{BASE}install.html"><b>安装插件</b><span>各客户端的安装步骤。</span></a><a class="card" href="{BASE}tutorials/"><b>看教程</b><span>做小游戏、写节点图、修 Lua、改关卡、做素材。</span></a><a class="card" href="{BASE}faq.html"><b>常见问题</b><span>安装、隐私、收费等问题。</span></a></div>''', h1='找不到这个页面')

# ---------- robots, sitemap, llms ----------
(OUT / 'robots.txt').write_text(f'User-agent: *\nAllow: /\n\nSitemap: {BASE}sitemap.xml\n', encoding='utf-8')
(OUT / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
    ''.join(f'  <url><loc>{u}</loc></url>\n' for u in urls) + '</urlset>\n', encoding='utf-8')
RAW = 'https://raw.githubusercontent.com/savormundane/miliastra-wonderland-plugin/main/'
(OUT / 'llms.txt').write_text(f'''# 千星奇域开发插件（Miliastra Wonderland）

> 也叫千星奇域插件。面向原神「千星奇域」（Miliastra Wonderland）创作者的开源、非官方 AI 开发插件，可在 ChatGPT/Codex、Claude、DeepSeek Harness（DSH）以及其他兼容 Agent Plugins 的客户端中使用。用中文和 AI 对话，就能查节点和 Lua API、写节点图（Graph Code 编译为 GIA）、排查 Lua 报错、审阅并另存关卡 GIL、按控件预算制作界面素材。完整本地工具需要 Windows x64。许可证 GPL-3.0-only，插件本身不收费。

- 仓库：{GH}
- 支持的客户端：主要支持 ChatGPT/Codex、Claude/Claude Code、DeepSeek Harness（DSH），每次发版实测；更多客户端（VS Code/GitHub Copilot、Cursor、Kiro、Google Antigravity、智谱 ZCode 等兼容 Agent Plugins 标准的）也能安装。
- 电脑要求：64 位 Windows，Node.js 22+（DSH 需 24.9+），uv（自动准备 Python）。
- DSH 安装：在 DeepSeek Harness「插件 → 添加插件」输入 npm 包名 dsh-miliastra-wonderland 并启用；DSH 0.3 需要插件 1.4.5 或更新版本。
- ChatGPT/Codex、Claude：在「插件 → 添加市场」输入 savormundane/miliastra-wonderland-plugin。其他客户端填 GitHub 地址或导入发行页的 ZIP。

## 网站

- [首页]({BASE})：插件简介和安装
- [安装]({BASE}install.html)：支持的客户端、准备 Node.js 和 uv、各客户端安装步骤、ZIP 安装、自检和排障
- [千星奇域 AI 制作与开发]({BASE}ai.html)：用 AI 做关卡的完整流程，AI 和你各自负责什么
- [DSH 千星奇域插件]({BASE}dsh.html)：在 DeepSeek Harness 中安装和使用，支持的 DSH 版本
- [常见问题]({BASE}faq.html)
- [名词解释]({BASE}glossary.html)：GIL、GIA、节点图、Lua、控件、修改计划等常用名词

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
(OUT / 'site.js').write_text(JS.strip() + '\n', encoding='utf-8')
(OUT / '.nojekyll').write_text('', encoding='utf-8')
# 网站图标换了文件名（favicon.svg），浏览器的图标缓存按地址记，沿用 icon.svg 会长期显示旧图标。
# 以后再换图标，也要换一个新文件名。PNG 版本由 site/icons/render.html 生成。
# 网站图标用 favicon.svg 这个新文件名：浏览器的图标缓存按地址记，沿用 icon.svg 会长期显示旧图标。
# 以后再换图标，也要换一个新文件名。PNG 版本由 site/icons/render.html 生成。
IMAGES = [('assets/icon.svg', 'icon.svg'), ('assets/icon.svg', 'favicon.svg'),
          ('site/icons/favicon-48.png', 'favicon-48.png'), ('site/icons/apple-touch-icon.png', 'apple-touch-icon.png'),
          ('site/icons/icon-192.png', 'icon-192.png'), ('site/icons/icon-512.png', 'icon-512.png'),
          ('assets/logo.png', 'logo.png'), ('site/social.png', 'social.png'), ('site/social-card.jpg', 'social-card.jpg'),
          ('samples/creator-demos/board/preview.png', 'tic-tac-toe.png'),
          ('samples/creator-demos/png/kingfisher-comparison.png', 'kingfisher-comparison.png'),
          ('samples/creator-demos/png/kingfisher-motion/preview.webp', 'kingfisher-motion.webp')]
(OUT / 'img').mkdir(parents=True, exist_ok=True)
for source, name in IMAGES:
    shutil.copyfile(ROOT / source, OUT / 'img' / name)
(OUT / 'site.webmanifest').write_text(json.dumps({
    "name": "千星奇域开发插件", "short_name": "千星插件", "start_url": "./", "scope": "./", "display": "browser",
    "background_color": "#181D46", "theme_color": "#181D46",
    "icons": [{"src": "img/icon-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "img/icon-512.png", "sizes": "512x512", "type": "image/png"}]}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print('\n'.join(urls))
