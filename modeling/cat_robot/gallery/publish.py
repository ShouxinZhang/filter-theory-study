"""Install the garden studio on the local 3D gallery using the existing Cycles PNGs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory, NamedTemporaryFile

HERE = Path(__file__).resolve().parent
MODEL = HERE.parent
WEB = MODEL.parents[1] / '.agents/assets/3d-viz'
SLUG = 'garden-studio'
ASSET = 'scenes.' + SLUG
VIEWS = [('exterior','房屋外景','garden-house-exterior'),
         ('interior','室内原景','garden-studio'),
         ('terrace','露台近景','garden-ground-overview')]


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def install(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and digest(target) == digest(source):
        return
    with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        tmp = Path(temp.name)
    try:
        shutil.copy2(source,tmp)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


def save(path, data):
    with NamedTemporaryFile(mode='w', dir=path.parent, encoding='utf-8', delete=False) as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write('\n')
    os.chmod(f.name,0o644)
    os.replace(f.name,path)


def stats_for(path):
    with path.open('rb') as f:
        magic,version,length,size,kind=struct.unpack('<4sIII4s',f.read(20))
        if (magic,version,length,kind)!=(b'glTF',2,path.stat().st_size,b'JSON'):
            raise ValueError('Invalid GLB header')
        model=json.loads(f.read(size))
    prims=[p for m in model['meshes'] for p in m['primitives']]
    acc=model['accessors']
    pos=[acc[p['attributes']['POSITION']] for p in prims]
    lo=[min(a['min'][i] for a in pos)*.001 for i in range(3)]
    hi=[max(a['max'][i] for a in pos)*.001 for i in range(3)]
    return dict(bytes=length,meshes=len(model['meshes']),
                triangles=sum(acc[p['indices']]['count']//3 for p in prims),
                bboxMeters=dict(w=hi[0]-lo[0],h=hi[1]-lo[1],d=hi[2]-lo[2],minY=lo[1]))


def publish(web, glb):
    shard_dir=web/'items/scenes'/SLUG
    shard_dir.mkdir(parents=True,exist_ok=True)
    model_path=f'scenes/{SLUG}.glb'
    url=f'./assets/{model_path}?rev={digest(glb)[:16]}'
    stats=stats_for(glb)
    install(glb,web/'assets'/model_path)
    views=[]
    for key,label,stem in VIEWS:
        source=MODEL/'renders'/(stem+'.png')
        rel=f'renders/scenes/{SLUG}/{source.name}'
        install(source,web/rel)
        views.append(dict(id=key,label=label,url=f'./{rel}?rev={digest(source)[:16]}'))
    save(shard_dir/'views.json',views)
    install(HERE/'showcase.js',shard_dir/'showcase.js')
    desc='双山墙陶瓦住宅，玻璃门连接书桌、石露台与花园。可切换三个 Cycles 原始机位，或旋转查看住宅和近庭。'
    presentation=dict(camera=dict(azimuth=159,elevation=17,distanceFactor=.83),
                      studio=dict(exposure=1.05,envIntensity=.9))
    common=dict(id=ASSET,name='花园住宅工作室',category='scenes',subcategory='动态自然场景',
                path=model_path,description=desc,tags=['住宅','花园','露台','室内','Cycles'],
                requiredNodes=['GardenStudio'],animations=[],showcase=views[0]['url'][2:])
    save(shard_dir/'asset.json',dict(common,schema='viz3d.asset/3.0.0',glb=url,
         stats=stats,render=presentation,entries=dict(showcase='./items/scenes/garden-studio/showcase.js',
         playtest=None,composition=None),capabilities=None,pipeline=None))
    manifest=web/'assets/manifest.json'
    data=json.loads(manifest.read_text())
    data['assets'][ASSET]=dict(common,**stats,url=url,presentation=presentation)
    data['totalAssets']=len(data['assets'])
    save(manifest,data)
    subprocess.run(['python3',str(web/'scripts/build_registry.py'),'--sync','--no-hub-sync'],check=True)
    print(ASSET, stats)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--web',type=Path,default=WEB)
    parser.add_argument('--glb',type=Path,help='Previously exported browser model')
    args=parser.parse_args()
    with TemporaryDirectory() as temp:
        glb=args.glb or Path(temp)/'garden-studio.glb'
        if not args.glb:
            subprocess.run(['blender','-b',str(MODEL/'blend/garden-studio.blend'),'--python-exit-code','1',
                            '-P',str(HERE/'export_scene.py'),'--',str(glb)],check=True)
        publish(args.web.resolve(),glb)
