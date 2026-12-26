"""Build the GitHub Pages site into the given directory: python -B site/build.py _site

Pages are written here in one place; images are copied from the plugin's own assets and samples.
"""
import json, html, re, shutil, sys
from html.parser import HTMLParser
from urllib.parse import urljoin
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
# IndexNow 密钥：网站根目录放一份 <密钥>.txt，Pages 部署后用它把网址列表推给 Bing 等搜索引擎。密钥本来就是公开的。
INDEXNOW_KEY = 'b42d8afc65f7c80473edcf41629c885d'
CSS = r'''
:root{color-scheme:dark;--navy:#181D46;--night:linear-gradient(135deg,#102C5A 0%,#181D46 46%,#381F56 100%);--teal:#2CE0C2;--gold:#FFC341;--bg:light-dark(#ffffff,#0f1530);--ink:light-dark(#181D46,#eceef8);--mut:light-dark(#4f5478,#aab0cf);--line:light-dark(#e1e4f0,#2b3360);--soft:light-dark(#f4f5fb,#19203f);--acc:light-dark(#00806F,var(--teal))}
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
.tools{display:flex;gap:8px;align-items:center}
.tools a,.tools button{display:inline-flex;align-items:center;justify-content:center;min-width:36px;height:32px;padding:0 9px;border-radius:8px;border:1px solid #3a4374;background:none;color:#d9dcf0;font:600 13px/1 inherit;font-family:inherit;cursor:pointer;text-decoration:none}
.tools a:hover,.tools button:hover{color:#fff;border-color:var(--teal)}
.tools .menu{display:none}
.tools svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.hero{background:var(--night);color:#fff;padding:56px 0 64px}
.hero .w{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,.65fr);gap:48px;align-items:center}
.hero h1{font-size:clamp(32px,5vw,50px);line-height:1.15;margin:0 0 18px;text-wrap:balance}
.hero p{color:#d9dcf0;margin:0 0 26px;max-width:36em}
.hero figure{margin:0;text-align:center}.hero figcaption{color:#b9c6d8}
.btns{display:flex;flex-wrap:wrap;gap:12px;align-items:center}
.btn{display:inline-flex;align-items:center;min-height:46px;padding:0 22px;border-radius:10px;background:var(--gold);color:var(--navy);font-weight:700;text-decoration:none}
.btn.ghost{background:transparent;color:#fff;border:1.5px solid var(--teal)}
.hero .btns{align-items:stretch}.btn.sub{flex-direction:column;justify-content:center;gap:2px;line-height:1.3;padding:7px 22px;text-align:center}.btn small{font-size:12px;font-weight:500;color:#b9c6d8;text-wrap:balance}
.btn:hover{color:var(--navy);filter:brightness(1.05)}.btn.ghost:hover{color:#fff;background:rgba(44,224,194,.12)}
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
html[lang=en] .prompt::before{content:"Say to the AI"}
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
.grid.two{grid-template-columns:repeat(auto-fill,minmax(min(100%,420px),1fr))}
.demo .media{display:grid;place-items:center;height:230px;background:#192B34;overflow:hidden}
.demo .media img{display:block;max-width:100%;max-height:100%;width:auto;height:auto;border:0;border-radius:0}
.grid.two .media{height:242px;grid-template-rows:minmax(0,1fr)}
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
@media(max-width:700px){.nav .w{column-gap:8px;padding:0 16px}.nav .brand{font-size:15px;gap:8px}.nav img{width:26px;height:26px}.tools{gap:4px}.tools a,.tools button{min-width:32px;padding:0 6px}.tools{order:1}.js .tools .menu{display:inline-flex}.links{order:2;flex-basis:100%;flex-direction:column;gap:0;padding:0 0 10px;overflow:visible}.js .links{display:none}.js .nav.open .links{display:flex}.links a{font-size:15px;padding:11px 2px;border-bottom:0;border-top:1px solid #2b3360}.links a[aria-current]{color:var(--gold)}.hero .btns{display:grid;grid-template-columns:1fr 1fr;gap:10px}.hero .btns .btn{justify-content:center;padding:0 12px;text-align:center}.hero .btns .btn:first-child{grid-column:1/-1}.hero .btns .btn.sub{padding:6px 8px}.tl{display:grid;grid-template-columns:1fr 1fr;overflow:visible}.tl button{white-space:normal}.cmd code{font-size:12.5px}th:first-child,td:first-child{min-width:6.5em}th,td{padding:10px 12px}.demo pre{white-space:pre-wrap;font-size:12.5px;padding:18px}h2{font-size:23px}.pn{grid-template-columns:minmax(0,1fr)}.pn .nx{grid-column:1}.client{padding:16px}.tp{padding:16px}}
@media(max-width:420px){.bx{display:none}}
@media(max-width:340px){.nav .brand img{display:none}.nw{white-space:normal}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
'''
JS = r'''
// 给「对 AI 说」的示例请求和安装命令加复制按钮；没有脚本时页面照常可读。
(function () {
  var en = document.documentElement.lang === 'en';
  var L = en ? {copy: 'Copy', done: 'Copied', fail: 'Copy manually', prompt: 'Copy this request', cmd: 'Copy command'}
             : {copy: '复制', done: '已复制', fail: '请手动复制', prompt: '复制这段请求', cmd: '复制命令'};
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
    b.type = 'button'; b.className = 'copy'; b.textContent = L.copy; b.setAttribute('aria-label', label);
    b.addEventListener('click', function () {
      copy(text).then(function () { b.textContent = L.done; b.classList.add('ok'); },
                      function () { b.textContent = L.fail; });
      clearTimeout(b._t); b._t = setTimeout(function () { b.textContent = L.copy; b.classList.remove('ok'); }, 1800);
    });
    box.appendChild(b);
  }
  document.querySelectorAll('.prompt').forEach(function (q) { add(q, q.textContent.trim(), L.prompt); });
  document.querySelectorAll('.cmd').forEach(function (c) { add(c, c.querySelector('code').textContent.trim(), L.cmd); });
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
// 手机上的菜单按钮：展开或收起导航。没有脚本时导航直接列出来。
(function () {
  var b = document.querySelector('.menu'), nav = document.querySelector('header.nav');
  if (!b || !nav) return;
  b.addEventListener('click', function () {
    var open = !nav.classList.contains('open');
    nav.classList.toggle('open', open); b.setAttribute('aria-expanded', open);
  });
})();
'''
# 中文在根目录，英文在 en/ 下，两边的页面一一对应。LANG 在生成英文页之前切换。
LANG = 'zh'
UI = {
 'zh': dict(nav=[('install.html', '安装'), ('tutorials/', '教程'), ('glossary.html', '名词解释'), ('faq.html', '常见问题')],
            brand='千星奇域开发插件', hub='资产中心', nav_label='主导航', crumbs_label='位置', toc='本页目录',
            switch='EN', switch_name='English', switch_lang='en', menu='菜单', hub_url=HUB, html_lang='zh-CN', locale='zh_CN',
            og_alt='千星奇域开发插件：用中文和 AI 一起做原神「千星奇域」关卡',
            footer='千星奇域开发插件（Miliastra Wonderland）是社区维护的开源非官方插件，采用 GPL-3.0 许可，插件本身免费。',
            f_start=('上手', '安装', '教程'), f_help=('帮助', '常见问题', '名词解释'),
            f_proj=('项目', '资产中心', '分享作品', '下载与版本', '反馈问题'),
            f_ai=('给 AI 看', '本页 Markdown 版', 'llms.txt', '站点地图'), md_src='原页面'),
 'en': dict(nav=[('install.html', 'Install'), ('tutorials/', 'Tutorials'), ('glossary.html', 'Glossary'), ('faq.html', 'FAQ')],
            brand='Miliastra Wonderland<span class="bx"> Plugin</span>', hub='Asset Hub', nav_label='Main', crumbs_label='Breadcrumb', toc='On this page',
            switch='中文', switch_name='简体中文', switch_lang='zh-CN', menu='Menu', hub_url=HUB + 'en/', html_lang='en', locale='en_US',
            og_alt='Miliastra Wonderland plugin: build Genshin Impact Miliastra Wonderland levels with AI',
            footer='The Miliastra Wonderland plugin is an unofficial, open-source plugin maintained by the community and licensed under GPL-3.0. The plugin itself is free.',
            f_start=('Get started', 'Install', 'Tutorials'), f_help=('Help', 'FAQ', 'Glossary'),
            f_proj=('Project', 'Asset Hub', 'Share your work', 'Downloads and releases', 'Report an issue'),
            f_ai=('For AI agents', 'This page in Markdown', 'llms.txt', 'Sitemap'), md_src='HTML page'),
}
# 页面绘制前标记脚本可用，手机菜单按钮据此显示。
JS_BOOT = "<script>document.documentElement.classList.add('js');</script>"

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


# ---------- Markdown 版页面（AgentReady AR-READ-09） ----------
# 每个页面另存一份同名 .md，给 AI 代理直接读纯文字版；页面 <head> 和页脚都链到它。
class _MD(HTMLParser):
    SKIP = {'script', 'style', 'svg', 'button', 'aside', 'template', 'noscript'}
    BLOCK = {'p', 'div', 'section', 'article', 'main', 'header', 'figure', 'figcaption', 'details', 'summary', 'dl', 'table', 'nav'}
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.out, self.skip, self.lists, self.links, self.pre, self.cell, self.row = base, [''], 0, [], [], False, None, None
        self.sep, self.last, self.fence = ('：', None, False) if '/en/' not in base else (': ', None, False)
    def nl(self, n=2):
        cur = self.out[-1].rstrip(' ')
        self.out[-1] = cur
        if cur:
            self.out.append('')
        self.need = n
    def emit(self, t):
        if self.cell is not None:
            self.cell.append(t); return
        if not self.out[-1] and len(self.out) > 1 and getattr(self, 'need', 1) > 1 and self.out[-2] != '':
            self.out.insert(len(self.out) - 1, '')
        self.out[-1] += t
    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == 'del' and self.pre and not self.skip:
            self.skip = 1; return
        if self.skip or tag in self.SKIP:
            self.skip += tag in self.SKIP or bool(self.skip) and tag not in ('br', 'img', 'wbr', 'input', 'meta', 'link', 'source', 'path')
            return
        if tag in ('span', 'small', 'b', 'strong') and self.last in ('span', 'btitle'):
            self.joint()
        self.last = None
        if tag in ('b', 'strong'):
            self.btitle = not self.out[-1].strip() or bool(re.search(r'(^|\n)\s*(- |\d+\. )$|\[$', self.out[-1]))
        if tag in ('h1', 'h2', 'h3', 'h4'):
            self.nl(); self.emit('#' * int(tag[1]) + ' ')
        elif tag in self.BLOCK or tag == 'blockquote':
            self.nl()
            if tag == 'blockquote': self.emit('> ')
        elif tag in ('ul', 'ol'):
            self.nl(); self.lists.append([tag, 0])
        elif tag == 'li':
            self.nl(1); kind = self.lists[-1] if self.lists else ['ul', 0]; kind[1] += 1
            self.emit('  ' * (len(self.lists) - 1) + (f'{kind[1]}. ' if kind[0] == 'ol' else '- '))
        elif tag == 'dt':
            self.nl(); self.emit('**')
        elif tag == 'dd':
            self.nl(1)
        elif tag == 'br':
            self.emit('  \n')
        elif tag in ('b', 'strong'):
            self.emit('**')
        elif tag == 'code' and not self.pre and a.get('class', '').startswith('language-'):
            self.nl(); self.emit('```' + a['class'][9:] + '\n'); self.fence = True
        elif tag == 'code' and not self.pre:
            self.emit('`')
        elif tag == 'pre':
            self.nl(); self.pre = True
            lang = ''
            self.emit('```LANG\n'); self._fence = len(self.out) - 1
        elif tag == 'code' and self.pre:
            m = re.search(r'language-(\w+)', a.get('class', ''))
            if m: self.out[self._fence] = self.out[self._fence].replace('```LANG', '```' + m.group(1))
        elif tag == 'a':
            href = urljoin(self.base, a.get('href', '')) if a.get('href') else ''
            if 'card' in a.get('class', '').split():
                self.nl(); self.links.append(('card', href)); return
            if self.out[-1].endswith((')', ']')): self.emit(' ')
            self.links.append(('a', href))
            self.emit('[')
        elif tag == 'tr':
            self.row = []
        elif tag in ('td', 'th'):
            self.cell = []
        elif tag == 'img' and a.get('alt'):
            self.emit(a['alt'])
    def joint(self):
        cur = self.out[-1] if self.cell is None else ''.join(self.cell)
        if cur.strip() and not cur.endswith(('\n', ' ', '→', self.sep.strip())):
            self.emit(self.sep)
    def handle_endtag(self, tag):
        if self.skip:
            self.skip -= 1; return
        if tag in ('span', 'small', 'b', 'strong'):
            self.last = 'btitle' if tag in ('b', 'strong') and getattr(self, 'btitle', False) else 'span' if tag == 'small' else tag
        if tag == 'code' and self.fence:
            self.emit('\n```'); self.fence = False; self.nl(); return
        if tag in ('h1', 'h2', 'h3', 'h4') or tag in self.BLOCK or tag == 'blockquote':
            self.nl()
        elif tag in ('ul', 'ol'):
            if self.lists: self.lists.pop()
            self.nl()
        elif tag == 'dt':
            self.emit('**')
        elif tag in ('b', 'strong'):
            self.emit('**')
            if any(k == 'card' for k, _ in self.links) and not any(k == 'a' for k, _ in self.links): self.nl(1)
        elif tag == 'code' and not self.pre:
            self.emit('`')
        elif tag == 'pre':
            self.out[self._fence] = self.out[self._fence].replace('```LANG', '```')
            self.emit('\n```'); self.pre = False; self.nl()
        elif tag == 'a' and self.links:
            kind, href = self.links.pop()
            if kind == 'card':
                self.nl(1); self.emit(f'→ {href}'); self.nl()
            else:
                self.emit(f']({href})' if href else ']')
        elif tag in ('td', 'th') and self.cell is not None:
            self.row.append(re.sub(r'\s+', ' ', ''.join(self.cell)).strip().replace('|', '\\|')); self.cell = None
        elif tag == 'tr' and self.row is not None:
            first = not any(l.startswith('|') for l in self.out[-1:])
            self.emit('| ' + ' | '.join(self.row) + ' |\n')
            if self._hdr_needed():
                self.emit('|' + ' --- |' * len(self.row) + '\n')
            self.row = None
        elif tag == 'table':
            self.nl()
    def _hdr_needed(self):
        return self.out[-1].count('\n') == 1
    def handle_data(self, d):
        if self.skip: return
        if self.pre or self.fence:
            self.emit(d); return
        if d.strip():
            if self.last in ('span', 'btitle') and d.strip()[0] not in '，。、：:;,.)）」·→←—-': self.joint()
            self.last = None
        d = re.sub(r'\s+', ' ', d)
        if not self.out[-1] or self.out[-1].endswith((' ', '\n', '[', '> ')):
            d = d.lstrip()
        if d: self.emit(d)
    def text(self):
        md = '\n'.join(self.out)
        md = re.sub(r'\[\s*\]\([^)]*\)', '', md)
        md = re.sub(r'\n{3,}', '\n\n', md)
        return '\n'.join(l.rstrip() if not l.endswith('  ') else l for l in md.split('\n')).strip() + '\n'

def md_path(full): return full[:-5] + '.md'
def to_markdown(main_html, canon, title, desc, src_label):
    p = _MD(canon); p.feed(main_html); p.close()
    body = p.text()
    if not re.search(r'^# ', body, re.M):
        body = f'# {title}\n\n' + body
    return f'{body.rstrip()}\n\n---\n\n{src_label}：{canon}\n'.replace('\n# ', '\n# ', 1)

def bare(path): return path[:-10] if path.endswith('index.html') else path

def page(path, title, desc, body, *, h1=None, crumbs=None, ld=None, search=None, hero=None, toc=None):
    """path is relative to the language root; English pages are written under en/."""
    u = UI[LANG]
    pfx = 'en/' if LANG == 'en' else ''
    full = pfx + path
    depth = full.count('/')
    up = BASE if path == '404.html' else '../' * depth
    root = up + pfx
    home = root or './'
    canon = BASE + bare(full)
    alt_zh, alt_en = BASE + bare(path), BASE + 'en/' + (bare(path) if path != '404.html' else '')
    switch = up + ('' if LANG == 'en' else 'en/') + (bare(path) if path != '404.html' else '')
    switch = switch or './'
    def cur(href): return ' aria-current="page"' if path == href or (href.endswith('/') and path.startswith(href)) else ''
    nav = ''.join(f'<a href="{root}{href}"{cur(href)}>{label}</a>' for href, label in u['nav'])
    crumb = ''
    if crumbs:
        crumb = f'<nav class="crumbs" aria-label="{u["crumbs_label"]}">' + ' / '.join(f'<a href="{root + h if h else home}">{l}</a>' for h, l in crumbs) + '</nav>'
    ld = list(ld or [])
    if crumbs:
        trail = [(BASE + pfx + h, l) for h, l in crumbs] + [(canon, h1 or title)]
        ld.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": url} for i, (url, name) in enumerate(trail, 1)]})
    lds = ''.join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    verify = f'\n<meta name="google-site-verification" content="{html.escape(GOOGLE_SITE_VERIFICATION)}">' if GOOGLE_SITE_VERIFICATION and full == 'index.html' else ''
    if BING_SITE_VERIFICATION and full == 'index.html':
        verify += f'\n<meta name="msvalidate.01" content="{html.escape(BING_SITE_VERIFICATION)}">'
    alternates = '' if path == '404.html' else (f'\n<link rel="alternate" hreflang="zh-CN" href="{alt_zh}"><link rel="alternate" hreflang="en" href="{alt_en}">'
                                                f'<link rel="alternate" hreflang="x-default" href="{alt_zh}">'
                                                f'\n<link rel="alternate" type="text/markdown" href="{BASE + md_path(full)}" title="Markdown">'
                                                f'<link rel="alternate" type="text/plain" href="{BASE}llms.txt" title="llms.txt"><link rel="sitemap" type="application/xml" href="{BASE}sitemap.xml">')
    if hero:
        main = hero + f'<main>{body}</main>'
    else:
        body, items = toc_items(body)
        items = toc if toc is not None else items
        aside = ''
        if len(items) >= 2:
            aside = f'<nav aria-label="{u["toc"]}"><b>{u["toc"]}</b><ol>' + ''.join(f'<li><a href="#{i}">{html.escape(t)}</a></li>' for i, t in items) + '</ol></nav>'
        main = f'<main class="page"><div class="w doc"><article>{crumb}<h1>{h1 or title}</h1>{body}</article><aside class="toc">{aside}</aside></div></main>'
    fs, fh, fp, fa = u['f_start'], u['f_help'], u['f_proj'], u['f_ai']
    ai_row = '' if path == '404.html' else f'<nav aria-label="{fa[0]}"><a href="{up}{md_path(full)}" type="text/markdown">{fa[1]}</a> · <a href="{up}llms.txt">{fa[2]}</a> · <a href="{up}sitemap.xml">{fa[3]}</a></nav>'
    doc = f'''<!DOCTYPE html>
<html lang="{u['html_lang']}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{JS_BOOT}
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{canon}">{alternates}
<meta property="og:type" content="website"><meta property="og:title" content="{html.escape(title)}"><meta property="og:description" content="{html.escape(desc)}"><meta property="og:url" content="{canon}"><meta property="og:image" content="{BASE}img/social-card.jpg"><meta property="og:locale" content="{u['locale']}">
<meta property="og:image:width" content="1280"><meta property="og:image:height" content="640"><meta property="og:image:alt" content="{html.escape(u['og_alt'])}">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#181D46">{verify}{'<meta name="robots" content="noindex">' if path == '404.html' else ''}
<link rel="icon" href="{up}img/favicon.svg" type="image/svg+xml"><link rel="icon" href="{up}img/favicon-48.png" type="image/png" sizes="48x48">
<link rel="apple-touch-icon" href="{up}img/apple-touch-icon.png"><link rel="manifest" href="{up}site.webmanifest">
<link rel="stylesheet" href="{up}style.css">{lds}
</head><body>
<header class="nav"><div class="w"><a class="brand" href="{home}"><img src="{up}img/icon.svg" alt="" width="30" height="30"><span>{u['brand']}</span></a><nav class="links" id="nav-links" aria-label="{u['nav_label']}">{nav}<a href="{u['hub_url']}">{u['hub']}</a><a href="{GH}">GitHub</a></nav><div class="tools"><a class="lang" href="{switch}" hreflang="{u['switch_lang']}" lang="{u['switch_lang']}" title="{u['switch_name']}" aria-label="{u['switch_name']}">{u['switch']}</a><button class="menu" type="button" aria-expanded="false" aria-controls="nav-links" aria-label="{u['menu']}" title="{u['menu']}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button></div></div></header>
{main}
<footer><div class="w"><span>{u['footer']}</span><div class="cols"><nav aria-label="{fs[0]}"><a href="{root}install.html">{fs[1]}</a> · <a href="{root}tutorials/">{fs[2]}</a></nav><nav aria-label="{fh[0]}"><a href="{root}faq.html">{fh[1]}</a> · <a href="{root}glossary.html">{fh[2]}</a> · <a href="{root}dsh.html">DSH</a></nav><nav aria-label="{fp[0]}"><a href="{u['hub_url']}">{fp[1]}</a> · <a href="{u['hub_url']}share.html">{fp[2]}</a> · <a href="{GH}">GitHub</a> · <a href="{GH}/releases/latest">{fp[3]}</a> · <a href="{GH}/issues/new/choose">{fp[4]}</a></nav>{ai_row}</div></div></footer>
<script src="{up}site.js" defer></script>
</body></html>
'''
    out = OUT / full
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding='utf-8')
    if path != '404.html':
        (OUT / md_path(full)).write_text(to_markdown((crumb if hero else '') + main, canon, h1 or title, desc, u['md_src']), encoding='utf-8')
    return canon

def q(t): return f'<blockquote class="prompt">{t}</blockquote>'
urls = []

# ---------- 客户端 ----------
# 「实测」是每次发版都会装一遍的客户端；「兼容」是支持同一插件标准（Agent Plugins）、但没有逐一实测的客户端。
# 兼容客户端的菜单名称各家会改，这里只写到「去哪类设置里、填什么」，细节链接到它们的官方说明。
REPO = 'savormundane/miliastra-wonderland-plugin'
ZIP = GH + '/releases/latest'
def cmd(t): return '<div class="cmd"><code class="language-shell">' + re.sub(r'(?<=[/@])(?=\w)', '<wbr>', t) + '</code></div>'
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
<ul class="chips"><li class="lbl">可在这些客户端里用</li>''' + ''.join(f'<li><a href="install.html#{i}">{n}</a></li>' for i, n in [('chatgpt', 'ChatGPT/Codex'), ('claude', 'Claude'), ('dsh', 'DeepSeek Harness（DSH）')]) + f'''<li class="more-c"><a href="install.html#更多">更多 →</a></li></ul>
<div class="btns"><a class="btn" href="#安装">安装插件</a><a class="btn ghost" href="tutorials/">看教程</a><a class="btn ghost sub" href="{HUB}share.html"><span>分享 GIL、GIA</span><small>帮插件改进，也帮其他创作者</small></a></div>
</div><figure class="shot"><img src="img/moon-chess.png" width="1600" height="900" alt="用插件做出的月亮棋：铺满全屏的夜空棋盘，中间那轮金月调暗，写着「将落」。"><figcaption>一句话做出的月亮棋，来自插件的软件回放截图。</figcaption></figure>
</div></div>'''
def band(sid, title, intro, inner, cls=''):
    head = f'<div class="head"><h2 id="{sid}">{title}</h2>' + (f'<p>{intro}</p>' if intro else '') + '</div>'
    return f'<section class="band{cls}"><div class="w">{head}{inner}</div></section>'
body = band('能做什么', '能做什么', '遇到不认识的词，比如 GIL、节点图、Lua，可以查<a href="glossary.html">名词解释</a>。', '''<div class="grid">
<a class="card" href="tutorials/moon-chess.html"><b>从一句话做出小游戏</b><span>说清怎么玩、怎么操作、什么时候算赢，AI 做出能试玩的第一版，之后接着改。</span></a>
<a class="card" href="tutorials/node-graph.html"><b>写节点图</b><span>说出想要的效果，比如「踩到机关 3 秒后开门」。AI 查好要用的节点，连好图，转成能导入编辑器的文件。</span></a>
<a class="card" href="tutorials/lua-errors.html"><b>修好脚本报错</b><span>脚本报错时，AI 告诉你是第几行、为什么错，改好后再检查一遍。</span></a>
<a class="card" href="tutorials/gil-review.html"><b>改已有的关卡</b><span>AI 先读你的关卡，说清打算改哪里。你同意后，它把改好的版本存成新文件，原文件不动。</span></a>
<a class="card" href="tutorials/png-assets.html"><b>把图片做成界面素材</b><span>把一张图片做成游戏界面里的图标或小动画，先看预览，满意了再用。</span></a>
<a class="card" href="faq.html#知识库"><b>随时提问</b><span>节点怎么用、Lua 怎么写、平台有什么限制，直接问就行，不用先建工程。</span></a>
</div>''')
body += band('效果', '做出来的样子', '下面都是插件实际做出来的结果。点卡片可以看是怎么做的。', f'''<div class="grid two">
<a class="card demo" href="tutorials/png-assets.html"><div class="media"><img src="img/kingfisher-comparison.png" width="668" height="309" alt="同为 96 × 96 的翠鸟三种做法：3350 个矩形逐像素重绘、240 个旋转图元拟合、115 个文本框挂载 Lua 实绘；下排放大同一处鸟翼。" loading="lazy"></div>
<div class="body"><b>图片变成界面图标</b><span>一只翠鸟胸针，用 115 个文本框拼出来。翅膀上的金线和鸟嘴都还清楚，和逐像素重绘几乎一样。</span></div></a>
<a class="card demo" href="tutorials/whitebox-model.html"><div class="media"><img src="img/mech-turntable.webp" width="480" height="460" alt="用白盒拼成的原创机甲「守望者」原地转一圈：右手拄着挂灯的长戟，左臂举盾，背后是推进器和两片翼板。" loading="lazy"></div>
<div class="body"><b>白盒拼出三维模型</b><span>一台原创的守卫机甲，用 994 个编辑器自带的白盒零件拼成，导入后是一个能反复摆放的元件。</span></div></a>
<a class="card demo" href="tutorials/png-assets.html#动画"><div class="media"><img src="img/kingfisher-motion.webp" width="492" height="221" alt="左侧为 96 × 96 的翠鸟，右侧四倍放大主翼。暖白高光沿金边滑向翼根，稍停后回到翼尖。" loading="lazy"></div>
<div class="body"><b>给图标加动画</b><span>让一道高光沿着翅膀的金边来回滑动。</span></div></a>
<a class="card demo" href="tutorials/lua-errors.html"><div class="media"><pre><code class="language-lua"><span class="c">-- 第 3 行：少了一个 end</span>
local function on_click()
    print("clicked")
<ins>end</ins>

<span class="c">-- 这里要填 false，不是文字 "false"</span>
script:EnableUpdate(<del>"false"</del><ins>false</ins>)</code></pre></div>
<div class="body"><b>修好脚本报错</b><span>少写了 end、参数类型填错，AI 都能找出来，并直接给出改好的代码。</span></div></a>
</div>''', ' alt')
body += band('准备', '开始前你需要', '三样东西，缺一样都用不起来。', '''<div class="grid">
<div class="card"><b>1. 准备运行环境</b><span>在 Windows x64 或 Linux x86_64（glibc）上安装 Node.js 和 uv。 <a href="install.html#准备">怎么装</a></span></div>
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
<div class="card"><b>从零做一个小游戏</b><span>新建一个空文件夹，在 AI 客户端里打开它，再说清玩法和操作。</span>{q('做一个月亮棋。我和电脑对手「少女」轮流在 3×3 的夜空里放月亮，自己的三轮先连成一线获胜；每方最多三轮，放第四轮时自己最早的那轮落下。界面铺满全屏，有比分，结束后能再来一局。给我试玩，并保留可编辑的工程。')}</div>
<div class="card"><b>改自己的关卡</b><span>打开关卡所在的文件夹，说想改哪里。AI 先给你看修改计划，你确认后它另存一份，原文件不动。</span>{q('我这关玩家走到终点有时候不算通关，帮我找找是哪里出了问题，改好后另存一份给我。')}</div>
</div>''')
body += band('常见问题', '还有疑问？', '会不会改坏关卡、支不支持 Mac、要不要联网、是不是官方插件……都在常见问题里。', '<div class="btns"><a class="btn" href="faq.html">看常见问题</a><a class="btn ghost" href="glossary.html">名词解释</a></div>', ' alt cta')
ld_app = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "千星奇域开发插件",
          "alternateName": ["千星奇域插件", "Miliastra Wonderland", "dsh-miliastra-wonderland"],
          "description": "面向原神「千星奇域」创作者的开源 AI 开发插件，可在 " + CLIENT_LIST + "中使用：查节点和 Lua API、写节点图、排查 Lua 报错、审阅关卡 GIL、制作界面素材。",
          "applicationCategory": "DeveloperApplication", "operatingSystem": ["Windows x64", "Linux x86_64 (glibc)"],
          "license": "https://www.gnu.org/licenses/gpl-3.0.html", "isAccessibleForFree": True,
          "offers": {"@type": "Offer", "price": "0", "priceCurrency": "CNY"},
          "url": BASE, "codeRepository": GH, "downloadUrl": GH + "/releases/latest", "inLanguage": "zh-CN",
          "sameAs": [GH, NPM]}
ld_site = {"@context": "https://schema.org", "@type": "WebSite", "name": "千星奇域插件",
           "alternateName": ["千星奇域开发插件", "Miliastra Wonderland"], "url": BASE, "inLanguage": "zh-CN"}
urls.append(page('index.html', '千星奇域插件：用 AI 制作和开发原神千星奇域关卡',
    '千星奇域插件（千星奇域开发插件）是开源的千星奇域 AI 开发工具，可在 ChatGPT/Codex、Claude 和 DeepSeek Harness（DSH）等客户端中使用：用中文让 AI 制作关卡原型、写节点图、排查 Lua 报错、审阅关卡 GIL、制作界面素材。',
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
<p>插件可在 Windows x64 或 Linux x86_64（glibc）上运行。下面以 Windows 为例。Linux 或云端主机请按<a href="{BLOB}docs/installation.md#linux-和云端环境">Linux 安装指南</a>准备。</p>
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
<p>Windows 用户也可到<a href="{ZIP}">下载页</a>下载 <b>Agent Plugins Windows x64 ZIP</b>。客户端能导入 ZIP 就直接导入；只能选文件夹的话，解压到一个单独的文件夹，选里面有 <code>plugin.json</code> 的那一层。</p>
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
 ('工具', '千星奇域插件是什么样的工具？', '它是一个装进 AI 客户端的千星奇域开发工具。装好后，AI 在同一个对话里就能查千星奇域的节点和 Lua 资料、写节点图并转成 GIA、排查 Lua 报错、审阅并另存关卡 GIL、制作界面素材。你用中文说想做什么就行。', [('install.html', '安装插件')]),
 ('ai', '不会写代码，能用 AI 做千星奇域关卡吗？', '能。你用中文说清想做什么、想改哪里，代码由 AI 来写和检查。你要做的是：说清楚想要什么，看一眼 AI 的修改计划，把做好的文件导入编辑器，进游戏试玩。', [('tutorials/', '看看完整流程')]),
 ('名词', 'GIL、GIA、节点图、Lua 这些词是什么意思？', 'GIL 是整个关卡的文件，GIA 是单独的一份资源（比如一张节点图），节点图是用连线写游戏逻辑的方式，Lua 是写界面脚本的编程语言。', [('glossary.html', '名词解释')]),
 ('客户端', '支持哪些 AI 客户端？', '主要支持 ChatGPT/Codex、Claude/Claude Code 和 DeepSeek Harness（DSH），每次发版都会实测。VS Code（GitHub Copilot）、Cursor、Kiro、Google Antigravity、智谱 ZCode 等支持 Agent Plugins 插件标准的客户端也能安装。网页聊天（比如 Claude 网页版）只能查资料，不能处理文件。', [('install.html#更多', '更多客户端的安装步骤')]),
 ('准备', '安装前电脑要准备什么？', 'Windows x64 或 Linux x86_64（glibc），装好 Node.js（22 或更新，DSH 要 24.9 或更新）和 uv。uv 会自动准备 Python，你不用自己装 Python。', [('install.html#准备', '一步步准备')]),
 ('装好了吗', '怎么知道插件装好了？', '开一个新对话，问 AI「检查一下千星奇域插件能不能用」。它会运行插件的自检，告诉你哪些正常、哪些还缺。DSH 里也可以直接输入 /miliastra-check。', [('install.html#确认', '装好后确认')]),
 ('dsh', 'DSH 怎么安装千星奇域插件？', '在 DeepSeek Harness 里打开「插件 → 添加插件」，输入 dsh-miliastra-wonderland，装好后点「立即启用」。DSH 0.3 需要插件 1.4.5 或更新的版本。', [('dsh.html', 'DSH 安装与使用')]),
 ('节点图', '能用 AI 写千星奇域节点图吗？', '能。说出想要的效果，AI 会查好要用的节点，连好图，检查接线，再转成能导入编辑器的 GIA 文件。要放进已有关卡时，会先给你看修改计划。', [('tutorials/node-graph.html', '用 AI 写节点图')]),
 ('lua', 'Lua 脚本报错怎么办？', '把脚本交给 AI。它会告诉你是第几行、为什么错，给出改好的代码，再检查一遍确认没问题。', [('tutorials/lua-errors.html', '修好 Lua 报错')]),
 ('安全', '会不会改坏我的关卡？', '不会直接改你的原文件。AI 先给出修改计划，你同意后，它把改好的版本存成一个新文件，并自动核对：原文件没被动过，新文件只改了计划里的地方。导入编辑器前，还是建议你自己再看一眼。', [('tutorials/gil-review.html', '安全地改关卡')]),
 ('mac', '支持 Mac 吗？需要联网吗？', '目前支持 Windows x64 和 Linux x86_64（glibc）。macOS 尚未纳入测试。第一次启动时 uv 要下载组件，需要联网，之后查资料可以不联网。AI 客户端本身是否要联网，看各家的规定。', [(BLOB + 'docs/installation.md#运行要求', '详细运行要求')]),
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
urls.append(page('faq.html', '常见问题：千星奇域 AI 开发插件', '千星奇域开发插件常见问题：它是什么样的千星奇域工具、不会写代码能不能用 AI 做千星奇域关卡、支持哪些 AI 客户端、安装前要准备什么、怎么确认装好了、会不会改坏关卡、关卡文件会不会被上传。', body, h1='常见问题', ld=[ld_faq], crumbs=[('', '首页')], toc=[(i, qq) for i, qq, _, _ in faqs]))


# ---------- DSH ----------
body = f'''<p class="lead">如果你用的是 DeepSeek Harness（DSH），按包名就能装上千星奇域开发插件。装好后，在对话里就能查节点和 Lua、写节点图、检查和修改关卡文件。</p>
<h2>安装</h2>
<ol class="steps"><li><b>打开插件页</b>在 DeepSeek Harness 里打开「插件 → 添加插件」。</li>
<li><b>输入包名</b>在「包名或地址」里粘贴 <code>dsh-miliastra-wonderland</code>，点安装。</li>
<li><b>启用</b>装好后点「立即启用」，然后开一个新对话。</li></ol>
<p>DSH 0.3 需要插件 1.4.5 或更新的版本。以前用 GitHub 地址装过的，先把旧的卸载，再按包名重新装。 <a href="{NPM}">npm 包页面</a></p>
<h2>电脑要求</h2>
<ul><li>Windows x64 或 Linux x86_64（glibc）。</li><li>装好 Node.js 24.9 或更新的版本（DSH 自己也需要它）。没有的话，到 Node.js 官网下载安装即可。</li><li>装好 uv。插件用它自动准备 Python，你不用自己装 Python。第一次准备时要联网。 <a href="install.html#准备">Node.js 和 uv 怎么装</a></li></ul>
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
 ('dsh-版本', '千星奇域插件支持哪些 DSH 版本？', '插件可安装在 DSH 0.2.2-rc.5 到 0.3.x 上。使用 DSH 0.3 时，插件需为 1.4.5 或更高版本。每次正式发布前，我们只在 npm 标记为 latest 的 DSH 版本上安装并测试插件。旧版 DSH 运行正常时可以继续用，但我们不再逐个验收。遇到兼容问题时，请先升级 DSH。'),
 ('dsh-包名', 'DSH 千星奇域插件的包名是什么？', 'dsh-miliastra-wonderland。在 DeepSeek Harness 里按这个名字安装就行，不用填 GitHub 地址。'),
 ('dsh-更新', '在 DSH 里怎么更新千星奇域插件？', '打开插件详情，检查并安装新版本。以前用 GitHub 地址装的，先卸载旧的，再按包名重新安装并启用。'),
 ('dsh-区别', '在 DSH 里用和在 ChatGPT/Codex、Claude 里用有什么不同？', '能做的事完全一样。区别只在安装方式：DSH 按包名安装，其他客户端从插件市场安装。另外 DSH 可以输入 /miliastra-check 直接看自检结果。'),
]
body += '<h2 id="dsh-常见问题">DSH 常见问题</h2><dl class="faq">' + ''.join(
    f'<dt id="{i}">{qq}</dt><dd>{html.escape(a)}</dd>' for i, qq, a in dsh_faqs) + '</dl>'
body += '<p>想先了解 AI 能帮你做到哪一步，看<a href="tutorials/">千星奇域开发教程</a>。</p>'
ld_dsh = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": qq, "acceptedAnswer": {"@type": "Answer", "text": a}} for _, qq, a in dsh_faqs]}
urls.append(page('dsh.html', 'DSH 千星奇域插件：在 DeepSeek Harness 中安装原神千星奇域开发插件', 'DSH 千星奇域插件安装和使用：在 DeepSeek Harness 中输入包名 dsh-miliastra-wonderland 并启用，然后用中文查节点、写节点图、修 Lua、改关卡。附支持的 DSH 版本和更新方法。', body, h1='在 DeepSeek Harness（DSH）中使用千星奇域插件', ld=[ld_dsh], crumbs=[('', '首页'), ('install.html', '安装')]))

# ---------- tutorials ----------
TUT = [
 ('moon-chess.html', '从一句话做出千星奇域月亮棋', '一句话做出铺满全屏、和电脑对手「少女」对弈的月亮棋，再改规则、放进别的关卡。', ['一个空文件夹', '接进大厅时：大厅的 GIL']),
 ('node-graph.html', '用 AI 写千星奇域节点图', '说出想要的效果，AI 查节点、连好图，转成能导入编辑器的文件。', ['想要的效果', '放进关卡时：你的 GIL']),
 ('lua-errors.html', '千星奇域 Lua 报错怎么修', '找到出错的那一行和原因，改好后再检查一遍。', ['报错的 Lua 文件，或两行示例代码']),
 ('gil-review.html', '安全地修改千星奇域关卡', '先看修改计划，同意后另存新文件，原文件一点不动。', ['示例关卡 entrance.gil（可下载）']),
 ('png-assets.html', '把图片做成千星奇域界面素材', '把图片做成界面图标或小动画，先看预览再决定。', ['一张 PNG 图片', '界面还能放多少个控件']),
 ('whitebox-model.html', '用白盒拼千星奇域 3D 模型', '说出想要的造型，AI 用编辑器自带的白盒拼成模型，手机上就能转着看。', ['想要的造型、姿势和配色']),
]
body = '''<p class="lead">装上插件后，ChatGPT/Codex、Claude 或 DeepSeek Harness（DSH）里的 AI 就能用你电脑上的工具：查千星奇域的资料，写节点图和脚本，检查和修改关卡文件。你用中文说想做什么，它来动手。下面每篇教程都告诉你两件事：发什么话给 AI，以及你应该看到什么。</p>
<h2 id="教程">跟着做</h2>
<div class="rows">''' + ''.join(
    f'<a class="row" href="{f}"><b>{t}</b><span>{d}</span><span class="prep">' + ''.join(f'<i>{x}</i>' for x in prep) + '</span></a>' for f, t, d, prep in TUT) + f'''</div>
<p>没装插件的话，先<a href="../install.html">装好插件</a>；看不懂的词可以查<a href="../glossary.html">名词解释</a>。</p>
<h2 id="流程">从一句话到能导入的关卡</h2>
<p>不管做什么，大致都是这五步。</p>
<ol class="steps">
<li><b>安装插件</b>准备 Windows x64 或 Linux x86_64（glibc），装好 Node.js 和 uv，再在你的 AI 客户端里装上插件。ChatGPT/Codex、Claude 从插件市场装，DSH 按包名装，其他客户端填 GitHub 地址或导入 ZIP。 <a href="../install.html">安装步骤</a></li>
<li><b>打开一个文件夹</b>从零开始做，就新建一个空文件夹；改已有的关卡，就打开放着关卡文件（GIL）的文件夹。AI 客户端会问你是否允许访问，选允许。</li>
<li><b>用一句话说清玩法</b>写明谁来玩、怎么操作、什么时候算赢、结束后怎么办。说得越具体，第一版越接近你想要的。
{q('帮我做一个月亮棋。3×3 的夜空棋盘，我和电脑对手「少女」轮流放月亮，自己的三轮月亮先连成一线获胜。每方最多三轮月亮，放第四轮时自己最早的那轮先落下。30 手没人连线算平局。界面铺满全屏，要有比分和再来一局，我也要能接着改规则。')}</li>
<li><b>等 AI 做好并检查</b>节点图会先检查接线再转换，脚本会先查语法再核对用法。要改已有关卡时，它会先给你看修改计划，你同意后才另存新文件，原文件不动。</li>
<li><b>导入编辑器试玩</b>把做好的 GIL 或 GIA 文件导入千星奇域编辑器，进游戏玩一遍。游戏里的显示效果和流畅度，要你自己看过才算数。</li>
</ol>
<figure class="shot"><img src="../img/moon-chess.png" width="1600" height="900" alt="用插件做出的月亮棋：铺满全屏的夜空棋盘，中间那轮金月调暗，写着「将落」。" loading="lazy"><figcaption>上面那句话做出的月亮棋，来自插件的软件回放截图。 <a href="moon-chess.html">完整教程</a></figcaption></figure>
<h2 id="分工">AI 做什么，你做什么</h2>
<div class="grid">
<div class="card"><b>AI 负责</b><span>查节点和 Lua 的真实用法，写节点图和脚本，按报错修好；改关卡前先列出修改计划，你同意后另存新文件并自动核对；把图片做成界面素材；不开编辑器先给你看预览。</span></div>
<div class="card"><b>你负责</b><span>说清想做什么、想改哪里；看一眼修改计划，同意了再让它动手；把做好的文件导入编辑器，进游戏试玩，决定留什么、改什么。</span></div>
</div>
<h2 id="限制">开始前要知道的</h2>
<ul>
<li>无桌面的 Linux 主机可生成预览和回放。鼠标试玩需要图形桌面和 Tcl/Tk。</li>
<li>这是社区做的开源插件，不是官方的，插件本身免费；AI 客户端按它自己的方式收费。</li>
<li>插件不会直接改你的原关卡文件，但导入编辑器前，还是建议你自己再看一眼。</li>
</ul>
<h2 id="分享">做好了，分享出来</h2>
<p>希望帮助插件改进和帮助其他创作者开发，欢迎分享你的关卡、资产和节点图（GIL、GIA文件）到<a href="{HUB}">资产中心</a>。 <a href="{HUB}share.html">分享作品</a></p>
<div class="more">其他问题见<a href="../faq.html">常见问题</a>。想看更技术的版本（工具参数、命令行复现），见 GitHub 上的<a href="{BLOB}samples/creator-demos/README.md">创作者教程</a>。</div>'''
urls.append(page('tutorials/index.html', '千星奇域开发教程：用 AI 制作关卡、写节点图、修 Lua', '用千星奇域插件让 AI 制作和开发原神千星奇域关卡：完整流程、AI 和你各自负责什么，以及从一句话做月亮棋、写节点图、修 Lua 报错、安全地修改关卡、把图片做成界面素材、用白盒拼 3D 模型六篇教程。', body, h1='用 AI 制作千星奇域关卡', crumbs=[('', '首页')]))
# 旧的「AI 制作」页已并入教程，保留地址跳转，旧链接和锚点不失效。
(OUT / 'ai.html').write_text(f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>已移到教程 · 千星奇域开发插件</title>
<meta name="robots" content="noindex"><link rel="canonical" href="{BASE}tutorials/"><meta http-equiv="refresh" content="0; url=tutorials/">
<script>location.replace('tutorials/' + location.hash)</script></head>
<body><p>这一页已并入<a href="tutorials/">千星奇域开发教程</a>。</p></body></html>
''', encoding='utf-8')
# 井字棋教程已换成月亮棋，旧地址跳到新教程，搜索引擎收录的链接不失效。
(OUT / 'tutorials').mkdir(parents=True, exist_ok=True)
(OUT / 'tutorials' / 'tic-tac-toe.html').write_text(f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>井字棋教程已换成月亮棋</title>
<meta name="robots" content="noindex"><link rel="canonical" href="{BASE}tutorials/moon-chess.html"><meta http-equiv="refresh" content="0; url=moon-chess.html">
</head><body><p><a href="moon-chess.html">井字棋教程已换成月亮棋</a></p></body></html>
''', encoding='utf-8')
TUT_WORDS = {
 'zh': dict(prev='← 上一篇', next='下一篇 →', pn='上一篇和下一篇', prep='准备：', sep='；', end='。', suffix=' · 千星奇域开发插件', home='首页', tut='教程',
            more='想看更技术的版本（工具参数、命令行复现），见 GitHub 上的<a href="{src}">原教程</a>。<br>另见：<a href="./">教程目录</a> · <a href="../glossary.html">名词解释</a> · <a href="../faq.html">常见问题</a>'),
 'en': dict(prev='← Previous', next='Next →', pn='Previous and next tutorial', prep='You need: ', sep='; ', end='.', suffix=' · Miliastra Wonderland Plugin', home='Home', tut='Tutorials',
            more='For the technical version (tool arguments, command-line reproduction), see the <a href="{src}">original tutorial</a> on GitHub (in Chinese).<br>See also: <a href="./">All tutorials</a> · <a href="../glossary.html">Glossary</a> · <a href="../faq.html">FAQ</a>'),
}
def tut(fname, h1, desc, body, src):
    T, w = (TUT if LANG == 'zh' else TUT_EN), TUT_WORDS[LANG]
    k = [t[0] for t in T].index(fname)
    pn = ''
    if k > 0: pn += f'<a class="pv" href="{T[k-1][0]}"><small>{w["prev"]}</small>{T[k-1][1]}</a>'
    if k < len(T) - 1: pn += f'<a class="nx" href="{T[k+1][0]}"><small>{w["next"]}</small>{T[k+1][1]}</a>'
    prep = '<p class="note">' + w['prep'] + w['sep'].join(T[k][3]) + w['end'] + '</p>'
    m = re.match(r'\s*(<p class="lead">.*?</p>)', body, re.S)
    body = (m.group(1) + prep + body[m.end():]) if m else prep + body
    body += f'<nav class="pn" aria-label="{w["pn"]}">{pn}</nav>'
    body += '<div class="more">' + w['more'].format(src=BLOB + src) + '</div>'
    urls.append(page('tutorials/' + fname, h1 + w['suffix'], desc, body, h1=h1, crumbs=[('', w['home']), ('tutorials/', w['tut'])]))

tut('moon-chess.html', '从一句话做出千星奇域月亮棋', '用千星奇域开发插件，一句话做出铺满全屏、和电脑对手「少女」对弈的月亮棋关卡，再改规则、放进已有的大厅。', f'''
<p class="lead">月亮棋出自原神伴月纪闻「夜空中的月亮」，是加了一条规则的井字棋：每方最多三轮月亮，放第四轮时，自己最早放的那轮会落下。装好插件后，新建一个空文件夹，在 AI 客户端里打开它，然后用一句话说清玩法。</p>
<h2>做出来给我玩</h2>
{q('帮我做一个月亮棋。3×3 的夜空棋盘，我和电脑对手「少女」轮流放月亮，自己的三轮月亮先连成一线获胜。每方最多三轮月亮，放第四轮时自己最早的那轮先落下。30 手没人连线算平局。界面铺满全屏，要有比分和再来一局，我也要能接着改规则。')}
<p>AI 会先建好棋盘的工程，再生成关卡文件 <code>level.gil</code>。如果你的 AI 客户端能运行命令，还可以让它打开一个试玩窗口：点空格放月亮；下一步就要落下的那轮月亮会变暗，标着「将落」；连成一线的三格会变亮，随后弹出结算卡片写明谁赢了，右边记着比分。点「再来一局」换另一方先手。整个画面都是棋盘和夜空，小地图、摇杆这些系统界面会隐藏。</p>
<figure class="shot"><img src="../img/moon-chess.png" width="1600" height="900" alt="第 3 局轮到你：棋盘中间那轮金月调暗，写着「将落」，比分 1 : 1。" loading="lazy"><figcaption>第一版的软件回放截图。打开试玩窗口需要图形桌面和 Tcl/Tk。</figcaption></figure>
<h2>改一下，其他照旧</h2>
{q('把平局改成 20 手。棋盘外观、配色、胜负规则、少女和按钮都不变。第一版留着，我想用同样的走法比较。')}
<p>AI 只改平局的手数，另存成第二版。两版按同样的顺序落子：第一版下到第 30 手才判平局，第二版到第 20 手就判平局。除了规则说明里的手数，两版的棋盘一模一样。</p>
<h2>放进另一个关卡</h2>
{q('把刚才 20 手平局的棋盘接到这个大厅，保留大厅原来的标题和脚本。先告诉我准备挂在哪，等我确认再另存。')}
<p>把大厅的关卡文件给 AI，它会找到界面里适合放棋盘的位置，写进修改计划给你看。你同意后，得到一份新的关卡文件，大厅原来的内容都还在，棋盘四周留出画面边缘，不挡住大厅顶部的标题。最后把它导入编辑器，进游戏下一局确认。</p>
''', 'samples/creator-demos/moon/README.md')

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
<pre><code class="language-lua">local function on_click()
    print("clicked")</code></pre>
{q('请查出 button.lua 为什么报错，给我原始行号和修复代码，另外保存并复检。保留我的源文件。')}
<p>AI 会告诉你：读到第 3 行文件就结束了，第 1 行开始的函数缺少表示结束的 <code>end</code>。它把改好的版本存成 <code>button-fixed.lua</code>，再检查一遍，确认没问题。</p>
<pre><code class="language-lua">local function on_click()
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
<p class="lead">千星奇域的界面不能直接放任意图片，但可以用很多小控件（图片框、文本框）把图片拼出来。插件会比较几种拼法，给你看预览，再生成一份 Lua 脚本，挂到界面上就能显示。</p>
<h2>翠鸟胸针</h2>
<p>目标：把一枚 192 × 192 的翠鸟胸针（<a href="{DL}samples/creator-demos/png/kingfisher.png">下载原图</a>）缩小放进 96 × 96 的图标位。界面上能放的控件有上限，假设最多还能用 240 个。</p>
<figure><img src="../img/kingfisher-comparison.png" width="668" height="309" alt="同为 96 × 96 的翠鸟三种做法：左为 3350 个矩形逐像素重绘，中为 240 个旋转图元拟合，右为 115 个文本框执行挂载 Lua 后的素材预览；下排把同一处鸟翼放大三倍。" loading="lazy"><figcaption>左：3350 个矩形，每个像素一个，只用来对比；中：240 个旋转的矩形、椭圆和三角形；右：115 个文本框。</figcaption></figure>
{q('把 kingfisher.png 做成 96 × 96 的界面胸针。我扣除已有控件和预留后，最多还能增加 240 个。请比较图片框和文本框，给我看翼缘细节，再用我提供的文本框模板索引生成挂载脚本并运行软件预览。')}
<p>结果：240 个旋转图元已经能保住翅膀上的金线和鸟嘴；115 个文本框每一行都能分段上色，和逐像素的左图几乎一样，用的控件还更少。</p>
<h2>放进自己的关卡</h2>
<ol><li>在编辑器的「界面控件组库 → 客户端控件模板」里，新建一个以文本框为根的模板，记下它的编号（模板索引）。</li>
<li>打开 AI 生成的 Lua 脚本，把第一行里的模板编号换成你自己的。</li>
<li>把脚本挂到界面中间放胸针的位置，进游戏看看翅膀边缘、鸟嘴和每行之间的接缝。</li></ol>
<h2 id="动画">让翅膀的金线动起来</h2>
<p>同一只翠鸟还可以加一道沿着金边滑动的高光。播放时只移动一个外层容器，不用重画整只鸟。</p>
<figure><img src="../img/kingfisher-motion.webp" width="492" height="221" alt="左侧为 96 × 96 的翠鸟，右侧四倍放大主翼。暖白高光沿金边滑向翼根，稍停后回到翼尖。" loading="lazy"><figcaption>软件预览的循环动画。游戏里的显示和流畅度，还要你进游戏确认。</figcaption></figure>
{q('保留这只翠鸟的喙尖、眼睛和羽翼细线，让一道珠光沿金边滑动。整屏最多 240 个控件，包含胸针的挂载根。给我挂载 Lua 和一段循环预览，告诉我播放时到底更新了什么。')}
''', 'samples/creator-demos/png/README.md')

tut('whitebox-model.html', '用白盒拼千星奇域 3D 模型', '用千星奇域开发插件把一句话变成白盒拼的 3D 模型：先在手机或电脑上转着看，再作为元件导入编辑器，或者直接放进关卡。', f'''
<p class="lead">千星奇域编辑器不能导入外面做好的 3D 模型，但自带一组可以改大小、改颜色的白盒：长方体、球、圆柱、圆锥、棱柱和棱锥。你说出想要的样子，AI 用这些白盒把它拼出来。</p>
<h2>守望者机甲</h2>
<p>目标：一台站在关卡入口当地标的守卫机甲，造型原创，拄着长戟、举着盾。</p>
<figure><img src="../img/mech.png" width="1336" height="618" alt="同一台原创机甲的三张插件三维预览：左为按部件拆开的 994 个白盒零件，中为拼成一个元件的整机，右为头胸近景。" loading="lazy"><figcaption>左：按部件拆开，一共 994 个白盒；中：拼好的整机，是一个元件；右：头和胸的近景，斜面是用三棱柱和长方体拼的。</figcaption></figure>
{q('用白盒拼一台守卫机甲，放在关卡入口当地标，高约 10 米。造型原创，不要照现成动画里的机体做。头部像一盏灯塔，右手拄长戟，左手举盾，站姿稳，两脚前后错开。象牙白为主，深青和黄铜点缀。一个元件装下，先给我看能转动的预览。')}
<p>AI 会给你一个预览网页，手机和电脑都能打开，拖动就能转着看。</p>
<figure><img src="../img/mech-turntable.webp" width="480" height="460" alt="守望者机甲原地转一圈，能看到正面的灯罩、侧面的裙甲和背后的推进器。" loading="lazy"><figcaption>插件三维预览转一圈。导入后造型和颜色一样，光照会不同。</figcaption></figure>
<h2>怎么说，拼得更好看</h2>
<ul><li><b>先说用途和轮廓</b>：放在哪、多高、远远看过去最显眼的是什么。</li>
<li><b>再说姿势和配色</b>：站着还是走着，手里拿什么，主色和点缀色各是什么。</li>
<li><b>最后按部位改</b>：看过预览，再说哪里要动、哪里别动。</li></ul>
{q('盾再往正面转一点，别挡住左腿。肩甲下面多加一层，颜色和裙甲一致。其他都不动。')}
<h2>放进自己的关卡</h2>
<ol><li>只要模型：导入 AI 给的 GIA 文件，模型会出现在元件库里，可以反复摆放。</li>
<li>要完整关卡：告诉 AI 放在哪、朝哪边，它把模型和场景一起写进一个 GIL。</li></ol>
{q('把这台机甲放到关卡入口，朝向出生点，脚下加一个圆形展台。直接给我能导入的完整关卡。')}
<p>一个元件最多装 999 个零件，更大的模型会自动拆成几个元件。零件越多越占关卡的额度，远处的模型可以让 AI 拼得简单一些。</p>
''', 'samples/creator-demos/mech/README.md')


# ================= English =================
# 英文页和上面的中文页一一对应，写在 en/ 下。链接里的锚点用英文，图片多退一层目录。
LANG = 'en'
MAIN_EN = [
 ('chatgpt', 'ChatGPT / Codex', 'Desktop app and Codex CLI', f'''<h4>Desktop app</h4><ol><li>Open "Plugins", find the <b>Miliastra Wonderland</b> marketplace and install the plugin of the same name.</li>
<li>If the marketplace isn't listed yet, register it first by running this command in a terminal, then reopen the Plugins page.</li></ol>{cmd('codex plugin marketplace add ' + REPO)}
<h4>Codex CLI</h4><p>Run these in a terminal, then check with <code>codex plugin list</code> that it is enabled.</p>{cmd('codex plugin marketplace add ' + REPO)}{cmd('codex plugin add miliastra-wonderland@miliastra-wonderland')}''',
  [('https://learn.chatgpt.com/docs/plugins', 'ChatGPT plugins'), ('https://learn.chatgpt.com/docs/developer-commands', 'Codex CLI plugin commands')]),
 ('claude', 'Claude / Claude Code', 'Desktop app (Cowork) and Claude Code', f'''<h4>Claude desktop app</h4><ol><li>Open "Customize → Plugins → Add marketplace", choose to add from a repository, and paste:</li></ol>{cmd(REPO)}<ol start="2"><li>Find <b>Miliastra Wonderland</b> in the list and install it.</li></ol>
<p>For the AI to work with files on your computer, use it in Cowork; web chat can only read the plugin's guidance. If your work or school account restricts plugin marketplaces, ask your administrator to allow it.</p>
<h4>Claude Code</h4><p>Run in a terminal:</p>{cmd('claude plugin marketplace add ' + REPO)}{cmd('claude plugin install miliastra-wonderland@miliastra-wonderland')}
<p>You can also type <code>/plugin marketplace add {REPO}</code> in a Claude Code conversation, then <code>/plugin install miliastra-wonderland@miliastra-wonderland</code>.</p>''',
  [('https://support.claude.com/en/articles/13837440-use-plugins-in-claude', 'Claude plugins'), ('https://code.claude.com/docs/en/plugins/install', 'Claude Code plugins')]),
 ('dsh', 'DeepSeek Harness (DSH)', 'Install by package name', f'''<ol><li>Open "Plugins → Add plugin" and paste this into the package name or URL field:</li></ol>{cmd('dsh-miliastra-wonderland')}<ol start="2"><li>When it is installed, click "Enable now" and start a new conversation.</li></ol>
<p>If you installed it from the GitHub URL before, uninstall the old one first, then reinstall by package name. <a href="dsh.html">DSH details and version requirements</a></p>''',
  [(NPM, 'npm package page')]),
]
MORE_EN = [
 ('vscode', 'VS Code / GitHub Copilot', f'''<ol><li>Make sure <code>chat.plugins.enabled</code> is turned on in settings. On work accounts an administrator may set this.</li>
<li>Open the Command Palette, run "Chat: Install Plugin from Source" and enter the repository URL:</li></ol>{cmd(GH)}<p>The first time you install from a new source, VS Code asks whether you trust it. Confirm.</p>''', ('https://code.visualstudio.com/docs/copilot/customization/agent-plugins', 'VS Code agent plugins')),
 ('cursor', 'Cursor', f'''<ol><li>In Cursor's plugin settings, choose to add from a GitHub repository and enter:</li></ol>{cmd(REPO)}<ol start="2"><li>Install <b>Miliastra Wonderland</b>, then start a new Agent conversation.</li></ol>''', ('https://cursor.com/docs/plugins', 'Cursor plugins')),
 ('kiro', 'Kiro', f'''<ol><li>Open the Powers panel, add a custom Power, choose to import from GitHub and enter the repository URL:</li></ol>{cmd(GH)}<p>You can also <a href="{ZIP}">download the ZIP</a>, extract it, and install the folder that contains <code>plugin.json</code>.</p>''', ('https://kiro.dev/docs/powers/installation/', 'Kiro Powers installation')),
 ('antigravity', 'Google Antigravity', f'''<ol><li>In the Plugins settings, choose to install from a GitHub URL and enter:</li></ol>{cmd(GH)}<p>You can also <a href="{ZIP}">download the ZIP</a>, extract it and install from the local folder.</p>''', ('https://antigravity.google/docs/plugins', 'Antigravity plugins')),
 ('zcode', 'Zhipu ZCode', f'''<ol><li><a href="{ZIP}">Download the ZIP</a> and extract it to a folder of its own.</li>
<li>On the Plugins page in settings, add a marketplace, choose the folder you just extracted, then install <b>Miliastra Wonderland</b>.</li><li>Start a new session.</li></ol>''', None),
 ('other', 'Other clients', f'''<p>Clients that support the Agent Plugins standard and can start a local MCP server can usually install it: if you can enter a GitHub address, enter <code>{REPO}</code>; if you can only import files, <a href="{ZIP}">download the ZIP</a> and import it directly, or extract it and choose the folder that contains <code>plugin.json</code>.</p>''', ('https://agent-plugins.org/', 'Agent Plugins standard')),
]
MORE_NAMES_EN = ', '.join(n for i, n, _, _ in MORE_EN if i != 'other')

# ---------- en: index ----------
hero = f'''<div class="hero"><div class="w"><div>
<span class="eyebrow">Miliastra Wonderland · Open source · Free</span>
<h1>Build Genshin Impact <span class="nw">Miliastra Wonderland</span> levels with AI</h1>
<p>Tell the AI what you want to make. It looks things up, writes node graphs and scripts, and checks and edits your level files. Import the results into the Miliastra Wonderland editor and play them in the game. No coding required.</p>
<ul class="chips"><li class="lbl">Works in</li>''' + ''.join(f'<li><a href="install.html#{i}">{n}</a></li>' for i, n in [('chatgpt', 'ChatGPT/Codex'), ('claude', 'Claude'), ('dsh', 'DeepSeek Harness (DSH)')]) + f'''<li class="more-c"><a href="install.html#more">More →</a></li></ul>
<div class="btns"><a class="btn" href="#install">Install the plugin</a><a class="btn ghost" href="tutorials/">Tutorials</a><a class="btn ghost sub" href="{HUB}en/share.html"><span>Share GIL / GIA</span><small>Help improve the plugin and other creators</small></a></div>
</div><figure class="shot"><img src="../img/moon-chess.png" width="1600" height="900" alt="Moon Chess made with the plugin: a full-screen night-sky board where the dimmed gold moon in the centre is marked as about to set."><figcaption>Moon Chess made from one sentence, captured from the plugin's software replay.</figcaption></figure>
</div></div>'''
body = band('what', 'What it can do', 'Not sure what GIL, node graph or Lua mean? See the <a href="glossary.html">glossary</a>.', '''<div class="grid">
<a class="card" href="tutorials/moon-chess.html"><b>Make a mini-game from one sentence</b><span>Describe how to play, the controls and when someone wins. The AI makes a playable first version, and you keep refining it.</span></a>
<a class="card" href="tutorials/node-graph.html"><b>Write node graphs</b><span>Describe the effect, like "open the door 3 seconds after stepping on a trap". The AI looks up the nodes, wires the graph and turns it into a file the editor can import.</span></a>
<a class="card" href="tutorials/lua-errors.html"><b>Fix script errors</b><span>When a script fails, the AI tells you which line and why, fixes it and checks it again.</span></a>
<a class="card" href="tutorials/gil-review.html"><b>Edit an existing level</b><span>The AI reads your level first and says what it plans to change. Once you agree, it saves the edited version as a new file and leaves the original alone.</span></a>
<a class="card" href="tutorials/png-assets.html"><b>Turn images into UI assets</b><span>Turn an image into an icon or small animation for the game UI. Preview it first and use it once you're happy.</span></a>
<a class="card" href="faq.html#reference"><b>Ask anytime</b><span>How a node works, how to write some Lua, what the platform limits are: just ask, no project needed.</span></a>
</div>''')
body += band('results', 'What it makes', 'Everything below was actually made by the plugin. Click a card to see how.', '''<div class="grid two">
<a class="card demo" href="tutorials/png-assets.html"><div class="media"><img src="../img/kingfisher-comparison.png" width="668" height="309" alt="The same 96 × 96 kingfisher made three ways: 3350 rectangles redrawn pixel by pixel, 240 fitted shapes, and 115 text boxes drawn by mounted Lua; the bottom row enlarges the same part of the wing." loading="lazy"></div>
<div class="body"><b>Images become UI icons</b><span>A kingfisher brooch built from 115 text boxes. The gold lines on the wing and the beak stay sharp, very close to the pixel-by-pixel version.</span></div></a>
<a class="card demo" href="tutorials/whitebox-model.html"><div class="media"><img src="../img/mech-turntable.webp" width="480" height="460" alt="The Watcher, an original mech built from whitebox shapes, turning once: a lantern halberd in the right hand, a shield on the left arm, thrusters and two hanging wing plates on the back." loading="lazy"></div>
<div class="body"><b>Whitebox shapes become a 3D model</b><span>An original guard mech built from 994 of the editor's own whitebox shapes. Once imported, it is a single element you can place again and again.</span></div></a>
<a class="card demo" href="tutorials/png-assets.html#animation"><div class="media"><img src="../img/kingfisher-motion.webp" width="492" height="221" alt="A 96 × 96 kingfisher on the left and its main wing enlarged four times on the right. A warm white highlight slides along the gold edge toward the wing root, pauses, then returns to the tip." loading="lazy"></div>
<div class="body"><b>Animate an icon</b><span>A highlight slides back and forth along the gold edge of the wing.</span></div></a>
<a class="card demo" href="tutorials/lua-errors.html"><div class="media"><pre><code class="language-lua"><span class="c">-- Line 3: missing an end</span>
local function on_click()
    print("clicked")
<ins>end</ins>

<span class="c">-- This needs false, not the text "false"</span>
script:EnableUpdate(<del>"false"</del><ins>false</ins>)</code></pre></div>
<div class="body"><b>Fix script errors</b><span>A missing end or a wrong argument type: the AI finds it and gives you the fixed code.</span></div></a>
</div>''', ' alt')
body += band('prepare', 'What you need', 'Three things. Without any one of them it won\'t work.', '''<div class="grid">
<div class="card"><b>1. Set up your environment</b><span>Install Node.js and uv on Windows x64 or Linux x86_64 (glibc). <a href="install.html#prepare">How to install them</a></span></div>
<div class="card"><b>2. An AI client</b><span>Pick one of ChatGPT/Codex, Claude or DeepSeek Harness (DSH). For Claude, use Claude Code or Cowork; web chat can only look things up. Other clients that support plugins work too; see <a href="install.html#more">more clients</a>.</span></div>
<div class="card"><b>3. The Miliastra Wonderland editor</b><span>Files the AI makes are imported into the editor, then played in the game. Whether it's fun is something only you can tell by playing it.</span></div>
</div>''')
tabs = ''.join(f'<button type="button" role="tab" id="t-{i}" aria-controls="p-{i}" aria-selected="false">{n}</button>' for i, n in TABS) + '<button type="button" role="tab" id="t-more" aria-controls="p-more" aria-selected="false">More</button>'
panels = ''.join(f'<div class="tp" role="tabpanel" id="p-{i}" aria-labelledby="t-{i}"><h3>{n}</h3>{steps}</div>' for i, n, _, steps, _ in MAIN_EN)
panels += f'''<div class="tp" role="tabpanel" id="p-more" aria-labelledby="t-more"><h3>More clients</h3><p class="plain">{MORE_NAMES_EN}, and other clients compatible with Agent Plugins, can all install this plugin. See the <a href="install.html#more">install page</a> for each client's steps.</p>
<p class="plain">If your client can only import files, <a href="{ZIP}">download the ZIP</a> and import it, or extract it and choose the folder that contains <code>plugin.json</code>.</p></div>'''
body += band('install', 'Install', 'Choose your AI client. Once installed, start a new conversation and it\'s ready. Before installing, make sure <a href="install.html#prepare">Node.js and uv</a> are on your computer. If it won\'t install, look <a href="install.html#troubleshoot">here</a>.',
    f'<div class="itabs"><div class="tl" role="tablist" aria-label="Choose an AI client">{tabs}</div>{panels}</div>', ' alt')
body += band('start', 'Three ways to start', 'Once installed, pick the one that matches what you want to do. Copy a request below, send it to the AI, then adapt it to your own case.', f'''<div class="grid">
<div class="card"><b>Ask how to do it</b><span>No project needed: which nodes to use, how to write the Lua, what the limits are.</span>{q('I want a door to open 3 seconds after the player steps on a trap. How should I wire the node graph, and what are the common pitfalls?')}</div>
<div class="card"><b>Make a mini-game from scratch</b><span>Create an empty folder, open it in your AI client, then describe the gameplay and controls.</span>{q("Make Moon Chess. The computer opponent, the Damselette, and I take turns placing moons on a 3×3 night sky, and the first to line up three of their own moons wins. Each side keeps at most three moons; placing a fourth makes that side's oldest moon set. Fill the whole screen, keep score, and start a new round afterwards. Let me play it, and keep an editable project.")}</div>
<div class="card"><b>Edit your own level</b><span>Open the folder with your level and say what to change. The AI shows you an edit plan first; after you confirm, it saves a copy and leaves the original alone.</span>{q("On my level, reaching the finish sometimes doesn't count as clearing it. Find out what's wrong, fix it and save a separate copy for me.")}</div>
</div>''')
body += band('questions', 'Still have questions?', 'Will it break my level, does it support Mac, does it need the internet, is it official… it\'s all in the FAQ.', '<div class="btns"><a class="btn" href="faq.html">Read the FAQ</a><a class="btn ghost" href="glossary.html">Glossary</a></div>', ' alt cta')
ld_app_en = dict(ld_app, name="Miliastra Wonderland Plugin", alternateName=["千星奇域开发插件", "千星奇域插件", "dsh-miliastra-wonderland"],
                 description="Open-source AI development plugin for creators of Genshin Impact's Miliastra Wonderland. Works in ChatGPT/Codex, Claude, DeepSeek Harness (DSH) and other Agent Plugins clients: look up nodes and Lua APIs, write node graphs, fix Lua errors, review GIL levels and make UI assets.",
                 url=BASE + 'en/', inLanguage="en")
ld_site_en = dict(ld_site, name="Miliastra Wonderland Plugin", alternateName=["千星奇域插件", "千星奇域开发插件"], url=BASE + 'en/', inLanguage="en")
urls.append(page('index.html', 'Miliastra Wonderland Plugin: build Genshin Impact Miliastra Wonderland levels with AI',
    'The Miliastra Wonderland plugin is an open-source AI development tool for ChatGPT/Codex, Claude and DeepSeek Harness (DSH): have the AI prototype levels, write node graphs, fix Lua errors, review GIL levels and make UI assets.',
    body, hero=hero, ld=[ld_site_en, ld_app_en]))

# ---------- en: install ----------
def srcs_en(docs): return '<p class="src">Official docs: ' + ' · '.join(f'<a href="{u}">{t}</a>' for u, t in docs) + '</p>' if docs else ''
cl = '<ul class="cl">' + ''.join(f'<li><a href="#{i}"><b>{n}</b><span>{sub}</span></a></li>' for i, n, sub, _, _ in MAIN_EN) + \
     '<li><a class="dash" href="#more"><b>More</b><span>' + MORE_NAMES_EN.replace(', ', ' · ') + ' and others</span></a></li></ul>'
blocks = ''.join(f'<section class="client" id="{i}"><h3>{n}</h3>{steps}{srcs_en(docs)}</section>' for i, n, _, steps, docs in MAIN_EN)
more = ''.join(f'<details class="client" id="{i}"><summary><b>{n}</b></summary>{steps}{srcs_en([doc] if doc else [])}</details>' for i, n, steps, doc in MORE_EN)
body = f'''<p class="lead">Three steps: prepare your computer, install the plugin in your AI client, and start a new conversation to check it works.</p>
<h2 id="clients">Supported clients</h2>
<p>These three are the main ones. Every release is actually installed in each of them and its tools are called. For other clients that support plugins, see "More".</p>
{cl}
<p class="note">For the AI to create and edit files, the client must be able to run tools on your computer (local MCP). Web-only chats, such as Claude on the web or DeepSeek on the web, can only answer questions from the plugin's reference material.</p>
<h2 id="prepare">Prepare your computer</h2>
<p>The tools run on Windows x64 or Linux x86_64 (glibc). These steps cover Windows. For Linux and cloud hosts, see the <a href="{BLOB}docs/installation.md#linux-和云端环境">Linux setup guide (Chinese)</a>.</p>
<ol class="steps">
<li><b>Install Node.js</b>Download the LTS version from the <a href="https://nodejs.org/en/download">Node.js website</a>: version 22 or later, or 24.9 or later for DSH. Or run this in PowerShell:{cmd('winget install OpenJS.NodeJS.LTS')}</li>
<li><b>Install uv</b>uv prepares Python for the plugin automatically, so you don't need to install Python yourself. Run this in PowerShell:{cmd('powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"')}<a href="https://docs.astral.sh/uv/getting-started/installation/">uv installation guide</a></li>
<li><b>Reopen your AI client</b>Newly installed tools are only picked up after the client restarts. The first time you use the plugin, uv downloads what it needs; this needs an internet connection and can take a minute or two.</li>
</ol>
<h2 id="steps">Installation steps</h2>
{blocks}
<h2 id="more">More clients</h2>
<p>These clients support the same plugin standard (Agent Plugins) and can also install the Miliastra Wonderland plugin. They aren't each tested, and menu names may differ from the client's own documentation. Open one to see the steps.</p>
{more}
<h2 id="zip">Install from the ZIP</h2>
<p>On Windows, you can also download the <b>Agent Plugins Windows x64 ZIP</b> from the <a href="{ZIP}">downloads page</a>. If the client can import a ZIP, import it directly; if it can only choose a folder, extract it to a folder of its own and choose the level that contains <code>plugin.json</code>.</p>
<p>To install with PowerShell and register it with Codex or Claude Code in one go, see the <a href="{BLOB}docs/installation.md#用-powershell-安装本地-zip">installation guide</a> (in Chinese).</p>
<h2 id="check">Check it works</h2>
<p>Start a new conversation and ask:</p>
{q('Check whether the Miliastra Wonderland plugin works: are the tools connected, and are Python and the project folder ready?')}
<p>The AI runs the plugin's self-check and tells you what is working and what is missing. In DSH you can also type <code>/miliastra-check</code> in the input box to see the result without waiting for the AI.</p>
<h2 id="update">Update and uninstall</h2>
<ul><li><b>Installed from a marketplace or GitHub</b>: update or uninstall on the client's Plugins page, then start a new conversation.</li>
<li><b>DSH</b>: open the plugin details and check for a new version.</li>
<li><b>Installed from a ZIP</b>: download the new ZIP and import it again. Keep the old folder for now so you can switch back if the new version has problems.</li></ul>
<p>Uninstalling the plugin doesn't touch your project folder. If you didn't set an output folder, files the AI made are in the plugin's own data folder; copy out what you want to keep before uninstalling.</p>
<h2 id="troubleshoot">Can't install or can't use it</h2>
<div class="scroll"><table><thead><tr><th>What you see</th><th>Try this first</th></tr></thead><tbody>
<tr><td>The plugin isn't in the list</td><td>Check that you pasted <code>{REPO}</code> and that the marketplace was added.</td></tr>
<tr><td>Installed, but the AI says it can't call the tools</td><td>Make sure the plugin is enabled and start a new conversation. If it still fails, ask the AI as in "Check it works" above, or look for errors in the client's log.</td></tr>
<tr><td>Node.js is too old, or uv isn't found</td><td>Go back to <a href="#prepare">Prepare your computer</a>, install them, then <b>fully quit</b> and reopen the client.</td></tr>
<tr><td>The first start takes too long or times out</td><td>The first start downloads components. Wait a while and try again in a new conversation; on a slow network, see <a href="{BLOB}docs/runtime-environment.md#使用-pypi-镜像">using a mirror</a> (in Chinese).</td></tr>
<tr><td>The log shows a code like <code>[runtime.xxx]</code></td><td>Look the code up in the <a href="{BLOB}docs/troubleshooting.md#按报错代码查">error code table</a> (in Chinese).</td></tr>
</tbody></table></div>
<p>Still not working? <a href="{GH}/issues/new/choose">Report an issue</a> on GitHub with the self-check result and the exact error.</p>'''
urls.append(page('install.html', 'Install the Miliastra Wonderland plugin: ChatGPT/Codex, Claude, DeepSeek Harness (DSH)',
    'How to install the Miliastra Wonderland plugin: prepare Node.js and uv, install in ChatGPT/Codex, Claude, Claude Code or DeepSeek Harness (DSH), or in VS Code, Cursor, Kiro and more, install from the ZIP, then run the self-check.',
    body, h1='Install the Miliastra Wonderland plugin', crumbs=[('', 'Home')],
    toc=[('clients', 'Supported clients'), ('prepare', 'Prepare your computer'), ('steps', 'Installation steps'), ('more', 'More clients'), ('zip', 'Install from the ZIP'), ('check', 'Check it works'), ('update', 'Update and uninstall'), ('troubleshoot', "Can't install or can't use it")]))

# ---------- en: glossary ----------
terms_en = [
 ('miliastra-wonderland', 'Miliastra Wonderland', "Genshin Impact's level-creation mode. Players use the official editor to make their own levels and mini-games and publish them for others to play."),
 ('editor', 'Miliastra Wonderland editor', 'The official desktop program for making levels. Every file the plugin makes is imported here, then played in the game.'),
 ('ai-client', 'AI client', 'The app you chat with the AI in, such as ChatGPT/Codex, Claude or DeepSeek Harness (DSH). The plugin is installed inside it.'),
 ('plugin', 'Plugin', "An extension installed in the AI client. With it, the AI can use tools on your computer: look up Miliastra Wonderland material and read and write your level files."),
 ('project', 'Project (project folder)', "The folder that holds your level files. The AI can only read and write folders you allow it to access; this is called authorizing. To start from scratch, just create an empty folder."),
 ('gil', 'GIL file', 'The file for a whole level, with the extension .gil, which can be imported into the Miliastra Wonderland editor. When the AI edits a level, this is what it edits.'),
 ('gia', 'GIA file', 'A single resource, with the extension .gia, such as one node graph. After importing it into the editor, attach it to an object in the level.'),
 ('node-graph', 'Node graph', 'The way to write game logic in the editor by connecting nodes. Each block is a node, and lines connect them, like "player enters area → wait 3 seconds → open door".'),
 ('port', 'Port', "The connection points on a node, split into inputs and outputs. Wire them wrong and the node graph won't work correctly."),
 ('graph-code', 'Graph Code', 'A way to write node graphs as text. The AI writes the node graph as text first, then the plugin turns it into a GIA file the editor can import. You usually never need to look at it.'),
 ('lua', 'Lua', 'A programming language. In Miliastra Wonderland it is used for UI scripts, such as "what happens after the button is clicked".'),
 ('lua-api', 'Lua API', 'Ready-made functions the editor provides to Lua scripts. Each one specifies what it expects (its arguments). For example, writing "false" where false is expected causes an error.'),
 ('control', 'Control', 'One element of the game UI, such as a text box, a rectangle or an image. Each UI has a limit on how many controls it can hold.'),
 ('edit-plan', 'Edit plan', 'Before editing a level, the AI lists what it plans to change and from what to what. It only goes ahead after you have read and agreed to it.'),
 ('save-copy', 'Save as a copy', 'The edited level is saved as a new file and the original stays as it was. If something goes wrong, you can go back to the original.'),
 ('software-preview', 'Software preview', "The plugin simulates the result on your computer without opening the editor, to show you roughly what it looks like. The real result still has to be checked in the editor and in the game."),
 ('skill', 'Skill', "Guidance inside the plugin written for the AI, telling it Miliastra Wonderland's rules and how to do things."),
 ('mcp', 'MCP', "A common way for AI clients to call tools on your computer. A normal plugin install doesn't involve it; you only need it when connecting another client by hand."),
 ('dsh', 'DSH', 'Short for DeepSeek Harness, an AI client that can install plugins.'),
 ('agent-plugins', 'Agent Plugins', 'A common format for AI plugins. Plugins built in this format can be installed in Cursor, VS Code, Kiro and other clients that support it. The Miliastra Wonderland plugin is built this way.'),
 ('nodejs-uv', 'Node.js and uv', 'Two free tools the plugin needs to run on your computer. Node.js starts the plugin, and uv prepares Python. You only install them once.'),
]
body = '<p class="lead">You\'ll often see these words when using the plugin. No need to memorize them; come back when you run into one.</p><dl class="faq">' + ''.join(
    f'<dt id="{i}">{t}</dt><dd>{d}</dd>' for i, t, d in terms_en) + '</dl><p>Still something unclear? <a href="' + GH + '/discussions">Ask</a> on GitHub.</p>'
ld_terms_en = {"@context": "https://schema.org", "@type": "DefinedTermSet", "name": "Miliastra Wonderland development glossary", "hasDefinedTerm": [
    {"@type": "DefinedTerm", "name": t, "description": d} for _, t, d in terms_en]}
urls.append(page('glossary.html', 'Glossary: what GIL, GIA, node graph and Lua mean · Miliastra Wonderland Plugin', 'Common Miliastra Wonderland development terms: GIL and GIA files, node graphs and ports, Lua and the Lua API, controls, edit plans, saving a copy, Skills and MCP.', body, h1='Glossary', ld=[ld_terms_en], crumbs=[('', 'Home')], toc=[(i, t) for i, t, _ in terms_en]))

# ---------- en: FAQ ----------
faqs_en = [
 ('ai', "I can't code. Can I make Miliastra Wonderland levels with AI?", "Yes. You describe what you want to make or change, and the AI writes and checks the code. Your part: say clearly what you want, look over the AI's edit plan, import the files into the editor and play them in the game.", [('tutorials/', 'See the whole workflow')]),
 ('terms', 'What do GIL, GIA, node graph and Lua mean?', 'A GIL is the file for a whole level, a GIA is a single resource (such as one node graph), a node graph is game logic written by connecting nodes, and Lua is the programming language for UI scripts.', [('glossary.html', 'Glossary')]),
 ('clients', 'Which AI clients are supported?', 'Mainly ChatGPT/Codex, Claude/Claude Code and DeepSeek Harness (DSH), each tested with every release. VS Code (GitHub Copilot), Cursor, Kiro, Google Antigravity, Zhipu ZCode and other clients that support the Agent Plugins standard can install it too. Web chats (such as Claude on the web) can only look things up and cannot work with files.', [('install.html#more', 'Install steps for more clients')]),
 ('prepare', 'What does my computer need before installing?', "Windows x64 or Linux x86_64 (glibc) with Node.js (22 or later; 24.9 or later for DSH) and uv. uv prepares Python automatically, so you don't need to install Python yourself.", [('install.html#prepare', 'Step-by-step preparation')]),
 ('installed', 'How do I know the plugin is installed?', 'Start a new conversation and ask the AI to "check whether the Miliastra Wonderland plugin works". It runs the plugin\'s self-check and tells you what works and what is missing. In DSH you can also type /miliastra-check.', [('install.html#check', 'Check it works')]),
 ('dsh', 'How do I install the plugin in DSH?', 'In DeepSeek Harness, open "Plugins → Add plugin", enter dsh-miliastra-wonderland, and click "Enable now" when it is installed. DSH 0.3 needs plugin version 1.4.5 or later.', [('dsh.html', 'DSH install and use')]),
 ('node-graphs', 'Can AI write Miliastra Wonderland node graphs?', 'Yes. Describe the effect you want; the AI looks up the nodes, wires the graph, checks the connections and turns it into a GIA file the editor can import. When it goes into an existing level, it shows you an edit plan first.', [('tutorials/node-graph.html', 'Write node graphs with AI')]),
 ('lua', 'What do I do when a Lua script fails?', 'Give the script to the AI. It tells you which line and why, gives you the fixed code and checks it again.', [('tutorials/lua-errors.html', 'Fix Lua errors')]),
 ('safety', 'Will it break my level?', "It never edits your original file directly. The AI gives you an edit plan first; after you agree, it saves the edited version as a new file and checks automatically that the original wasn't touched and that the new file only changed what the plan said. Before importing it into the editor, it's still worth taking a look yourself.", [('tutorials/gil-review.html', 'Edit levels safely')]),
 ('mac', 'Does it support Mac? Does it need the internet?', "We test on Windows x64 and Linux x86_64 (glibc). macOS is untested. On first start uv downloads components, which needs the internet; after that, looking things up works offline. Whether your AI client needs the internet depends on that client.", [(BLOB + 'docs/installation.md#运行要求', 'Detailed requirements (in Chinese)')]),
 ('reference', 'Can I ask about nodes and Lua without a project?', "Yes. Node inputs and outputs, how to call Lua functions, platform limits: just ask. For a small part of the platform material the plugin only stores official links; the AI will give you the link, and the details are in the original.", []),
 ('mcp', "My client isn't listed. Can I use it?", 'If it supports the Agent Plugins standard, install it as described under "More clients" on the install page: enter the GitHub address or import the ZIP. Clients that only support local MCP, not plugins, can connect to the plugin\'s MCP server by hand, which needs some technical background.', [(BLOB + 'docs/mcp.md', 'Manual connection guide (in Chinese)')]),
 ('privacy', 'Are my level files uploaded?', "The plugin's tools run on your own computer, only read and write folders you allow, and never send files to the plugin's authors. However, what the AI reads in the conversation (such as parts of files it looks at) is sent to your AI client's provider and handled under that provider's privacy rules.", []),
 ('preview', 'What if the software preview looks different from the game?', 'The software preview is simulated by the plugin on your computer to give you a rough idea. Fonts, frame rate and real textures follow the game. Describe what you see in the game to the AI, or attach a screenshot, and let it adjust to the real result.', [('glossary.html#software-preview', 'What is the software preview')]),
 ('update', 'How do I update the plugin?', 'If you installed from a marketplace or GitHub, update it on the client\'s Plugins page; in DSH, check for a new version in the plugin details; if you used a ZIP, download the new one and import it again. Start a new conversation afterwards.', [('install.html#update', 'Update and uninstall')]),
 ('official', 'Is it official? Does it cost money?', "It isn't an official plugin. It's a community open-source project (GPL-3.0), and the plugin itself is free. Your AI client charges in its own way.", []),
]
body = '<p class="lead">The most common questions about the Miliastra Wonderland plugin. Didn\'t find your answer? <a href="' + GH + '/discussions">Ask</a> on GitHub.</p><dl class="faq">' + ''.join(
    f'<dt id="{i}">{html.escape(qq)}</dt><dd>{html.escape(a)}{links(l)}</dd>' for i, qq, a, l in faqs_en) + '</dl>'
ld_faq_en = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": qq, "acceptedAnswer": {"@type": "Answer", "text": a}} for _, qq, a, _ in faqs_en]}
urls.append(page('faq.html', 'FAQ: Miliastra Wonderland AI development plugin', "Common questions about the Miliastra Wonderland plugin: can you make levels with AI without coding, which AI clients are supported, what to prepare, how to check it's installed, whether it can break your level, and whether files are uploaded.", body, h1='FAQ', ld=[ld_faq_en], crumbs=[('', 'Home')], toc=[(i, qq) for i, qq, _, _ in faqs_en]))

# ---------- en: DSH ----------
body = f'''<p class="lead">If you use DeepSeek Harness (DSH), you can install the Miliastra Wonderland plugin by its package name. Once installed, you can look up nodes and Lua, write node graphs, and check and edit level files right in the conversation.</p>
<h2 id="install">Install</h2>
<ol class="steps"><li><b>Open the Plugins page</b>In DeepSeek Harness, open "Plugins → Add plugin".</li>
<li><b>Enter the package name</b>Paste <code>dsh-miliastra-wonderland</code> into the package name or URL field and click install.</li>
<li><b>Enable it</b>When it is installed, click "Enable now", then start a new conversation.</li></ol>
<p>DSH 0.3 needs plugin version 1.4.5 or later. If you installed it from the GitHub URL before, uninstall the old one first, then reinstall by package name. <a href="{NPM}">npm package page</a></p>
<h2 id="requirements">Computer requirements</h2>
<ul><li>Windows x64 or Linux x86_64 (glibc).</li><li>Node.js 24.9 or later (DSH needs it too). If you don't have it, download it from the Node.js website.</li><li>uv. The plugin uses it to prepare Python automatically, so you don't need to install Python yourself. The first setup needs the internet. <a href="install.html#prepare">How to install Node.js and uv</a></li></ul>
<p><a href="{BLOB}docs/installation.md#运行要求">Full requirements</a> (in Chinese)</p>
<h2 id="use">Start using it</h2>
<p>For questions (how a node works, how to write Lua), just ask. To have the AI create or edit files, first choose your project folder in the conversation and allow access.</p>
<ul><li><b>Edit a level</b>: tell the AI the level file and what to change. It shows you an edit plan first; after you agree, it saves a copy and leaves the original alone. <a href="tutorials/gil-review.html">Tutorial</a></li>
<li><b>Make a node graph</b>: describe the effect; the AI wires the graph, checks it and turns it into a GIA file you can import. <a href="tutorials/node-graph.html">Tutorial</a></li>
<li><b>Fix scripts, make UI</b>: give the AI a failing Lua script to fix, or turn an image into UI icons and small animations. <a href="tutorials/lua-errors.html">Lua tutorial</a> · <a href="tutorials/png-assets.html">Asset tutorial</a></li></ul>
<h2 id="not-working">Installed but not working</h2>
<p>Type <code>/miliastra-check</code> in the DSH input box to see the plugin's self-check and spot the problem. If it says the plugin is incompatible with the current version, check which version is installed in the plugin details: 1.4.4 and earlier can't run on DSH 0.3; update to the latest version. <a href="{BLOB}docs/troubleshooting.md">Common errors</a> (in Chinese)</p>
'''
dsh_faqs_en = [
 ('dsh-versions', 'Which DSH versions does the plugin support?', 'You can install the plugin on DSH 0.2.2-rc.5 through 0.3.x. DSH 0.3 requires plugin version 1.4.5 or later. Before each release, we install and test the plugin only on the DSH version tagged latest on npm. Older DSH versions may still work, but we no longer test them individually. If you run into compatibility issues, update DSH first.'),
 ('dsh-package', "What is the plugin's DSH package name?", "dsh-miliastra-wonderland. Install it by this name in DeepSeek Harness; there's no need to enter the GitHub URL."),
 ('dsh-update', 'How do I update the plugin in DSH?', 'Open the plugin details and check for and install the new version. If you installed from the GitHub URL before, uninstall the old one first, then reinstall by package name and enable it.'),
 ('dsh-difference', 'Is using it in DSH different from ChatGPT/Codex or Claude?', 'It can do exactly the same things. Only installation differs: DSH installs by package name, the others from a plugin marketplace. DSH also lets you type /miliastra-check to see the self-check directly.'),
]
body += '<h2 id="dsh-faq">DSH FAQ</h2><dl class="faq">' + ''.join(
    f'<dt id="{i}">{html.escape(qq)}</dt><dd>{html.escape(a)}</dd>' for i, qq, a in dsh_faqs_en) + '</dl>'
body += '<p>To see how far the AI can take you first, read the <a href="tutorials/">tutorials</a>.</p>'
ld_dsh_en = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": qq, "acceptedAnswer": {"@type": "Answer", "text": a}} for _, qq, a in dsh_faqs_en]}
urls.append(page('dsh.html', 'Miliastra Wonderland plugin for DSH: install in DeepSeek Harness', 'Install and use the Miliastra Wonderland plugin in DeepSeek Harness: enter the package name dsh-miliastra-wonderland and enable it, then look up nodes, write node graphs, fix Lua and edit levels. Includes supported DSH versions and how to update.', body, h1='Use the Miliastra Wonderland plugin in DeepSeek Harness (DSH)', ld=[ld_dsh_en], crumbs=[('', 'Home'), ('install.html', 'Install')]))

# ---------- en: tutorials ----------
TUT_EN = [
 ('moon-chess.html', 'Make Moon Chess from one sentence', 'Make a full-screen Moon Chess game against the computer opponent from one sentence, then change a rule and put it in another level.', ['An empty folder', 'To add it to a lobby: the lobby\'s GIL']),
 ('node-graph.html', 'Write node graphs with AI', 'Describe the effect; the AI looks up nodes, wires the graph and turns it into a file the editor can import.', ['The effect you want', 'To put it in a level: your GIL']),
 ('lua-errors.html', 'Fix Lua errors', 'Find the failing line and the reason, fix it and check it again.', ['The failing Lua file, or two lines of sample code']),
 ('gil-review.html', 'Edit a level safely', 'Review the edit plan first; after you agree, a new file is saved and the original is never touched.', ['The sample level entrance.gil (downloadable)']),
 ('png-assets.html', 'Turn images into UI assets', 'Turn an image into a UI icon or small animation, and preview it before deciding.', ['A PNG image', 'How many more controls the UI can hold']),
 ('whitebox-model.html', 'Build 3D models from whitebox shapes', "Describe the shape you want; the AI builds it from the editor's own whitebox shapes, and you can turn it around on your phone.", ['The shape, pose and colors you want']),
]
body = '''<p class="lead">With the plugin installed, the AI in ChatGPT/Codex, Claude or DeepSeek Harness (DSH) can use tools on your computer: look up Miliastra Wonderland material, write node graphs and scripts, and check and edit level files. You say what you want and it does the work. Each tutorial below tells you two things: what to send to the AI, and what you should see.</p>
<h2 id="tutorials">Follow along</h2>
<div class="rows">''' + ''.join(
    f'<a class="row" href="{f}"><b>{t}</b><span>{d}</span><span class="prep">' + ''.join(f'<i>{x}</i>' for x in prep) + '</span></a>' for f, t, d, prep in TUT_EN) + f'''</div>
<p>Haven't installed it yet? <a href="../install.html">Install the plugin</a> first. For unfamiliar words, see the <a href="../glossary.html">glossary</a>.</p>
<h2 id="workflow">From one sentence to an importable level</h2>
<p>Whatever you make, it's roughly these five steps.</p>
<ol class="steps">
<li><b>Install the plugin</b>Set up Node.js and uv on Windows x64 or Linux x86_64 (glibc), then install the plugin in your AI client. ChatGPT/Codex and Claude install from the plugin marketplace, DSH by package name, and other clients by GitHub address or ZIP. <a href="../install.html">Installation steps</a></li>
<li><b>Open a folder</b>To start from scratch, create an empty folder; to edit an existing level, open the folder that holds the level file (GIL). When your AI client asks whether to allow access, allow it.</li>
<li><b>Describe the gameplay in one sentence</b>Say who plays, how they control it, when someone wins and what happens at the end. The more specific you are, the closer the first version gets.
{q("Make me Moon Chess. A 3×3 night-sky board where the computer opponent, the Damselette, and I take turns placing moons, and the first to line up three of their own moons wins. Each side keeps at most three moons; placing a fourth makes that side's oldest moon set first. No line within 30 moves is a draw. Fill the whole screen, and give me a score and a play-again button; I want to keep changing the rules.")}</li>
<li><b>Let the AI build and check it</b>Node graphs are checked for wiring before conversion, and scripts are checked for syntax and then for API usage. When editing an existing level, it shows you an edit plan first and only saves a new file after you agree; the original is never touched.</li>
<li><b>Import into the editor and play</b>Import the GIL or GIA file into the Miliastra Wonderland editor and play it through in the game. How it looks and how smoothly it runs only counts once you've seen it yourself.</li>
</ol>
<figure class="shot"><img src="../../img/moon-chess.png" width="1600" height="900" alt="Moon Chess made with the plugin: a full-screen night-sky board where the dimmed gold moon in the centre is marked as about to set." loading="lazy"><figcaption>Moon Chess made from the sentence above, captured from the plugin's software replay. <a href="moon-chess.html">Full tutorial</a></figcaption></figure>
<h2 id="roles">What the AI does, what you do</h2>
<div class="grid">
<div class="card"><b>The AI</b><span>Looks up how nodes and Lua actually work, writes node graphs and scripts, and fixes them from errors; lists an edit plan before changing a level, then saves a new file after you agree and checks it automatically; turns images into UI assets; shows you a preview without opening the editor.</span></div>
<div class="card"><b>You</b><span>Say what you want to make or change; look over the edit plan and only then let it go ahead; import the files into the editor, play them in the game, and decide what to keep and what to change.</span></div>
</div>
<h2 id="limits">Before you start</h2>
<ul>
<li>On headless Linux, use previews and replays. The interactive play window requires a graphical desktop and Tcl/Tk.</li>
<li>This is a community open-source plugin, not an official one, and the plugin itself is free; your AI client charges in its own way.</li>
<li>The plugin never edits your original level file directly, but it's still worth taking a look yourself before importing into the editor.</li>
</ul>
<h2 id="share">Made something? Share it</h2>
<p>To help improve the plugin and help other creators build, you are welcome to share your levels, assets and node graphs (GIL and GIA files) on the <a href="{HUB}en/">Asset Hub</a>. <a href="{HUB}en/share.html">Share your work</a></p>
<div class="more">Other questions? See the <a href="../faq.html">FAQ</a>. For the technical version (tool arguments, command-line reproduction), see the <a href="{BLOB}samples/creator-demos/README.md">creator tutorials</a> on GitHub (in Chinese).</div>'''
urls.append(page('tutorials/index.html', 'Miliastra Wonderland tutorials: make levels, write node graphs and fix Lua with AI', 'Have AI build Genshin Impact Miliastra Wonderland levels with the plugin: the whole workflow, who does what, and six tutorials: Moon Chess from one sentence, node graphs, Lua errors, safe level edits, UI assets from images and 3D models from whitebox shapes.', body, h1='Build Miliastra Wonderland levels with AI', crumbs=[('', 'Home')]))

(OUT / 'en' / 'tutorials').mkdir(parents=True, exist_ok=True)
(OUT / 'en' / 'tutorials' / 'tic-tac-toe.html').write_text(f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>The tic-tac-toe tutorial is now Moon Chess</title>
<meta name="robots" content="noindex"><link rel="canonical" href="{BASE}en/tutorials/moon-chess.html"><meta http-equiv="refresh" content="0; url=moon-chess.html">
</head><body><p><a href="moon-chess.html">The tic-tac-toe tutorial is now Moon Chess</a></p></body></html>
''', encoding='utf-8')
tut('moon-chess.html', 'Make Moon Chess from one sentence', 'Use the Miliastra Wonderland plugin to make a full-screen Moon Chess level against the computer opponent from one sentence, then change a rule and add it to an existing lobby.', f'''
<p class="lead">Moon Chess comes from the Genshin Impact quest "The Moon Adorning the Night". It is tic-tac-toe with one extra rule: each side keeps at most three moons, and placing a fourth makes that side's oldest moon set. With the plugin installed, create an empty folder, open it in your AI client, and describe the gameplay in one sentence.</p>
<h2>Make it and let me play</h2>
{q("Make me Moon Chess. A 3×3 night-sky board where the computer opponent, the Damselette, and I take turns placing moons, and the first to line up three of their own moons wins. Each side keeps at most three moons; placing a fourth makes that side's oldest moon set first. No line within 30 moves is a draw. Fill the whole screen, and give me a score and a play-again button; I want to keep changing the rules.")}
<p>The AI first sets up the board's project, then generates the level file <code>level.gil</code>. If your AI client can run commands, you can also have it open a play window: click an empty square to place a moon; the moon that sets next turns dim and is marked; the three squares of a winning line light up, then a result card shows who won, and the score is kept on the right. "Play again" lets the other side move first. The board and night sky fill the whole screen, and system HUD such as the minimap and joystick is hidden.</p>
<figure class="shot"><img src="../../img/moon-chess.png" width="1600" height="900" alt="Round 3, your turn: the dimmed gold moon in the centre is marked as about to set, and the score is 1 : 1." loading="lazy"><figcaption>The first version, captured from the software replay. The play window needs a graphical desktop and Tcl/Tk.</figcaption></figure>
<h2>Change one thing, keep the rest</h2>
{q('Make it a draw after 20 moves instead. Keep the board look, colors, win rules, the Damselette and the buttons. Keep the first version too; I want to compare them with the same moves.')}
<p>The AI changes only the move limit and saves it as a second version. Played with the same moves, the first version calls a draw at move 30 and the second at move 20. Apart from the move count in the rules text, the boards look identical.</p>
<h2>Put it in another level</h2>
{q("Connect the 20-move board to this lobby, keeping the lobby's title and scripts. Tell me where you plan to mount it first, and wait for my confirmation before saving a copy.")}
<p>Give the AI the lobby's level file. It finds a suitable place in the UI for the board and writes it into an edit plan for you. After you agree, you get a new level file with everything from the lobby still there; the board leaves the screen edges free, so the lobby's title at the top stays visible. Finally, import it into the editor and play a round in the game to confirm.</p>
''', 'samples/creator-demos/moon/README.md')

tut('node-graph.html', 'Write node graphs with AI', 'Use the Miliastra Wonderland plugin to have AI look up nodes, write a node graph, check the wiring and turn it into a GIA file the editor can import.', f'''
<p class="lead">Node graphs are how you write game logic in the editor by connecting nodes. Just say what effect you want: the AI looks up the nodes, wires the graph, and once it checks out, turns it into a GIA file the editor can import.</p>
<h2>1. Say what you want</h2>
<p>Be clear about when it starts (for example "when the player destroys an object"), what to check, what data to change and what happens at the end. Also say what should happen on errors or restarts.</p>
{q('I want this: the player scores 1 point when they destroy an object in the scene. Look up which nodes and events I need, write the node graph, check the wiring and convert it to a GIA file.')}
<h2>2. The AI looks up real nodes</h2>
<p>The AI doesn't write from memory. It looks up each node's real inputs, outputs and types and checks them against the official documentation. For "score on destroying an object" it uses the "When entity is destroyed" event, places it on the level as the official docs describe, and checks that the destroyed entity is that object. The result notes which section of the official documentation each node comes from.</p>
<h2>3. Check the wiring</h2>
<p>Once written, the AI checks it first: whether any wire goes to the wrong port and whether values have the right types. If something is wrong, it tells you the line and port and fixes it.</p>
<h2>4. Convert to a GIA file</h2>
<p>When the check passes, the AI converts the node graph into a GIA file and tells you where it is saved and how many nodes it has. Import the file into the editor and attach it to the right object.</p>
<h2>5. Put it in an existing level</h2>
<p>To put it straight into an existing level file (GIL), the AI shows you an edit plan first; after you agree, it saves a new file and leaves the original level alone. <a href="gil-review.html">Edit a level safely</a></p>
''', 'references/graph-code/node-graph-workflow.md')

tut('lua-errors.html', 'Fix Lua errors', 'Use the Miliastra Wonderland plugin to fix Lua errors: find the failing line and the reason, check argument types, then fix and check again.', f'''
<p class="lead">Give the failing script to the AI. It tells you which line and why, gives you the fixed code and checks it again. If you only let the AI read files, not write them, it sends you the fixed code and leaves your files alone.</p>
<h2>Example 1: a missing end</h2>
<p>Create <code>button.lua</code> in your project folder with these two lines:</p>
<pre><code class="language-lua">local function on_click()
    print("clicked")</code></pre>
{q('Find out why button.lua fails. Give me the original line number and the fix, then save it and check again. Keep my source file.')}
<p>The AI tells you: the file ends at line 3, and the function that starts on line 1 is missing the <code>end</code> that closes it. It saves the fixed version as <code>button-fixed.lua</code> and checks it again to confirm.</p>
<pre><code class="language-lua">local function on_click()
    print("clicked")
end</code></pre>
<h2>Example 2: no error, but a wrong argument</h2>
<p>Some mistakes don't show up right away. Say the script has <code>script:EnableUpdate("false")</code>: this needs <code>false</code> (a yes/no value), but it was given the quoted text <code>"false"</code>. Ask the AI to check this line; it finds the problem against the plugin's Lua API reference, changes it to <code>script:EnableUpdate(false)</code> and checks again, and both checks pass.</p>
<p>To check that the button responds when clicked, continue with the <a href="{BLOB}samples/beyond-button/README.md">button click preview</a> (in Chinese) to see the UI and logs without opening the editor.</p>
''', 'samples/creator-demos/lua/README.md')

tut('gil-review.html', 'Edit a level safely', 'Use the Miliastra Wonderland plugin to edit a GIL level: the AI reads it first, gives an edit plan, saves a new file after you agree, and checks automatically that the original was not changed.', f'''
<p class="lead">The AI never edits your original file directly when changing a level. It works in three steps: look without changing, show you an edit plan, and after you agree, save a new file and check automatically that the edit is right. This walkthrough uses a sample level, <a href="{DL}samples/creator-demos/gil/entrance.gil">entrance.gil</a> (click to download); put it in your project folder to follow along.</p>
<h2>1. Look first, don't change</h2>
{q('Using the Miliastra Wonderland plugin, inspect entrance.gil in the current project read-only. Find ActivationDelay and tell me which template the variable is defined in, which instance in the scene inherits it, and the references found.')}
<p>ActivationDelay is the wait time of the entrance mechanism in this level. The AI tells you: it is currently 7, defined in an entrance mechanism template, and one mechanism in the scene uses that template. If you only want to understand the level, you can stop here.</p>
<h2>2. Get an edit plan</h2>
{q('Change the default value of ActivationDelay in the entrance mechanism template of entrance.gil to 12. First locate the variable, its template and the instances that inherit it, and give me a plan to review and the scope it may change. Wait for my confirmation before saving a copy.')}
<p>The AI lists the edit plan: what to change, and from what to what. Look it over and confirm it contains only this one change.</p>
<h2>3. Save a copy after you agree</h2>
{q("I confirm the plan. Save entrance.gil as edited/level.gil according to this plan. Verify the original file's SHA-256, the before-and-after difference and the written value, and tell me how to use the saved file.")}
<p>The AI saves the edited level as <code>edited/level.gil</code> and then checks automatically:</p>
<div class="scroll"><table><thead><tr><th>What is checked</th><th>Result</th></tr></thead><tbody>
<tr><td>Original file</td><td>Exactly the same as before, untouched</td></tr>
<tr><td>New file</td><td>Matches the result the edit plan predicted</td></tr>
<tr><td>What changed</td><td>Only ActivationDelay, from 7 to 12</td></tr>
<tr><td>Read back again</td><td>The value read from the new file matches the plan, and other references are intact</td></tr>
</tbody></table></div>
<p>Finally, import the new GIL into the editor and check the value and the mechanism.</p>
''', 'samples/creator-demos/gil/README.md')

tut('png-assets.html', 'Turn images into UI assets', 'Use the Miliastra Wonderland plugin to turn a PNG into a UI icon or small animation: compare approaches, preview first, then generate a Lua script ready to use.', f'''
<p class="lead">Miliastra Wonderland's UI can't show arbitrary images directly, but many small controls (images, text boxes) can build an image. The plugin compares several approaches, shows you a preview, and generates a Lua script that displays it once mounted in the UI.</p>
<h2 id="kingfisher">Kingfisher brooch</h2>
<p>Goal: shrink a 192 × 192 kingfisher brooch (<a href="{DL}samples/creator-demos/png/kingfisher.png">download the original</a>) into a 96 × 96 icon slot. The UI has a limit on controls; assume at most 240 more can be used.</p>
<figure><img src="../../img/kingfisher-comparison.png" width="668" height="309" alt="The same 96 × 96 kingfisher made three ways: left, 3350 rectangles redrawn pixel by pixel; middle, 240 fitted shapes; right, an asset preview of 115 text boxes after running the mount Lua. The bottom row enlarges the same part of the wing three times." loading="lazy"><figcaption>Left: 3350 rectangles, one per pixel, for comparison only. Middle: 240 turned rectangles, ellipses and triangles. Right: 115 text boxes.</figcaption></figure>
{q('Make kingfisher.png into a 96 × 96 UI brooch. After existing controls and reserves, I can add at most 240. Compare image and text box controls, show me the wing-edge detail, then generate the mount script with the text box template index I provide and run the software preview.')}
<p>Result: 240 turned shapes already keep the gold lines on the wing and the beak; 115 text boxes can color each row in segments and come very close to the pixel-by-pixel version with fewer controls.</p>
<h2>Put it in your own level</h2>
<ol><li>In the editor's UI control group library, under client control templates, create a template with a text box as its root and note its number (the template index).</li>
<li>Open the Lua script the AI generated and replace the template number in the first line with yours.</li>
<li>Mount the script where the brooch goes in the middle of the UI, and check the wing edges, the beak and the seams between rows in the game.</li></ol>
<h2 id="animation">Make the gold edge move</h2>
<p>The same kingfisher can also get a highlight that slides along the gold edge. Playback only moves one outer container; the whole bird is not redrawn.</p>
<figure><img src="../../img/kingfisher-motion.webp" width="492" height="221" alt="A 96 × 96 kingfisher on the left and its main wing enlarged four times on the right. A warm white highlight slides along the gold edge toward the wing root, pauses, then returns to the tip." loading="lazy"><figcaption>A looping animation in the software preview. How it looks and how smoothly it runs in the game is still for you to confirm.</figcaption></figure>
{q("Keep the kingfisher's beak tip, eye and fine wing lines, and make a pearly highlight slide along the gold edge. At most 240 controls on the screen, including the brooch's mount root. Give me the mount Lua and a looping preview, and tell me exactly what is updated during playback.")}
''', 'samples/creator-demos/png/README.md')

tut('whitebox-model.html', 'Build 3D models from whitebox shapes', 'Use the Miliastra Wonderland plugin to turn a sentence into a 3D model made of whitebox shapes: turn it around on your phone or computer first, then import it as an element or put it straight into a level.', f'''
<p class="lead">The Miliastra Wonderland editor can't import 3D models made elsewhere, but it comes with whitebox shapes you can resize and recolor: cuboids, spheres, cylinders, cones, prisms and pyramids. You describe what you want, and the AI builds it from these shapes.</p>
<h2>The Watcher mech</h2>
<p>Goal: an original guard mech that stands at the level entrance as a landmark, leaning on a halberd and holding a shield.</p>
<figure><img src="../../img/mech.png" width="1336" height="618" alt="Three 3D previews of the same original mech: left, its 994 whitebox parts pulled apart by component; middle, the whole mech as one element; right, a close-up of the head and chest." loading="lazy"><figcaption>Left: pulled apart by component, 994 whitebox shapes in all. Middle: the finished mech, a single element. Right: the head and chest up close; the slopes are made of triangular prisms and cuboids.</figcaption></figure>
{q("Build a guard mech from whitebox shapes as a landmark at the level entrance, about 10 meters tall. Make it original; don't copy a mech from an existing show. The head should look like a lighthouse, with a halberd in the right hand and a shield in the left, standing firmly with one foot ahead of the other. Mostly ivory, with dark teal and brass accents. Fit it in one element, and show me a preview I can turn around first.")}
<p>The AI gives you a preview page that opens on phones and computers. Drag to turn the model around.</p>
<figure><img src="../../img/mech-turntable.webp" width="480" height="460" alt="The Watcher mech turning once, showing the lantern visor at the front, the skirt armor at the side and the thrusters at the back." loading="lazy"><figcaption>One turn in the plugin's 3D preview. The shape and colors stay the same after importing; the lighting differs.</figcaption></figure>
<h2>Asking for a better-looking model</h2>
<ul><li><b>Purpose and outline first</b>: where it stands, how tall it is, and what should stand out from far away.</li>
<li><b>Then pose and colors</b>: standing or walking, what it holds, the main color and the accents.</li>
<li><b>Then change it part by part</b>: after the preview, say what should move and what should stay.</li></ul>
{q('Turn the shield a little more to the front so it does not hide the left leg. Add one more layer under the shoulder armor, in the same color as the skirt armor. Leave everything else as it is.')}
<h2>Put it in your own level</h2>
<ol><li>Just the model: import the GIA file the AI gives you. The model appears in the element library, and you can place it as often as you like.</li>
<li>A complete level: tell the AI where it goes and which way it faces, and it writes the model and the scene into one GIL.</li></ol>
{q('Put this mech at the level entrance, facing the spawn point, with a round display base under its feet. Give me a complete level I can import.')}
<p>One element holds at most 999 parts, and larger models are split into several elements automatically. More parts use more of the level's budget, so ask for a simpler build when a model is only seen from far away.</p>
''', 'samples/creator-demos/mech/README.md')
LANG = 'zh'

# ---------- 404 ----------
page('404.html', '找不到这个页面 · 千星奇域开发插件', '页面不存在。', f'''<p class="lead">这个地址没有页面，可能是链接写错了，或者页面换了位置。</p>
<div class="grid"><a class="card" href="{BASE}install.html"><b>安装插件</b><span>各客户端的安装步骤。</span></a><a class="card" href="{BASE}tutorials/"><b>看教程</b><span>做小游戏、写节点图、修 Lua、改关卡、做素材。</span></a><a class="card" href="{BASE}faq.html"><b>常见问题</b><span>安装、隐私、收费等问题。</span></a></div>
<p lang="en">This page doesn't exist. <a href="{BASE}en/">Go to the English site</a>.</p>''', h1='找不到这个页面')

# ---------- robots, sitemap, llms ----------
(OUT / 'robots.txt').write_text(f'User-agent: *\nAllow: /\n\nSitemap: {BASE}sitemap.xml\n', encoding='utf-8')
(OUT / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
    ''.join(f'  <url><loc>{u}</loc></url>\n' for u in urls) + '</urlset>\n', encoding='utf-8')
RAW = 'https://raw.githubusercontent.com/savormundane/miliastra-wonderland-plugin/main/'
(OUT / 'llms.txt').write_text(f'''# 千星奇域开发插件（Miliastra Wonderland）

> 也叫千星奇域插件。面向原神「千星奇域」（Miliastra Wonderland）创作者的开源、非官方 AI 开发插件，可在 ChatGPT/Codex、Claude、DeepSeek Harness（DSH）以及其他兼容 Agent Plugins 的客户端中使用。用中文和 AI 对话，就能查节点和 Lua API、写节点图（Graph Code 编译为 GIA）、排查 Lua 报错、审阅并另存关卡 GIL、按控件预算制作界面素材。支持 Windows x64 和 Linux x86_64（glibc）。许可证 GPL-3.0-only，插件本身不收费。

- 仓库：{GH}
- 每个页面都有 Markdown 版：把网址末尾的 .html 换成 .md，目录页用 index.md（例如 {BASE}index.md、{BASE}tutorials/index.md）。英文页在 en/ 下。
- 支持的客户端：主要支持 ChatGPT/Codex、Claude/Claude Code、DeepSeek Harness（DSH），每次发版实测；更多客户端（VS Code/GitHub Copilot、Cursor、Kiro、Google Antigravity、智谱 ZCode 等兼容 Agent Plugins 标准的）也能安装。
- 运行环境为 Windows x64 或 Linux x86_64（glibc），Node.js 22+（DSH 需 24.9+），uv（自动准备 Python）。
- DSH 安装：在 DeepSeek Harness「插件 → 添加插件」输入 npm 包名 dsh-miliastra-wonderland 并启用；DSH 0.3 需要插件 1.4.5 或更新版本。
- ChatGPT/Codex、Claude：在「插件 → 添加市场」输入 savormundane/miliastra-wonderland-plugin。其他客户端填 GitHub 地址或导入发行页的 ZIP。

## 网站

- [首页]({BASE})：插件简介和安装
- [English site]({BASE}en/)：英文版网站，页面和中文版一一对应
- [安装]({BASE}install.html)：支持的客户端、准备 Node.js 和 uv、各客户端安装步骤、ZIP 安装、自检和排障
- [千星奇域开发教程]({BASE}tutorials/)：用 AI 做关卡的完整流程、AI 和你各自负责什么，以及六篇跟做教程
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
- [从一句话做月亮棋]({RAW}samples/creator-demos/moon/README.md)
- [用白盒拼一台机甲]({RAW}samples/creator-demos/mech/README.md)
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
(OUT / f'{INDEXNOW_KEY}.txt').write_text(INDEXNOW_KEY, encoding='utf-8')
# 网站图标换了文件名（favicon.svg），浏览器的图标缓存按地址记，沿用 icon.svg 会长期显示旧图标。
# 以后再换图标，也要换一个新文件名。PNG 版本由 site/icons/render.html 生成。
# 网站图标用 favicon.svg 这个新文件名：浏览器的图标缓存按地址记，沿用 icon.svg 会长期显示旧图标。
# 以后再换图标，也要换一个新文件名。PNG 版本由 site/icons/render.html 生成。
IMAGES = [('assets/icon.svg', 'icon.svg'), ('assets/icon.svg', 'favicon.svg'),
          ('site/icons/favicon-48.png', 'favicon-48.png'), ('site/icons/apple-touch-icon.png', 'apple-touch-icon.png'),
          ('site/icons/icon-192.png', 'icon-192.png'), ('site/icons/icon-512.png', 'icon-512.png'),
          ('assets/logo.png', 'logo.png'), ('site/social.png', 'social.png'), ('site/social-card.jpg', 'social-card.jpg'),
          ('samples/creator-demos/moon/preview.png', 'moon-chess.png'),
          ('samples/creator-demos/mech/preview.png', 'mech.png'),
          ('samples/creator-demos/mech/turntable.webp', 'mech-turntable.webp'),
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
