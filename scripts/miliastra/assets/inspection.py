"""Read-only statistics and semantic comparisons for supported asset formats."""
from pathlib import Path
import argparse,json,math,sys
from authoring_io import read_json,sha
from miliastra.assets.core import ASSET_GENERATORS


def ellipse_reference(data, size, palette):
    """Reconstruct the software reference from native sizes and UI rotation."""
    from miliastra.assets.fit import MAX_FIT_PIXELS
    from miliastra.assets.fit_geimg import rasterize

    if (any(type(data.get(key)) is not int for key in ('w', 'h'))
            or [data['w'], data['h']] != size or math.prod(size) > MAX_FIT_PIXELS):
        raise ValueError('原生椭圆数据的画布尺寸与图层不一致或超过上限。')
    rows = data['ellipses']
    if not isinstance(rows, list) or len(rows) > 10_000:
        raise ValueError('原生椭圆需要有序的图元清单，每层最多 10,000 项。')
    shapes = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, list) or len(row) != 6:
            raise ValueError(f'第 {index} 个椭圆需要位置、尺寸、调色板编号和旋转角。')
        x, y, width, height, color, rotation = row
        if (any(type(v) not in (float, int) or abs(v) > sys.float_info.max
                or not math.isfinite(v) for v in (x, y, width, height, rotation))
                or width <= 0 or height <= 0 or type(color) is not int or not 1 <= color <= len(palette)):
            raise ValueError(f'第 {index} 个椭圆的位置、尺寸、角度或调色板编号无效。')
        cx, cy = x + width / 2, y + height / 2
        rx, ry = width / 2, height / 2
        angle = -math.radians(rotation)  # UI Y points up, source-image Y points down.
        co, si = math.cos(angle), math.sin(angle)
        ex, ey = math.hypot(rx * co, ry * si), math.hypot(rx * si, ry * co)
        # Conversion from radians to degrees and back can move a tangent by a few ulps.
        tolerance = max(size) * 1e-12
        if (cx - ex < -tolerance or cy - ey < -tolerance
                or cx + ex > size[0] + tolerance or cy + ey > size[1] + tolerance):
            raise ValueError(f'第 {index} 个椭圆旋转后的轮廓超出画布。')
        shapes.append({'t': 'ellipse', 'x': cx, 'y': cy, 'rx': rx, 'ry': ry, 'a': angle, 'rgba': palette[color - 1]})
    return rasterize({'format': 'geimg-shapes', 'format_version': 1, 'space': 'source_image_pixels',
                      'shapes': shapes}, size, MAX_FIT_PIXELS)


def inspect(path):
    from PIL import Image
    path=Path(path);raw=path.read_bytes();image=None;controls=None;representation='image';extra={}
    checks={};diagnostics=[]
    if path.suffix.lower()=='.json':
        value=read_json(path)
        if isinstance(value,dict) and value.get('schema')==1 and 'shapes'in value:
            from miliastra.assets.pipeline import procedural
            image=procedural(value);representation='shapes'
        elif (isinstance(value, dict) and type(value.get('schema')) is int and value.get('generator') in ASSET_GENERATORS
              and (value.get('schema') == 1 and value.get('target') in ('rectangles', 'text')
                   or value.get('schema') == 2 and value.get('target') == 'native-ellipses')):
            representation=value['target'];data=value['data'];size=value['grid_size']
            if len(size)!=2 or any(type(n)is not int or n<=0 for n in size) or math.prod(size)>1048576:raise ValueError('Invalid asset dimensions')
            if representation in ('rectangles', 'native-ellipses'):
                palette = data['palette']
                if not isinstance(palette, list) or any(not isinstance(c,list) or len(c)!=4 or any(type(v)is not int or not 0<=v<=255 for v in c) for c in palette):raise ValueError('Invalid RGBA palette')
            if representation == 'native-ellipses':
                image = ellipse_reference(data, size, palette)
                controls = len(data['ellipses'])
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
            if original.width*original.height>1048576:raise ValueError('Image exceeds inspection pixel limit')
            image=original.convert('RGBA')
    if image is not None:
        alpha = image.getchannel('A').histogram()
        colors = image.getcolors(image.width * image.height)
        extra.update({'size': list(image.size), 'rgba_colors': len(colors), 'transparent_pixels': alpha[0],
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
