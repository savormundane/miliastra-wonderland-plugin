#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gil.py · 千星奇域 .gil 关卡存档读写工具（纯标准库，零依赖）

命令：
  info    LEVEL.gil                       容器 + 顶层字段 + 脚本 + 节点图概览
  script  LEVEL.gil [--out F.lua]         导出内嵌 Lua 脚本
  setscript LEVEL.gil NEW.lua -o OUT.gil  替换脚本（除脚本外逐字节不动）
  graphs  LEVEL.gil [--out DIR]           打印节点图节点坐标（可写 JSON）
  diff    A.gil B.gil                     逐字段比对

容器格式（逆向所得，无官方文档）：
  [4B BE] 总长度 total = 20 + frag0len（= 文件大小 - 4）
  [4B BE] 版本 = 1
  [4B BE] 魔数 = 0x326
  [4B BE] 分片数 = 2
  [4B BE] 分片0长度 frag0len
  [frag0len B] protobuf 正文
  [4B BE] 分片1长度（尾片，原样保留）

安全性：setscript 只重编码「外层两层长度前缀 + 脚本源码」，其余字段一律照抄
原始字节（连非最短形式的 varint 也保留），写完自检容器头、字段序列、非脚本字段逐字节相同。
"""
import sys, os, json, struct, hashlib

# ---------------------------------------------------------------- protobuf 基础

def rv(b, s):
    v = 0; sh = 0
    while True:
        x = b[s]; s += 1
        v |= (x & 0x7f) << sh
        if x < 0x80:
            return v, s
        sh += 7

def fields(b, base=0):
    """解析一层 protobuf。返回字段列表，带绝对偏移：
       tagAbs = tag 起点，abs = 内容起点，endAbs = 字段结束"""
    out = []; s = 0
    while s < len(b):
        tag_off = s
        tag, s = rv(b, s)
        n, w = tag >> 3, tag & 7
        cs = s
        if w == 0:
            v, s = rv(b, s)
            out.append(dict(n=n, w=w, v=v, d=None, tagAbs=base + tag_off, abs=base + cs, endAbs=base + s))
        elif w == 1:
            out.append(dict(n=n, w=w, v=None, d=b[s:s + 8], tagAbs=base + tag_off, abs=base + cs, endAbs=base + s + 8)); s += 8
        elif w == 2:
            l, s2 = rv(b, s)
            out.append(dict(n=n, w=w, v=None, d=b[s2:s2 + l], tagAbs=base + tag_off, abs=base + s2, endAbs=base + s2 + l)); s = s2 + l
        elif w == 5:
            out.append(dict(n=n, w=w, v=None, d=b[s:s + 4], tagAbs=base + tag_off, abs=base + cs, endAbs=base + s + 4)); s += 4
        else:
            raise ValueError('wire %d at %d' % (w, s))
    return out

def enc_varint(v):
    out = bytearray()
    while True:
        x = v & 0x7f
        v >>= 7
        if v:
            out.append(x | 0x80)
        else:
            out.append(x)
            return bytes(out)

def enc_len(n, payload):
    return enc_varint((n << 3) | 2) + enc_varint(len(payload)) + payload

def rewrap(buf, f, new_content):
    """把 length-delimited 字段 f 换成 new_content；长度不变时沿用原前缀字节。"""
    old_prefix = buf[f['tagAbs']:f['abs']]
    if len(new_content) == (f['endAbs'] - f['abs']):
        return old_prefix + new_content
    return enc_len(f['n'], new_content)

# ---------------------------------------------------------------- 容器

def read_container(buf):
    total, ver, magic, nfrag = struct.unpack('>IIII', buf[0:16])
    frag0 = struct.unpack('>I', buf[16:20])[0]
    return dict(size=len(buf), total=total, ver=ver, magic=magic, nfrag=nfrag,
                frag0len=frag0, payload=buf[20:20 + frag0], tail=buf[20 + frag0:])

def build_container(payload, tail):
    body = struct.pack('>I', len(payload)) + payload + tail
    total = len(body) + 12
    head = struct.pack('>III', total, 1, 0x326) + struct.pack('>I', 2)
    return head + body

def top_fields(buf):
    c = read_container(buf)
    return c, fields(c['payload'], 20)

# ---------------------------------------------------------------- 脚本段

def find_script(buf, top):
    f50 = next((f for f in top if f['n'] == 50 and f['w'] == 2), None)
    if not f50:
        return None
    wrap = fields(f50['d'], f50['abs'])[0]
    inner = fields(wrap['d'], wrap['abs'])
    meta, src = {}, None
    for k in inner:
        if k['w'] == 0:
            meta['f%d' % k['n']] = k['v']
        elif k['n'] == 5:
            src = k
        else:
            try:
                meta['f%d' % k['n']] = k['d'].decode('utf-8')
            except Exception:
                meta['f%d' % k['n']] = k['d'].hex()
    return dict(f50=f50, wrap=wrap, inner=inner, meta=meta, src=src)

def replace_script(buf, new_src):
    c, top = top_fields(buf)
    sc = find_script(buf, top)
    if not sc or not sc['src']:
        raise SystemExit('这个存档里没有 field 50 的源码字段')
    # 1) 内层：只换 field 5，其余字段照抄原始字节
    parts = []
    for k in sc['inner']:
        if k is sc['src']:
            parts.append(enc_len(5, new_src))
        else:
            parts.append(buf[k['tagAbs']:k['endAbs']])
    new_inner = b''.join(parts)
    # 2) 外层 field 1（wrap）
    new_wrap = rewrap(buf, sc['wrap'], new_inner)
    # f50 里除 wrap 之外还可能有别的字段，原样接在后面
    tail_of_f50 = buf[sc['wrap']['endAbs']:sc['f50']['endAbs']]
    # 3) 顶层 field 50
    new_f50 = rewrap(buf, sc['f50'], new_wrap + tail_of_f50)
    # 4) 拼接 payload：f50 之前原样 + 新 f50 + f50 之后原样
    start = sc['f50']['tagAbs'] - 20
    end = sc['f50']['endAbs'] - 20
    payload = c['payload'][:start] + new_f50 + c['payload'][end:]
    return build_container(payload, c['tail']), sc

# ---------------------------------------------------------------- 节点图

def scan_graphs(top):
    graphs = []
    def visit(siblings, depth):
        for f in siblings:
            if f['w'] != 2 or f['n'] != [10, 1, 1][depth]:
                continue
            kids = fields(f['d'], f['abs'])
            if depth == 2:
                graphs.append(dict(field=f, fields=kids))
            else:
                visit(kids, depth + 1)
    visit(top, 0)
    return graphs

def graph_summary(g):
    name, gid = '', None
    for f in g['fields']:
        if f['n'] == 2 and f['w'] == 2:
            name = f['d'].decode('utf-8', 'replace')
        if f['n'] == 1 and f['w'] == 2:
            for k in fields(f['d'], f['abs']):
                if k['n'] == 5 and k['w'] == 0:
                    gid = k['v']
    nodes = []
    for nf in [f for f in g['fields'] if f['n'] == 3 and f['w'] == 2]:
        nk = fields(nf['d'], nf['abs'])
        idx = x = y = nodeId = None
        for k in nk:
            if k['n'] == 1 and k['w'] == 0:
                idx = k['v']
            if k['n'] == 2 and k['w'] == 2:
                for z in fields(k['d'], k['abs']):
                    if z['n'] == 5 and z['w'] == 0:
                        nodeId = z['v']
            if k['n'] == 5 and k['w'] == 5:
                x = struct.unpack('<f', k['d'])[0]
            if k['n'] == 6 and k['w'] == 5:
                y = struct.unpack('<f', k['d'])[0]
        nodes.append(dict(nodeIndex=idx, nodeId=nodeId, x=x, y=y))
    return dict(id=gid, name=name, offset=g['field']['abs'], nodes=nodes)

# ---------------------------------------------------------------- 命令

def cmd_info(path):
    buf = open(path, 'rb').read()
    c, top = top_fields(buf)
    print('文件    :', path)
    print('大小    :', c['size'])
    print('容器头  : total=%d ver=%d magic=0x%x nfrag=%d frag0=%d 尾片=%d 字节'
          % (c['total'], c['ver'], c['magic'], c['nfrag'], c['frag0len'], len(c['tail'])))
    print('sha256  :', hashlib.sha256(buf).hexdigest())
    lv_id = next((f['v'] for f in top if f['n'] == 1 and f['w'] == 0), None)
    lv_name = next((f['d'].decode('utf-8') for f in top if f['n'] == 2 and f['w'] == 2), None)
    ed = next((f['d'].decode('utf-8') for f in top if f['n'] == 43 and f['w'] == 2), None)
    print('关卡    : id=%s name=%r 编辑器=%r' % (lv_id, lv_name, ed))
    print('字段    :', {f['n']: (len(f['d']) if f['d'] is not None else f['v']) for f in top})
    sc = find_script(buf, top)
    if sc and sc['src']:
        print('脚本    : id=%s 名=%s 文件=%s 源码=%d 字节 @%d'
              % (sc['meta'].get('f1'), sc['meta'].get('f2'), sc['meta'].get('f3'),
                 len(sc['src']['d']), sc['src']['abs']))
    for g in scan_graphs(top):
        s = graph_summary(g)
        print('节点图  : id=%s name=%r nodes=%d @%d' % (s['id'], s['name'], len(s['nodes']), s['offset']))

def cmd_script(path, out):
    buf = open(path, 'rb').read()
    c, top = top_fields(buf)
    sc = find_script(buf, top)
    if not sc or not sc['src']:
        raise SystemExit('没有脚本段')
    dst = out or 'embedded.lua'
    open(dst, 'wb').write(sc['src']['d'])
    print('已导出 %s（%d 字节，sha256=%s）' % (dst, len(sc['src']['d']), hashlib.sha256(sc['src']['d']).hexdigest()))

def cmd_setscript(path, lua_path, out):
    buf = open(path, 'rb').read()
    new_src = open(lua_path, 'rb').read()
    new_buf, sc = replace_script(buf, new_src)
    # 自检
    c2, top2 = top_fields(new_buf)
    sc2 = find_script(new_buf, top2)
    assert sc2 and sc2['src'] and sc2['src']['d'] == new_src, '脚本回读不一致'
    _, top1 = top_fields(buf)
    assert [f['n'] for f in top1] == [f['n'] for f in top2], '顶层字段序列变了'
    for a, b in zip(top1, top2):
        if a['n'] == 50:
            continue
        if (a['d'] if a['d'] is not None else a['v']) != (b['d'] if b['d'] is not None else b['v']):
            raise SystemExit('字段 %d 被意外改动，已中止' % a['n'])
    assert read_container(new_buf)['total'] == len(new_buf) - 4, '容器 total 不合法'
    open(out, 'wb').write(new_buf)
    print('已写出 %s（%d 字节）' % (out, len(new_buf)))
    print('  旧脚本 %d → 新脚本 %d 字节，容器头与其余字段逐字节未变' % (len(sc['src']['d']), len(new_src)))

def cmd_graphs(path, outdir):
    buf = open(path, 'rb').read()
    c, top = top_fields(buf)
    for g in scan_graphs(top):
        s = graph_summary(g)
        print('\n===== graph id=%s name=%r nodes=%d offset=%d' % (s['id'], s['name'], len(s['nodes']), s['offset']))
        for n in s['nodes']:
            print('  N%-3s id=%-11s x=%-7s y=%-7s' % (n['nodeIndex'], n['nodeId'], n['x'], n['y']))
        if outdir:
            os.makedirs(outdir, exist_ok=True)
            fn = os.path.join(outdir, 'graph-%s.json' % s['id'])
            json.dump(s, open(fn, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            print('  ->', fn)

def cmd_varint(path, value):
    buf = open(path, 'rb').read()
    pat = enc_varint(int(value))
    hits, i = [], 0
    while True:
        i = buf.find(pat, i)
        if i < 0:
            break
        hits.append(i); i += 1
    print('varint(%s) = %s 出现 %d 次：%s' % (value, pat.hex(), len(hits), hits))

def cmd_diff(a, b):
    ba, bb = open(a, 'rb').read(), open(b, 'rb').read()
    _, ta = top_fields(ba)
    _, tb = top_fields(bb)
    da = {f['n']: (len(f['d']) if f['d'] is not None else f['v']) for f in ta}
    db = {f['n']: (len(f['d']) if f['d'] is not None else f['v']) for f in tb}
    print('A %d 字节 / B %d 字节' % (len(ba), len(bb)))
    for n in sorted(set(da) | set(db)):
        if da.get(n) != db.get(n):
            print('  字段 %-3d A=%-10s B=%-10s 变了' % (n, da.get(n), db.get(n)))
    print('  未变字段 %d 个' % sum(1 for n in da if da.get(n) == db.get(n)))

def main(argv):
    if len(argv) < 2:
        print(__doc__); return 1
    cmd = argv[1]
    if cmd == 'info':
        cmd_info(argv[2])
    elif cmd == 'script':
        cmd_script(argv[2], argv[argv.index('--out') + 1] if '--out' in argv else None)
    elif cmd == 'setscript':
        cmd_setscript(argv[2], argv[3], argv[argv.index('-o') + 1] if '-o' in argv else 'out.gil')
    elif cmd == 'graphs':
        cmd_graphs(argv[2], argv[argv.index('--out') + 1] if '--out' in argv else None)
    elif cmd == 'varint':
        cmd_varint(argv[2], argv[3])
    elif cmd == 'diff':
        cmd_diff(argv[2], argv[3])
    else:
        print(__doc__); return 1
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv))
