"""Extract embedded Yuanxing previews in a separate background Blender process."""
import os
import struct
import sys
import zlib
from array import array
from collections import defaultdict
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from offline_asset_preview import NativeAssetPreview


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


def save_png(path, preview):
    width, height = preview.image_size
    pixels = array('i', preview.image_pixels).tobytes()
    stride = width * 4
    rows = b''.join(b'\0' + pixels[i:i+stride] for i in range(len(pixels)-stride, -1, -stride))
    header = struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
                     + chunk(b'IDAT', zlib.compress(rows, 2)) + chunk(b'IEND', b''))


def main():
    library = NativeAssetPreview(os.environ['YUANXING_LIBRARY'])
    cache = Path(os.environ['MILIASTRA_THUMBS'])
    cache.mkdir(parents=True, exist_ok=True)
    groups = defaultdict(dict)
    for pid, item in library.entries.items():
        display = item['display']
        if display.get('file') and display.get('root_name'):
            groups[library.root / display['file']][display['root_name']] = pid
    for path, entries in groups.items():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(str(path), link=True) as (src, dst):
            names = [name for name in src.objects if name in entries]
            dst.objects = names.copy()
        for name, obj in zip(names, dst.objects):
            if obj and obj.preview and obj.preview.image_size[0]:
                save_png(cache / f'{entries[name]}.png', obj.preview)
        print(path.name, len(names), flush=True)
    print('Thumbnails:', len(list(cache.glob('*.png'))))


if __name__ == '__main__':
    main()
