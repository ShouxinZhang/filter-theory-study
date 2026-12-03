"""Verify the isolated surface-wear variant on the exported standalone tyre."""
import argparse
import io
import json
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops


def read_glb(path):
    """Read the two embedded chunks of the pilot's self-contained GLB."""
    data = path.read_bytes()
    if struct.unpack_from('<4sII', data) != (b'glTF', 2, len(data)):
        raise ValueError(f'Invalid GLB header in {path}')
    length, kind = struct.unpack_from('<I4s', data, 12)
    if kind != b'JSON':
        raise ValueError('Expected a JSON chunk')
    doc = json.loads(data[20:20 + length])
    offset = 20 + length
    size, kind = struct.unpack_from('<I4s', data, offset)
    if kind != b'BIN\x00' or offset + 8 + size != len(data):
        raise ValueError('Expected one embedded BIN chunk')
    return doc, memoryview(data)[offset + 8:]


def view_bytes(model, index):
    doc, binary = model
    view = doc['bufferViews'][index]
    if view['buffer'] != 0:
        raise ValueError('Expected an embedded buffer')
    start = view.get('byteOffset', 0)
    return binary[start:start + view['byteLength']]


def accessor_values(model, index):
    doc, _ = model
    accessor = doc['accessors'][index]
    dtype = np.dtype({5121: 'u1', 5123: '<u2', 5125: '<u4', 5126: '<f4'}[accessor['componentType']])
    width = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[accessor['type']]
    view = doc['bufferViews'][accessor['bufferView']]
    return np.ndarray((accessor['count'], width), dtype=dtype,
                      buffer=view_bytes(model, accessor['bufferView']),
                      offset=accessor.get('byteOffset', 0),
                      strides=(view.get('byteStride', dtype.itemsize * width), dtype.itemsize))


def bound_images(model):
    """Decode the images bound to the actual exported materials."""
    doc, _ = model
    channels = {}
    for material in doc['materials']:
        pbr = material['pbrMetallicRoughness']
        maps = {'color': pbr['baseColorTexture'], 'normal': material['normalTexture'],
                'roughness': pbr['metallicRoughnessTexture']}
        for channel, binding in maps.items():
            image_index = doc['textures'][binding['index']]['source']
            image = doc['images'][image_index]
            if image['mimeType'] != 'image/png':
                raise ValueError(f"Unexpected encoding for {image['name']}")
            with Image.open(io.BytesIO(view_bytes(model, image['bufferView']))) as bitmap:
                channels[(material['name'], channel)] = bitmap.convert('RGB')
    return channels


def verify(baseline, variant):
    original, worn = read_glb(baseline), read_glb(variant)
    doc, other = original[0], worn[0]
    for key in ('scene', 'scenes', 'nodes', 'meshes', 'accessors', 'materials', 'textures',
                'images', 'samplers', 'skins', 'animations'):
        if doc.get(key) != other.get(key):
            raise ValueError(f'Changed GLB structure: {key}')
    for index in range(len(doc['accessors'])):
        if not np.array_equal(accessor_values(original, index), accessor_values(worn, index)):
            raise ValueError(f'Geometry differs in accessor {index}')
    images = bound_images(original)
    worn_images = bound_images(worn)
    differences = {}
    for (material, channel), image in images.items():
        changed = worn_images[(material, channel)]
        if changed.size != image.size:
            raise ValueError(f'Changed image dimensions for {material}/{channel}')
        difference = ImageChops.difference(image, changed)
        channels = ''.join(name for name, (_, high) in zip('RGB', difference.getextrema()) if high)
        if channels:
            differences[f'{material}/{channel}'] = channels
    return len(doc['accessors']), differences


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('variant', type=Path)
    args = parser.parse_args()
    count, changes = verify(args.baseline, args.variant)
    print(json.dumps({'equalAccessors': count, 'changedTextures': changes}, indent=2))
    # The combined glTF metallic-roughness map carries roughness in green.
    expected = {f'{finish}/{channel}': components
                for finish in ('Recessed_rubber', 'Scuffed_tread')
                for channel, components in (('color', 'RGB'), ('normal', 'RGB'), ('roughness', 'G'))}
    if changes != expected:
        parser.exit(1, f'Unexpected changed PBR channels. Expected {expected}\n')


if __name__ == '__main__':
    main()
