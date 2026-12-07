"""Install the Qingshuang sword into the local 3D gallery.
Run from the repository root with python3 -m modeling.qingshuang_sword.publish.
"""
import argparse
import fcntl
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from modeling.cat_robot.gallery.publish import digest, install, save
from modeling.zidian_sword.publish import metrics

HERE = Path(__file__).resolve().parent
WEB = HERE.parents[1] / '.agents/assets/3d-viz'
SLUG = 'qingshuang_sword'
ASSET = 'menghuan.' + SLUG


def publish(web, build):
    shard = web / 'items' / 'menghuan' / SLUG
    model_path = f'menghuan/{SLUG}.glb'
    cover_path = f'renders/menghuan/{SLUG}.jpg'
    model = build / f'{SLUG}.glb'
    # The export bakes all model, ancestor and modifier transforms into vertices.
    stats = metrics(model)
    glb_url = f'./assets/{model_path}?rev={digest(model)[:12]}'
    presentation = dict(camera=dict(azimuth=4, elevation=1, distanceFactor=1.01),
                        studio=dict(bg=0x182535, exposure=1.0, envIntensity=1.03))
    common = dict(id=ASSET, name='青霜剑', category='menghuan', subcategory='兵器',
                  path=model_path, requiredNodes=['QingshuangSword'], animations=[],
                  showcase=cover_path, sourceRecipe=f'modeling/recipes/{ASSET}.json',
                  description='冰蓝晶刃上刻有六瓣雪花，青玉云纹拱起中央蓝晶，白色飘带系于柄侧。冰白霜光沿刃面流转，雪花依次点亮。',
                  tags=['青霜剑', '长剑', '冰晶', '雪花', '青玉', '霜光'])
    media = [(model, web/'assets'/model_path), (build/'fx.json', shard/'fx.json'),
             (HERE/'frost.mp4', shard/'frost.mp4'), (HERE/'showcase.js', shard/'showcase.js'),
             (HERE/'cover.jpg', web/cover_path)]
    for source, _ in media:
        if not source.is_file():
            raise FileNotFoundError(source)
    # Serialize writes with the other sword publisher; reload the manifest after
    # installing media to preserve additions made while Blender was exporting.
    with (web/'assets/.zidian-publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for source, target in media:
            install(source, target)
        entries = dict(showcase=f'./items/menghuan/{SLUG}/showcase.js',
                       playtest=None, composition=None)
        save(shard/'asset.json', dict(common, schema='viz3d.asset/3.0.0', glb=glb_url,
                                      stats=stats, render=presentation, entries=entries))
        manifest = web/'assets/manifest.json'
        data = json.loads(manifest.read_text())
        data['assets'][ASSET] = dict(common, **stats, url=glb_url, presentation=presentation)
        data['totalAssets'] = len(data['assets'])
        save(manifest, data)
        subprocess.run(['python3', str(web/'scripts/build_registry.py'),
                        '--sync', '--no-hub-sync'], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--web', type=Path, default=WEB)
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        subprocess.run(['blender', '-b', str(HERE/'Qingshuang.blend'), '--python-exit-code', '1',
                        '-P', str(HERE/'export_scene.py'), '--', temp], check=True)
        publish(args.web.resolve(), Path(temp))
