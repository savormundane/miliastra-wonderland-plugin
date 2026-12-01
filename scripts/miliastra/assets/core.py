"""Plugin-owned image preparation and rectangle/rich-text compilation; Pillow only."""
from contextlib import contextmanager

ASSET_GENERATOR = 'miliastra-wonderland-assets'
ASSET_GENERATORS = (ASSET_GENERATOR, 'genshin-ugc-assets')

# 奇匠学院《编辑项范围限制》mh74ae9fsg8i. A dynamic parent is not an editor group.
PLAYER_SCREEN_CONTROLS = 10_000
EDITOR_GROUP_CONTROLS = 1_000


@contextmanager
def open_single_image(source, max_pixels, *, formats=None):
    from PIL import Image
    try:
        image = Image.open(source, formats=formats)
    except Image.DecompressionBombError as error:
        raise ValueError(f'{source.name}: {error} This tool allows {max_pixels} source pixels; preprocess explicitly') from error
    with image:
        width, height = image.size
        if width * height > max_pixels:
            raise ValueError(f'{source.name}: {width}x{height} exceeds {max_pixels} pixels; preprocess explicitly')
        if getattr(image, 'n_frames', 1) != 1:
            raise ValueError('Extract animation frames explicitly')
        yield image


def harden(image, threshold):
    from PIL import Image
    mask = image.getchannel('A').point([0] * threshold + [255] * (256 - threshold))
    result = Image.new('RGBA', image.size)
    result.paste(image, mask=mask)
    result.putalpha(mask)
    return result


def compile_image(image, step, colors, threshold):
    from PIL import Image
    image = harden(image.convert('RGBA'), threshold)
    size = (max(1, (image.width + step - 1) // step),
            max(1, (image.height + step - 1) // step))
    image = harden(image.convert('RGBa').resize(size, Image.Resampling.BOX)
                   .convert('RGBA'), threshold)
    preview, palette, grid = quantized_grid(image, colors)
    return preview, palette, rectangles(image.size, palette, grid) if palette else []


def quantized_grid(image, colors):
    from PIL import Image
    pixels = list(image.getdata())
    foreground = [p[:3] for p in pixels if p[3]]
    if not foreground:
        return image, [], []
    swatch = Image.new('RGB', (len(foreground), 1))
    swatch.putdata(foreground)
    quantized = swatch.quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    color_values = quantized.getpalette()
    ids = iter(quantized.getdata())
    palette, mapping, grid = [], {}, []
    for p in pixels:
        if not p[3]:
            grid.append(0)
            continue
        old = next(ids)
        if old not in mapping:
            mapping[old] = len(palette) + 1
            palette.append(color_values[old * 3:old * 3 + 3] + [255])
        grid.append(mapping[old])
    preview = Image.new('RGBA', image.size)
    preview.putdata([tuple(palette[i - 1]) if i else (0, 0, 0, 0) for i in grid])
    return preview, palette, grid


def rectangles(size, palette, grid):
    width, height = size
    rects, previous = [], {}
    for y in range(height):
        current, x = {}, 0
        while x < width:
            key = grid[y * width + x]
            if not key:
                x += 1
                continue
            end = x + 1
            while end < width and grid[y * width + end] == key:
                end += 1
            run = (x, end - x, key)
            if run in previous:
                index = previous[run]
                rects[index][3] += 1
            else:
                index = len(rects)
                rects.append([x, y, end - x, 1, key])
            current[run] = index
            x = end
        previous = current
    seen = [0] * len(grid)
    for x, y, w, h, color in rects:
        assert 1 <= color <= len(palette)
        assert x >= 0 and y >= 0 and x + w <= width and y + h <= height
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                i = yy * width + xx
                assert not seen[i] and grid[i] == color
                seen[i] = color
    assert seen == grid, 'Rectangles must exactly cover quantized foreground'
    return rects



def compile_tiles(image, *, width, height, alpha_min=128, columns=64, max_bytes=4096, cell=16, fit='auto'):
    from PIL import Image
    if any(type(v)!=int or v<1 for v in (width,height,columns,max_bytes,cell)):
        raise ValueError('Dimensions, columns, byte budget and cell must be positive integers')
    if width*height>1048576:raise ValueError('Grid exceeds 1048576 pixels; reduce dimensions explicitly')
    if type(alpha_min)!=int or not 1<=alpha_min<=255:raise ValueError('alpha_min must be 1..255')
    if fit not in ('auto','fixed'):raise ValueError('fit must be auto or fixed')
    grid=image.convert('RGBA').convert('RGBa').resize((width,height),Image.Resampling.BOX).convert('RGBA')
    preview=harden(grid,alpha_min)
    return preview,text_tiles(preview,columns,max_bytes,cell,fit)


def text_tiles(image, columns, max_bytes, cell, fit):
    width,height=image.size
    pixels=image.load()
    tag_bytes=len('<color=#000000></color>')
    pixel_bytes=len('■'.encode('utf-8'))
    tiles=[]
    for y in range(height):
        x=0
        while x<width:
            if not pixels[x,y][3]:x+=1;continue
            start=x;runs=[];used_bytes=0
            while x<width and pixels[x,y][3] and x-start<columns:
                color=pixels[x,y][:3]
                new_run=not runs or runs[-1][0]!=color
                increment=pixel_bytes + (tag_bytes if new_run else 0)
                if used_bytes+increment>max_bytes:
                    if not runs:raise ValueError('Byte budget cannot hold one colored pixel')
                    break
                if new_run:runs.append([color,1])
                else:runs[-1][1]+=1
                used_bytes+=increment
                x+=1
            text=''.join('<color=#%02X%02X%02X>'%color+'■'*count+'</color>' for color,count in runs)
            count=x-start
            tiles.append({'x':start*cell,'y':y*cell,'width':(columns if fit=='fixed' else count)*cell,
                          'height':cell,'columns':count,'text':text,'font_size':cell})
    return tiles


def compile_prepared(image, target, colors, columns, max_bytes, cell, fit):
    # Both outputs consume the same hardened, quantized reference grid.
    preview,palette,grid=quantized_grid(image,colors)
    if target=='rectangles':
        rects=rectangles(image.size,palette,grid) if palette else []
        return preview,{'palette':palette,'rects':rects},len(rects)
    tiles=text_tiles(preview,columns,max_bytes,cell,fit)
    return preview,{'tiles':tiles},len(tiles)


def rectangle_data(image, *, limit=None):
    """Losslessly lower the reconstructed raster to the existing rectangle/Lua contract."""
    palette = []
    ids = {}
    rects = []
    previous = {}
    pixels = image.load()
    for y in range(image.height):
        active = {}
        x = 0
        while x < image.width:
            color = pixels[x, y]
            if not color[3]:
                x += 1
                continue
            end = x + 1
            while end < image.width and pixels[end, y] == color:
                end += 1
            if color not in ids:
                ids[color] = len(palette) + 1
                palette.append(list(color))
            key = (x, end - x, ids[color])
            if key in previous:
                row = previous[key]
                row[3] += 1
            else:
                if limit is not None and len(rects) >= limit:
                    return None
                row = [x, y, end - x, 1, ids[color]]
                rects.append(row)
            active[key] = row
            x = end
        previous = active
    return {'rects': rects, 'palette': palette}


def display_raster(image, size):
    """Sample the reference at display size, retaining premultiplied color to the nearest byte."""
    from PIL import Image

    if image.size == size:
        return image
    sampled = image.convert('RGBa').resize(size, Image.Resampling.BOX)
    raster = Image.new('RGBA', size)
    pixels = []
    for color in sampled.get_flattened_data():
        alpha = color[3]
        if alpha:
            # Rounding to nearest makes premultiplication reproduce this sample exactly.
            rgb = tuple(min(255, (c * 255 + alpha // 2) // alpha) for c in color[:3])
            color = (*rgb, alpha)
        pixels.append(color)
    raster.putdata(pixels)
    return raster


def region_sums(premultiplied):
    """Return an integral-image lookup of premultiplied RGBA channel totals."""
    width, height = premultiplied.size
    stride = width + 1
    tables = []
    for channel in premultiplied.split():
        pixels = channel.tobytes()
        sums = [0] * (stride * (height + 1))
        for y in range(height):
            total = 0
            previous = y * stride
            for x in range(width):
                total += pixels[y * width + x]
                sums[previous + stride + x + 1] = sums[previous + x + 1] + total
        tables.append(sums)

    def totals(box):
        x0, y0, x1, y1 = box
        tl, bl = y0 * stride + x0, y1 * stride + x0
        tr, br = tl + x1 - x0, bl + x1 - x0
        return tuple(s[br] - s[tr] - s[bl] + s[tl] for s in tables)

    return totals


def adaptive_rectangles(image, budget, colors):
    """Spend each additional control on the axis cut with the largest reduction in squared error."""
    import heapq
    from PIL import Image

    width, height = image.size
    alpha = image.getchannel('A')
    preview = Image.new('RGBA', image.size)
    bounds = alpha.getbbox()
    if bounds is None:
        return preview, {'palette': [], 'rects': []}, 0

    # Summed-area tables of premultiplied channels give exact regional means at any cut.
    premultiplied = image.convert('RGBa')
    totals = region_sums(premultiplied)

    leaves = {}
    splits = []

    def add_region(box):
        x0, y0, x1, y1 = box
        # A transparent margin needs no control. Tighten each child before spending another cut.
        ink = alpha.crop(box).getbbox()
        if ink is None:
            return
        x0, y0, x1, y1 = x0 + ink[0], y0 + ink[1], x0 + ink[2], y0 + ink[3]
        box = (x0, y0, x1, y1)
        channels = totals(box)
        area = (x1 - x0) * (y1 - y0)
        opacity = channels[3]
        rgba = tuple(min(255, round(v * 255 / opacity)) for v in channels[:3])
        leaves[box] = (*rgba, max(1, round(opacity / area)))
        if area == 1:
            return
        best_gain = 0
        best_cut = None
        for axis, low, high in ((0, x0, x1), (1, y0, y1)):
            for cut in range(low + 1, high):
                first = (x0, y0, cut, y1) if axis == 0 else (x0, y0, x1, cut)
                left_area = (first[2] - x0) * (first[3] - y0)
                right_area = area - left_area
                # Between-region variance: the decrease in premultiplied RGBA squared error.
                gain = sum((v * area - full * left_area) ** 2
                           for v, full in zip(totals(first), channels)) / (area * left_area * right_area)
                if gain > best_gain:
                    best_gain = gain
                    best_cut = (axis, cut)
        # A checker or crossing can have the same mean along every row and column.
        # Defer its first neutral cut until all immediately beneficial cuts are used.
        if best_cut is None and any(lo < hi for lo, hi in premultiplied.crop(box).getextrema()):
            if x1 - x0 >= y1 - y0:
                best_cut = (0, (x0 + x1) // 2)
            else:
                best_cut = (1, (y0 + y1) // 2)
        if best_cut is not None:
            heapq.heappush(splits, (-best_gain, box, best_cut))

    add_region(bounds)
    while splits and len(leaves) < budget:
        _, box, (axis, cut) = heapq.heappop(splits)
        x0, y0, x1, y1 = box
        del leaves[box]
        if axis == 0:
            parts = ((x0, y0, cut, y1), (cut, y0, x1, y1))
        else:
            parts = ((x0, y0, x1, cut), (x0, cut, x1, y1))
        for part in parts:
            add_region(part)

    shades = list(leaves.values())
    if len(set(shades)) > colors:
        # Weight by covered area only. Empty margins must not consume a palette entry.
        areas = [(x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in leaves]
        swatch = Image.new('RGBA', (sum(areas), 1))
        offsets = []
        offset = 0
        for area, color in zip(areas, shades):
            offsets.append(offset)
            swatch.paste(color, (offset, 0, offset + area, 1))
            offset += area
        quantized = swatch.quantize(colors=colors, dither=Image.Dither.NONE).convert('RGBA')
        shades = [quantized.getpixel((offset, 0)) for offset in offsets]
    palette = {}
    rects = []
    for (x0, y0, x1, y1), color in zip(leaves, shades):
        if color[3]:
            index = palette.setdefault(color, len(palette) + 1)
            rects.append([x0, y0, x1 - x0, y1 - y0, index])
            preview.paste(color, (x0, y0, x1, y1))
    return preview, {'palette': [list(color) for color in palette], 'rects': rects}, len(rects)


def contour_rectangles(image, budget):
    """Fit disjoint solid rectangles directly on the target grid, including soft edges."""
    import heapq
    from functools import lru_cache
    from PIL import Image

    target = image.convert('RGBa')
    totals = region_sums(target)
    alpha = image.getchannel('A')
    # A faint fringe should survive in the target, but spending one rectangle to
    # paint its entire bounding box can destroy the silhouette. Try successively
    # tighter extents and score both the painted and the omitted pixels.
    minimum, maximum = alpha.getextrema()
    thresholds = [1] + [cutoff for cutoff in (64, 160, 224) if minimum < cutoff <= maximum]
    masks = [alpha.point([0] * cutoff + [255] * (256 - cutoff)) for cutoff in thresholds]

    @lru_cache(maxsize=4096)
    def benefit(box):
        x0, y0, x1, y1 = box
        channels = totals(box)
        # With a constant mean the squared error saved versus empty background
        # is |sum(pixel)|² / area. Dropped pixels stay in the comparison.
        return sum(v * v for v in channels) / ((x1 - x0) * (y1 - y0))

    def fit_region(region):
        best = 0.0
        fill = bounds = None
        previous = None
        for mask in masks:
            local = mask.crop(region).getbbox()
            if local is None:
                break
            if local == previous:
                continue
            previous = local
            x0, y0, x1, y1 = local
            box = (region[0] + x0, region[1] + y0, region[0] + x1, region[1] + y1)
            if bounds is None:
                bounds = box
            gain = benefit(box)
            if gain > best:
                best, fill = gain, box
        return bounds, fill, best

    pending = []
    tree = {}

    def add(current):
        bounds, fill, value = current
        if bounds is None:
            return
        tree[bounds] = (fill, value, None)
        x0, y0, x1, y1 = bounds
        if not any(low < high for low, high in target.crop(bounds).getextrema()):
            return
        best = None
        for axis, low, high in ((0, x0, x1), (1, y0, y1)):
            for cut in range(low + 1, high):
                if axis == 0:
                    regions = ((x0, y0, cut, y1), (cut, y0, x1, y1))
                else:
                    regions = ((x0, y0, x1, cut), (x0, cut, x1, y1))
                children = tuple(fit_region(part) for part in regions)
                gain = children[0][2] + children[1][2] - value
                if best is None or gain > best[0]:
                    best = (gain, children)
        if best is not None:
            heapq.heappush(pending, (-best[0], bounds, best[1]))

    root = fit_region((0, 0, image.width, image.height))
    add(root)
    # Each split replaces one foreground region with two. Both children have
    # ink because "bounds" already hugs the nontransparent pixels on all sides.
    leaf_count = 1
    while pending and leaf_count < 3 * budget:
        _, bounds, children = heapq.heappop(pending)
        tree[bounds] = (*tree[bounds][:2], tuple(child[0] for child in children))
        for child in children:
            add(child)
        leaf_count += 1

    # A useful highlight can need two cuts before either cut pays off. Allocate
    # the actual control count across the deeper tree. Zero leaves is a valid
    # alternative for a barely visible fringe; its omitted pixels still score.
    allocations = {}
    for bounds, (_, value, children) in reversed(tree.items()):
        choices = [(0., None), (value, None)]
        if children:
            left, right = (allocations[part] for part in children)
            max_count = min(budget, len(left) + len(right) - 2)
            choices.extend([(-1., None)] * (max_count - 1))
            for i, (first, _) in enumerate(left):
                for j in range(min(len(right), max_count - i + 1)):
                    score = first + right[j][0]
                    if score > choices[i + j][0]:
                        choices[i + j] = (score, i)
        allocations[bounds] = choices

    fills = []
    if root[0] is not None:
        root_choices = allocations[root[0]]
        count = max(range(len(root_choices)), key=lambda k: root_choices[k][0])
        todo = [(root[0], count)]
        while todo:
            bounds, count = todo.pop()
            if count:
                _, left_count = allocations[bounds][count]
                fill, _, children = tree[bounds]
                if left_count is None:
                    fills.append(fill)
                else:
                    todo.extend(((children[1], count - left_count), (children[0], left_count)))

    preview = Image.new('RGBA', image.size)
    palette = {}
    rects = []
    for fill in fills:
        x0, y0, x1, y1 = fill
        r, g, b, a = totals(fill)
        if not a:
            continue
        area = (x1 - x0) * (y1 - y0)
        color = tuple(min(255, (v * 255 + a // 2) // a) for v in (r, g, b)) + (max(1, (a + area // 2) // area),)
        rects.append([x0, y0, x1 - x0, y1 - y0, palette.setdefault(color, len(palette) + 1)])
        preview.paste(color, fill)
    return preview, {'palette': [list(color) for color in palette], 'rects': rects}, len(rects)
