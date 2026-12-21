"""Update a matched GIA using XingGou's lossless wire codec, without Yuanxing.

Requires a baseline GIA and matching scene reference. This prototype retains
unknown fields and environment; it does not create missing object identities.
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'vendor_sources' / 'vendor' / 'format_support'))
from format_core.protobuf import wire as w

def nested(fields, num):
    raw=w.first_bytes(fields,num)
    if raw is None: raise ValueError(f'Missing message field {num}')
    return w.parse_fields(raw)

def typed(fields, num, kind, payload):
    matches=[(i,w.parse_fields(f.value)) for i,f in enumerate(fields)
             if f.number==num and f.wire_type==2 and w.first_varint(w.parse_fields(f.value),1)==kind]
    if len(matches)!=1: raise ValueError(f'Missing or duplicate component {num}/{kind}')
    i,slot=matches[0]
    return i,slot,nested(slot,payload)

def scalar_float(fields, key, default):
    value=w.first_field(fields,key,5)
    return struct.unpack('<f',value.value)[0] if value else default

def update_int(fields,key,value,default=0):
    old=w.first_varint(fields,key)
    if (default if old is None else old)!=int(value):
        w.set_varint(fields,key,int(value));return True
    return False

def update_float(fields,key,value,default=0):
    val=struct.unpack('<f',struct.pack('<f',float(value)))[0]
    if scalar_float(fields,key,default) != val:
        w.set_fixed32(fields,key,val);return True
    return False

def update_vec(transform,num,values,original):
    vec=w.parse_fields(w.first_bytes(transform,num) or b'')
    default = 1 if num == 3 else 0
    changed=False
    for i,axis in enumerate('xyz',1):
        if values[axis] != original[axis]:
            changed |= update_float(vec,i,values[axis],default)
    if changed:w.set_bytes(transform,num,w.rebuild_message(vec))
    return changed

def update_slot(core,container,kind,payload,callback):
    idx,slot,value=typed(core,container,kind,payload)
    changed=callback(value)
    if changed:
        w.set_bytes(slot,payload,w.rebuild_message(value));core[idx]=core[idx].with_value(w.rebuild_message(slot))
    return changed

def update_asset(asset_field, entity, old, is_parent):
    asset=w.parse_fields(asset_field.value)
    wrapper_num,comp_num=(12,6) if is_parent else (21,5)
    wrapper=nested(asset,wrapper_num);core=nested(wrapper,1)
    saved_prefab=w.first_varint(nested(core,2),1) if is_parent else w.first_varint(core,2)
    if saved_prefab!=entity['prefab_id']:raise ValueError('Prefab mismatch for '+entity['name'])
    details=[]
    if entity['scale'] != old['scale'] and min(entity['scale'].values()) <= 0:
        raise ValueError(f"Preserving update requires positive scale: {entity['name']!r}")
    def transform(value):
        changes=[update_vec(value,num,entity[key],old[key]) for num,key in ((1,'position'),(2,'rotation'),(3,'scale'))
                 if entity[key] != old[key]]
        if any(changes):details.append('transform')
        return any(changes)
    if any(entity[key] != old[key] for key in ('position', 'rotation', 'scale')):
        update_slot(core,comp_num,1,11,transform)
    collision=entity.get('collision',{})
    def collider(value):
        c=update_int(value,1,collision.get('is_active',False)) | update_int(value,2,collision.get('penetrable',False))
        if c:details.append('collision')
        return c
    if entity['collision'] != old['collision']:
        update_slot(core,comp_num,5,15,collider)
    app=entity.get('appearance',{})
    old_app=old['appearance']
    enable_color = app['custom_color_enabled'] and not old_app['custom_color_enabled']
    update_opacity = enable_color or app['opacity'] != old_app['opacity']
    if app['custom_color_enabled'] and update_opacity and not 0 <= app['opacity'] <= 100:
        raise ValueError(f"Opacity must be between 0 and 100: {entity['name']!r}")
    def appearance(value):
        change=False
        for field,key in ((1,'custom_color_enabled'),(2,'override_decor_color'),
                          (7,'custom_material_enabled'),(8,'override_decor_material')):
            change |= update_int(value,field,bool(app.get(key,False)))
        if app.get('custom_color_enabled',False):
            for field,key in ((3,'color_argb'),(5,'color_rgb'),(6,'blend_mode')):
                change |= update_int(value,field,app[key])
            if update_opacity:
                change |= update_float(value,4,app['opacity'],100)
        if app.get('custom_material_enabled',False):change |= update_int(value,9,app['fill_material'])
        if change:details.append('appearance')
        return change
    if entity['appearance'] != old['appearance']:
        update_slot(core,comp_num,22,32,appearance)
    if details:
        w.set_bytes(wrapper,1,w.rebuild_message(core));w.set_bytes(asset,wrapper_num,w.rebuild_message(wrapper))
        return asset_field.with_value(w.rebuild_message(asset)),details
    return asset_field,details

def validate_update(doc, reference):
    if doc.get('environments', []) != reference.get('environments', []):
        raise ValueError('Environment changed from the reference snapshot')
    if any(data.get(key) for data in (doc, reference) for key in ('lights', 'terrains')):
        raise ValueError('Independent lights/terrains are not supported')
    objects = doc['entities']
    reference_entities = {e['entity_id']: e for e in reference['entities']}
    object_ids = {e['entity_id'] for e in objects}
    if len(object_ids) != len(objects) or len(reference_entities) != len(reference['entities']):
        raise ValueError('Duplicate entity IDs in preserving request or reference')
    if object_ids != set(reference_entities):
        raise ValueError('Added or removed scene entities are not supported')
    handled = {'position', 'rotation', 'scale', 'appearance', 'collision'}
    for entity in objects:
        old = reference_entities[entity['entity_id']]
        for key in (entity.keys() | old.keys()) - handled:
            if entity.get(key) != old.get(key):
                raise ValueError(f'Unsupported change to {key}: {entity.get("name")}')
        collision = entity.get('collision') or {}
        old_collision = old.get('collision') or {}
        if collision.get('native_collision_preview', False) != old_collision.get('native_collision_preview', False):
            raise ValueError(f'Unsupported collision preview change: {entity.get("name")}')


def build(blob, objects, reference_entities, id_map):
    """Patch the matched assets without changing the baseline IDs or other records."""
    fields = w.parse_fields(blob[20:-4])
    locations = {}
    for index, field in enumerate(fields):
        if field.number not in (1, 2) or field.wire_type != 2:
            continue
        asset = w.parse_fields(field.value)
        is_root = field.number == 1
        if w.first_varint(asset, 5) != (3 if is_root else 28):
            continue
        ident = w.first_varint(nested(asset, 1), 4)
        if ident in locations:
            raise ValueError(f'Duplicate baseline GIA asset ID: {ident}')
        locations[ident] = (index, is_root)

    originals = {entity['entity_id']: entity for entity in reference_entities}
    changed = []
    for entity in objects:
        source_id = entity['entity_id']
        index, is_root = locations[id_map[source_id]]
        fields[index], details = update_asset(fields[index], entity, originals[source_id], is_root)
        if details:
            changed.append((entity['name'], details))

    payload = w.rebuild_message(fields)
    result = struct.pack('>I', len(payload) + 20) + blob[4:16] + struct.pack('>I', len(payload)) + payload + blob[-4:]
    return result, {
        'entities': len(objects), 'changed_entities': len(changed), 'change_sample': changed[:5],
        'source_sha256': hashlib.sha256(blob).hexdigest(), 'output_sha256': hashlib.sha256(result).hexdigest(),
        'exact_match': blob == result, 'bytes': len(result),
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--request',type=Path,required=True);p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--source-gia',type=Path,required=True);p.add_argument('--baseline-report',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from export_gia import main as export_cli
    export_cli(['--request', str(a.request), '--reference', str(a.reference),
                '--source-gia', str(a.source_gia), '--baseline-report', str(a.baseline_report),
                '--out', str(a.out), '--no-overwrite', '--json'])

if __name__=='__main__':main()
