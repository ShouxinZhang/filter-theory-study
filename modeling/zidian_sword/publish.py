"""Publish the editable Zidian model, its two animation paths, and the Cycles film.
Run from the repository root with python3 -m modeling.zidian_sword.publish.
"""
import argparse
import fcntl
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from modeling.cat_robot.gallery.publish import digest, install, save

HERE = Path(__file__).resolve().parent
WEB = HERE.parents[1] / '.agents/assets/3d-viz'
ASSET = 'menghuan.zidian_sword'


def metrics(glb):
    with glb.open('rb') as stream:
        magic, version, length, chunk_size, kind = struct.unpack('<4sIII4s', stream.read(20))
        if (magic, version, length, kind) != (b'glTF', 2, glb.stat().st_size, b'JSON'):
            raise ValueError('Invalid GLB')
        document = json.loads(stream.read(chunk_size))
    # The exporter bakes every vertex into the same coordinate frame.
    if any(any(k in n for k in ('matrix','translation','rotation','scale')) for n in document['nodes']):
        raise ValueError('Bounds require a common baked coordinate frame')
    primitives = [p for m in document['meshes'] for p in m['primitives']]
    accessors = document['accessors']
    bounds = [accessors[p['attributes']['POSITION']] for p in primitives]
    low = [min(a['min'][i] for a in bounds) for i in range(3)]
    size = [round(max(a['max'][i] for a in bounds)-low[i], 6) for i in range(3)]
    return dict(bytes=length, meshes=len(document['meshes']),
                triangles=sum(accessors[p['indices']]['count']//3 for p in primitives),
                bboxMeters=dict(zip(('w','h','d','minY'),[*size,round(low[1],6)])))


def publish(web, build):
    model = build/'zidian_sword.glb'
    shard = web/'items/menghuan/zidian_sword'
    model_path = 'menghuan/zidian_sword.glb'
    cover_path = 'renders/menghuan/zidian_sword.jpg'
    stats = metrics(model)
    glb_url = f'./assets/{model_path}?rev={digest(model)[:12]}'
    camera = dict(camera=dict(azimuth=5,elevation=1,distanceFactor=1.04),
                  studio=dict(bg=0x261F35,exposure=1.04,envIntensity=1.18))
    recipe = f'modeling/recipes/{ASSET}.json'
    common = dict(id=ASSET, name='紫电剑', category='menghuan', subcategory='兵器',
                  path=model_path, requiredNodes=['ZidianSword'], animations=[],
                  showcase=cover_path,
                  description='紫晶剑脊与鎏金云纹剑格。两条紫光沿剑身回旋，每四秒触发十四次分叉放电。可拖动查看背面，或切换 Cycles 渲染影片。',
                  tags=['紫电剑','长剑','紫晶','流光','闪电','时序放电'],sourceRecipe=recipe)
    manifest = web/'assets/manifest.json'
    with (web/'assets/.zidian-publish.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        for source,dest in [(model,web/'assets'/model_path),(build/'fx.json',shard/'fx.json'),
                            (HERE/'Zidian-storm.mp4',shard/'storm.mp4'),(HERE/'showcase.js',shard/'showcase.js'),
                            (HERE/'cover.jpg',web/cover_path)]:
            install(source,dest)
        save(shard/'asset.json',dict(common,schema='viz3d.asset/3.0.0',glb=glb_url,stats=stats,
             render=camera,entries=dict(showcase='./items/menghuan/zidian_sword/showcase.js',
                                        playtest=None,composition=None)))
        data = json.loads(manifest.read_text())
        data['assets'][ASSET]=dict(common,**stats,url=glb_url,presentation=camera)
        data['totalAssets']=len(data['assets'])
        save(manifest,data)
        subprocess.run(['python3',str(web/'scripts/build_registry.py'),'--sync','--no-hub-sync'],check=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--web',type=Path,default=WEB)
    args=parser.parse_args()
    with TemporaryDirectory() as destination:
        subprocess.run(['blender','-b',str(HERE/'Zidian-storm.blend'),'--python-exit-code','1',
                        '-P',str(HERE/'export_scene.py'),'--',destination],check=True)
        publish(args.web.resolve(),Path(destination))
