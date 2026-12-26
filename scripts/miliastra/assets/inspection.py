"""Read-only statistics and semantic comparisons for supported asset formats."""
from pathlib import Path
import argparse,json,math,sys
from authoring_io import read_json,sha
from miliastra.assets.core import ASSET_GENERATOR
from miliastra.assets.pipeline import MAX_GRID_PIXELS, MAX_SOURCE_PIXELS


def legacy_ellipses(data, size):
    """Translate schema 2 top-left boxes to the current centre-based image controls."""
    if any(type(data.get(k)) is not int for k in ('w', 'h')) or [data['w'], data['h']] != size:
        raise ValueError('原生椭圆数据的画布尺寸与图层不一致')
    rows = data['ellipses']
    if not isinstance(rows, list) or len(rows) > 10_000:
        raise ValueError('原生椭圆须是最多 10,000 项的列表')
    shapes = []
    for n, row in enumerate(rows, 1):
        if not isinstance(row, list) or len(row) != 6:
            raise ValueError(f'第 {n} 个椭圆需要位置、尺寸、调色板编号和旋转角')
        x, y, w, h, color, turn = row
        if any(type(v) not in (int, float) or abs(v) > sys.float_info.max or not math.isfinite(v)
               for v in (x, y, w, h, turn)) or w <= 0 or h <= 0:
            raise ValueError(f'第 {n} 个椭圆的位置、尺寸或角度无效')
        cx, cy = x + w / 2, y + h / 2
        co, si = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        rx, ry = math.hypot(w * co, h * si) / 2, math.hypot(w * si, h * co) / 2
        tolerance = max(size) * 1e-12
        if min(cx - rx, cy - ry, size[0] - cx - rx, size[1] - cy - ry) < -tolerance:
            raise ValueError(f'第 {n} 个椭圆旋转后的轮廓超出画布')
        shapes.append([100002, cx, cy, w, h, turn, color])
    return shapes


def color_count(image):
    """Count exact RGBA values without allocating a Python tuple for every HD pixel."""
    colors = image.getcolors(min(MAX_GRID_PIXELS, image.width * image.height))
    if colors is not None:
        return len(colors)
    # High-colour images can contain millions of distinct pixels. Count one bit per
    # colour, allocating a page only for channel pairs that actually occur.
    pages = {}
    for value in memoryview(image.tobytes()).cast('I'):
        key = value >> 16
        if key not in pages:
            pages[key] = bytearray(8192)
        pages[key][(value & 65535) >> 3] |= 1 << (value & 7)
    return sum(int.from_bytes(page, 'little').bit_count() for page in pages.values())


def inspect(path):
    from PIL import Image
    path=Path(path);raw=path.read_bytes();image=None;controls=None;representation='image';extra={}
    checks={};diagnostics=[]
    if path.suffix.lower()=='.json':
        value=read_json(path)
        if isinstance(value,dict) and value.get('schema')==1 and 'shapes'in value:
            from miliastra.assets.pipeline import procedural
            image=procedural(value);representation='shapes'
        elif (isinstance(value, dict) and type(value.get('schema')) is int and value.get('generator') == ASSET_GENERATOR
              and (value['schema'] == 1 and value.get('target') in ('rectangles', 'shapes', 'text')
                   or value['schema'] == 2 and value.get('target') == 'native-ellipses')):
            representation=value['target'];data=value['data'];size=value['grid_size']
            limit = MAX_SOURCE_PIXELS if representation == 'shapes' else MAX_GRID_PIXELS
            if not isinstance(size, list) or len(size)!=2 or any(type(n)is not int or n<=0 for n in size) or math.prod(size)>limit:raise ValueError('Invalid asset dimensions')
            if representation in ('rectangles', 'shapes', 'native-ellipses'):
                palette = data['palette']
                if not isinstance(palette, list) or any(not isinstance(c,list) or len(c)!=4 or any(type(v)is not int or not 0<=v<=255 for v in c) for c in palette):raise ValueError('Invalid RGBA palette')
            if representation in ('shapes', 'native-ellipses'):
                from miliastra.assets.shapes import unpack
                from miliastra.native.ui_preview import render
                if representation == 'native-ellipses':
                    data = {**data, 'shapes': legacy_ellipses(data, size)}
                if not isinstance(data['shapes'], list) or len(data['shapes']) > 10_000:raise ValueError('shapes 须是最多 10,000 项的列表')
                image = render(unpack(data, size))
                controls = len(data['shapes'])
                extra = {'raster': 'software_shape_reference'}
                if representation == 'native-ellipses':
                    extra = {'raster': 'software_ellipse_reference',
                             'geometry_sha256': sha(json.dumps([palette, data['ellipses']], separators=(',', ':')).encode())}
            elif representation=='rectangles':
                rects=data['rects']
                image=Image.new('RGBA',tuple(size));used=set()
                for rect in rects:
                    if not isinstance(rect,list) or len(rect)!=5 or any(type(v)is not int for v in rect):raise ValueError('Invalid rectangle')
                    x,y,w,h,color=rect
                    if x<0 or y<0 or w<=0 or h<=0 or x+w>size[0] or y+h>size[1] or not 1<=color<=len(palette):raise ValueError('Rectangle outside grid or palette')
                    for yy in range(y,y+h):
                        for xx in range(x,x+w):
                            key=yy*size[0]+xx
                            if key in used:raise ValueError('Overlapping asset rectangles')
                            used.add(key);image.putpixel((xx,yy),tuple(palette[color-1]))
                controls=len(rects)
            elif representation=='text':
                tiles=data['tiles']
                for t in tiles:
                    if not isinstance(t.get('text'),str) or any(type(t.get(k))not in (int,float) or not math.isfinite(t[k]) for k in ('x','y','width','height','font_size')) or any(t[k]<=0 for k in ('width','height','font_size')):raise ValueError('Invalid text tile')
                controls=len(tiles);extra={'text_bytes':sum(len(t['text'].encode('utf-8')) for t in tiles),'tiles':tiles,'raster':'not_checked'}
            else:raise ValueError('Unknown asset representation')
            if type(value['controls']) is not int or value['controls']!=controls:raise ValueError('Declared control count differs from payload')
            parameters=value.get('parameters',{})
            for check,key,counts in [('control_budget','max_controls',[controls]),
                                     *([('text_tile_bytes','max_bytes',[len(t['text'].encode('utf-8')) for t in tiles])]
                                       if representation=='text' else [])]:
                limit = (value['control_budget']['limit'] if check == 'control_budget' and 'control_budget' in value
                         else parameters.get(key))
                minimum = 0 if check == 'control_budget' else 1
                if limit is not None and (type(limit) is not int or limit < minimum):
                    raise ValueError(f'{key} must be an integer >= {minimum}')
                actual=max(counts,default=0)
                status='not_checked' if limit is None else 'failed' if actual>limit else 'passed'
                checks[check]={'status':status,'limit':limit,'actual':actual}
                if status=='failed':
                    diagnostic={'code':'asset_'+check+'_exceeded','message':f'{key} limit exceeded',
                                'expected':limit,'actual':actual}
                    if check=='text_tile_bytes':
                        diagnostic['tiles']=[{'index':index,'bytes':size} for index,size in enumerate(counts) if size>limit]
                    diagnostics.append(diagnostic)
        else:raise ValueError('Unsupported asset JSON or asset schema')
    else:
        with Image.open(path)as original:
            if getattr(original,'n_frames',1)!=1:raise ValueError('Select a single animation frame')
            if original.width*original.height>MAX_SOURCE_PIXELS:raise ValueError('Image exceeds inspection pixel limit')
            image=original.convert('RGBA')
    if image is not None:
        alpha = image.getchannel('A').histogram()
        extra.update({'size': list(image.size), 'rgba_colors': color_count(image), 'transparent_pixels': alpha[0],
                      'partial_alpha_pixels': sum(alpha[1:255]), 'rgba_sha256': sha(image.tobytes())})
    return {'schema':1,'status':'failed' if diagnostics else 'passed','source_sha256':sha(raw),'source_bytes':len(raw),'representation':representation,'controls':controls,
            **extra,'checks':checks,'diagnostics':diagnostics,'scope':'input legality and representation statistics','platform_compatibility':'not_checked','host':'not_checked'}

def difference(left,right):
    a=inspect(left);b=inspect(right)
    keys=set(a)|set(b);ignore={'source_sha256','status','schema','scope','platform_compatibility','host'}
    return {'schema':1,'status':'failed' if any(row['status']=='failed' for row in (a,b)) else 'passed','before':a,'after':b,'changes':{k:{'before':a.get(k),'after':b.get(k)} for k in sorted(keys-ignore) if a.get(k)!=b.get(k)},'comparison':'representation statistics and exact normalized RGBA digest when available','host':'not_checked'}

def main(argv=None):
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='operation',required=True);s=sub.add_parser('check');s.add_argument('input');d=sub.add_parser('diff');d.add_argument('input');d.add_argument('other')
    a=p.parse_args(argv)
    try:
        r=inspect(a.input) if a.operation=='check' else difference(a.input,a.other)
    except (ValueError,OSError,KeyError,TypeError) as exc:
        r={'schema':1,'status':'failed','checks':{},'diagnostics':[{'code':'asset_inspection_failed','message':str(exc)}]}
    print(json.dumps(r,ensure_ascii=False,indent=2))
    return 2 if r['status']=='failed' else 0
