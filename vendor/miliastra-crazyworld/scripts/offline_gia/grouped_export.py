"""Experimental XingGou-based local encoder for an embedded scene snapshot.

Supports native empty hosts and direct decorations. Environments are copied
from a matching source GIA, never inferred from an incomplete schema.
"""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

if __package__:
    from .prefab_id import HOST_PREFAB_ID, parse_prefab_id
else:
    from prefab_id import HOST_PREFAB_ID, parse_prefab_id

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'vendor_sources' / 'vendor' / 'format_support'))
from format_core.export.decoration import _load_template, _patch_parent_asset, _patch_decoration_asset
from format_core.protobuf import wire as w

TEMPLATE = ROOT / 'vendor_sources' / 'vendor' / 'format_support' / 'Template' / 'decoration_template.gia'

def fields_of(fields, key):
    raw = w.first_bytes(fields, key)
    if raw is None:
        raise ValueError(f'Missing message field {key}')
    return w.parse_fields(raw)

def edit_asset_fields(asset_bytes, is_parent, appearance, *, host=None, display_type=0):
    asset = w.parse_fields(asset_bytes)
    wrapper_num, container = (12, 6) if is_parent else (21, 5)
    wrapper = fields_of(asset, wrapper_num)
    core = fields_of(wrapper, 1)
    slots = [(i, w.parse_fields(f.value)) for i,f in enumerate(core)
             if f.number == container and f.wire_type == 2
             and w.first_varint(w.parse_fields(f.value),1) == 22]
    if len(slots) != 1:
        raise ValueError('Appearance component not unique')
    i, slot = slots[0]
    display = fields_of(slot, 32)
    display[:] = [f for f in display if f.number not in (1,2,3,4,5,6,7,8,9)]
    if appearance.get('custom_color_enabled', False):
        w.set_varint(display, 1, 1)
        w.set_varint(display, 3, int(appearance['color_argb']))
        w.set_fixed32(display, 4, float(appearance['opacity']))
        w.set_varint(display, 5, int(appearance['color_rgb']))
        w.set_varint(display, 6, int(appearance['blend_mode']))
    if appearance.get('override_decor_color', False):
        w.set_varint(display, 2, 1)
    if appearance.get('custom_material_enabled', False):
        w.set_varint(display, 7, 1)
        w.set_varint(display, 9, int(appearance['fill_material']))
    if appearance.get('override_decor_material', False):
        w.set_varint(display, 8, 1)
    w.set_bytes(slot, 32, w.rebuild_message(display))
    core[i] = core[i].with_value(w.rebuild_message(slot))
    if not is_parent and not any(f.number == 5 and f.wire_type == 2
            and w.first_varint(w.parse_fields(f.value), 1) == 8 for f in core):
        visibility = w.rebuild_message([w.varint_field(1, 8),
                                      w.len_field(18, w.rebuild_message([w.varint_field(1, 1)]))])
        core.append(w.len_field(5, visibility))
    # The grouped decoration template omits the optional range-display component.
    if not is_parent and display_type and not any(f.number == 5 and f.wire_type == 2
            and w.first_varint(w.parse_fields(f.value), 1) == 20 for f in core):
        payload = w.rebuild_message([w.varint_field(2, display_type)])
        slot = w.rebuild_message([w.varint_field(1, 20), w.len_field(30, payload)])
        core.append(w.len_field(5, slot))
    if host is not None:
        w.set_varint(wrapper, 2, int(host.get('shell_id', 1402)))
        w.set_varint(wrapper, 3, int(host.get('variant', 0)))
    w.set_bytes(wrapper, 1, w.rebuild_message(core))
    w.set_bytes(asset, wrapper_num, w.rebuild_message(wrapper))
    return w.rebuild_message(asset)

edit_appearance = edit_asset_fields

def vector(entity, key):
    return tuple(float(entity[key][axis]) for axis in 'xyz')

def environment_assets(data):
    return [f for f in w.parse_fields(data[20:-4])
            if f.number == 1 and f.wire_type == 2 and w.first_varint(w.parse_fields(f.value), 5) == 49]

def load_environment_assets(environments, env_source, reference, baseline_report):
    if not env_source or not reference or not baseline_report:
        raise ValueError('Environment requires source GIA, matching reference request, and baseline report')
    expected = json.loads(Path(baseline_report).read_bytes())
    reference_bytes = Path(reference).read_bytes()
    if hashlib.sha256(reference_bytes).hexdigest() != expected['request_sha256']:
        raise ValueError('Reference request hash differs from baseline report')
    if environments != json.loads(reference_bytes).get('environments'):
        raise ValueError('Environment differs from reference request')
    data = Path(env_source).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected['gia_sha256']:
        raise ValueError('Environment source GIA hash differs from baseline report')
    assets = environment_assets(data)
    if len(assets) != len(environments):
        raise ValueError('Environment count differs from source GIA')
    return assets

def _prefab_asset(parent):
    """Reuse the patched empty model's shared properties, never its entity overrides."""
    asset = w.parse_fields(parent)
    meta = fields_of(asset, 1)
    w.set_varint(meta, 3, 1)
    w.set_bytes(asset, 1, w.rebuild_message(meta))
    w.set_varint(asset, 5, 1)
    entity = fields_of(fields_of(asset, 12), 1)
    # Prefab 11.1 stores a model ID directly, then properties (6) and components (7).
    body = [w.varint_field(1, w.first_varint(entity, 1)), w.varint_field(2, HOST_PREFAB_ID)]
    for field in entity:
        if field.number == 5:
            if w.first_varint(w.parse_fields(field.value), 1) in (1, 13, 14, 38, 40, 111, 61, 62):
                body.append(w.len_field(6, field.value))
        elif field.number == 6:
            body.append(w.len_field(7, field.value))
    body.append(w.varint_field(10, 1))
    asset = [f for f in asset if f.number != 12]
    asset.append(w.len_field(11, w.rebuild_message([w.len_field(1, w.rebuild_message(body))])))
    return w.rebuild_message(asset)


def _prefab_decoration(encoded):
    # The owner discriminant and the empty oneof differ for prefab and placed entity.
    asset = w.parse_fields(encoded)
    wrapper = fields_of(asset, 21)
    body = fields_of(wrapper, 1)
    child = [f for f in body if f.number in (1, 2)]
    child.append(w.varint_field(3, 1))
    # Prefab decorations inherit visibility. Hidden inputs are rejected before encoding.
    child.extend(f for f in body if f.number == 4 or
                 (f.number == 5 and w.first_varint(w.parse_fields(f.value), 1) != 8))
    child.append(w.len_field(11, b""))
    w.set_bytes(wrapper, 1, w.rebuild_message(child))
    w.set_bytes(asset, 21, w.rebuild_message(wrapper))
    return w.rebuild_message(asset)


def build(doc, output, *, env_source=None, reference=None, baseline_report=None, prefab=False,
          overwrite=False, source_name=None, quiet=False):
    entities=doc.get('entities',[])
    by_id={e['entity_id']:e for e in entities}
    if not entities or len(by_id)!=len(entities):
        raise ValueError('Empty scene or duplicate IDs')
    parents=[e for e in entities if e.get('gia_parent_id') is None]
    children=[e for e in entities if e.get('gia_parent_id') is not None]
    if doc.get('lights') or doc.get('terrains'):
        raise ValueError('Independent lights and terrains not supported')
    if any(parse_prefab_id(e.get('prefab_id')) != HOST_PREFAB_ID for e in parents):
        raise ValueError('Only empty-model hosts supported in this prototype')
    if prefab and (len(parents) != 1 or not children or doc.get('environments')
                   or not parents[0].get('unit', {}).get('is_static', True)):
        raise ValueError("A static prefab needs exactly one static empty host and 1..999 decorations")
    groups={p['entity_id']:[] for p in parents}
    for e in children:
        if e['gia_parent_id'] not in groups:
            raise ValueError('Missing or nested host')
        if e.get('shell_id', 1402) != 1402 or e.get('variant', 0) != 0 or not e.get('unit', {}).get('is_static', True):
            raise ValueError(f"Decoration {e['name']!r} cannot encode an independent shell_id, variant, or dynamic unit")
        groups[e['gia_parent_id']].append(e)
    if any(len(v)>999 for v in groups.values()):
        raise ValueError('More than 999 decorations per host')
    for e in entities:
        if not all(value > 0 for value in vector(e, 'scale')):
            raise ValueError(f"Grouped export requires positive scale: {e['name']!r}")
        if not 0 <= float((e.get('appearance') or {}).get('opacity', 100)) <= 100:
            raise ValueError(f"Opacity must be between 0 and 100: {e['name']!r}")
        if not (e.get('visibility') or {}).get('model_visible',True):
            raise ValueError('Hidden entities are not yet supported')
        if (e.get('display') or {}).get('display_type',0) not in (0,1,2):
            raise ValueError('Unsupported display type')
    header,footer,_,root=_load_template(TEMPLATE)
    parent_template=next(f.value for f in root if f.number==1 and f.wire_type==2)
    decoration_template=next(f.value for f in root if f.number==2 and f.wire_type==2)
    env_assets=[]
    if doc.get('environments'):
        env_assets=load_environment_assets(doc['environments'], env_source, reference, baseline_report)
    assets=[];decs=[];mapping=[]
    for index,host in enumerate(parents,1):
        parent_id=0x40400000+index
        source_children=groups[host['entity_id']]
        decorations=[];metas=[];ids=[]
        for child in source_children:
            did=0x40000000+1+len(decs)+len(decorations)
            app=child.get('appearance',{});c=child.get('collision',{})
            rgb=int(app.get('color_rgb',0xffffff))
            item={'template_id':parse_prefab_id(child.get('prefab_id')),'name':child['name'],
                  'rotation':vector(child,'rotation'),'scale':vector(child,'scale'),
                  'color':[(rgb>>16)&255,(rgb>>8)&255,rgb&255,float(app.get('opacity',100))],
                  'custom_color_enabled':bool(app.get('custom_color_enabled',False)),
                  'enable_collision':bool(c.get('is_active',False)),
                  'enable_climb':bool(c.get('penetrable',False)),
                  'out_of_range_display_mode':int(child.get('display',{}).get('display_type',0))}
            encoded,meta,_=_patch_decoration_asset(decoration_template,decoration_id=did,
                owner_id=parent_id,item=item,local_position=vector(child,'position'),
                local_scale=vector(child,'scale'))
            encoded = edit_asset_fields(encoded, False, app, display_type=item['out_of_range_display_mode'])
            if prefab:
                encoded = _prefab_decoration(encoded)
            decorations.append(w.len_field(2, encoded))
            metas.append(meta);ids.append(did)
            mapping.append({'source_id':child['entity_id'],'gia_id':did,'parent':parent_id,'kind':'decoration'})
        app=host.get('appearance',{});c=host.get('collision',{})
        parent=_patch_parent_asset(parent_template,parent_id=parent_id,name=host['name'],
            position=vector(host,'position'),rotation=vector(host,'rotation'),
            decoration_metas=metas,decoration_ids=ids,wrapper_template_id=HOST_PREFAB_ID,
            wrapper_static=bool(host.get('unit',{}).get('is_static',True)),
            wrapper_collision=bool(c.get('is_active',False)),wrapper_climb=bool(c.get('penetrable',False)),
            wrapper_enable_out_of_range_run=False,
            wrapper_out_of_range_display_mode=int(host.get('display',{}).get('display_type',0)),
            scale=vector(host,'scale'),color=None)
        parent = edit_asset_fields(parent, True, app, host=host)
        assets.append(w.len_field(1, _prefab_asset(parent) if prefab else parent))
        decs.extend(decorations)
        mapping.append({'source_id':host['entity_id'],'gia_id':parent_id,'kind':'host'})
    reserved={w.first_varint(fields_of(w.parse_fields(f.value),1),4) for f in env_assets}
    allocated={x['gia_id'] for x in mapping}
    if reserved & allocated:
        raise ValueError('Environment ID collides with generated IDs')
    rest=[f for f in root if f.number not in (1,2,3)]
    resolved_source_name = source_name or ('generated\\'+Path(output).name)
    rest.append(w.len_field(3, resolved_source_name.encode('utf-8')))
    payload=w.rebuild_message(assets+env_assets+decs+rest)
    blob=struct.pack('>5I',len(payload)+20,1,0x326,3,len(payload))+payload+bytes(footer)
    output=Path(output)
    if output.exists() and not overwrite:raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(blob)
    if not quiet:
        print(json.dumps({'hosts':len(assets),'decorations':len(decs),'environments':len(env_assets),
                          'sha256':hashlib.sha256(blob).hexdigest(),'bytes':len(blob)},ensure_ascii=False))
    return mapping

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--request',required=True,type=Path);ap.add_argument('--out',required=True,type=Path)
    ap.add_argument('--environment-source',type=Path);ap.add_argument('--environment-reference',type=Path)
    ap.add_argument('--baseline-report',type=Path)
    args=ap.parse_args()
    sys.path.insert(0, str(ROOT.parent))
    from output_paths import validate_outputs
    validate_outputs([args.request, args.environment_source, args.environment_reference, args.baseline_report],
                     [(args.out, ('.gia',))])
    build(json.loads(args.request.read_bytes()),args.out,env_source=args.environment_source,
          reference=args.environment_reference,baseline_report=args.baseline_report)

if __name__=='__main__':main()
