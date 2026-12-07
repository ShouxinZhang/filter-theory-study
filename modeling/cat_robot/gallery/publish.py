"""Install the garden studio on the local 3D gallery using the existing Cycles PNGs."""
import argparse
import hashlib
from itertools import product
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
    acc = model['accessors']
    corners = []
    triangles = 0
    meshes = 0
    specimens = set()

    def transform(point, node):
        if 'matrix' in node:
            matrix = node['matrix']
            return tuple(sum(matrix[i + 4*j]*v for j,v in enumerate((*point, 1))) for i in range(3))
        x, y, z = [v*k for v,k in zip(point,node.get('scale',(1,1,1)))]
        a, b, c, w = node.get('rotation',(0,0,0,1))
        u, v, t = 2*(b*z-c*y), 2*(c*x-a*z), 2*(a*y-b*x)
        rotated = (x+w*u+b*t-c*v, y+w*v+c*u-a*t, z+w*t+a*v-b*u)
        return tuple(v+d for v,d in zip(rotated,node.get('translation',(0,0,0))))

    def visit(index, parents):
        nonlocal meshes, triangles
        node = model['nodes'][index]
        chain = [node, *parents]
        if 'mesh' in node:
            meshes += 1
            extras = node.get('extras',{})
            if 'gallery_tree_id' in extras:
                specimens.add(extras['gallery_tree_id'])
            for primitive in model['meshes'][node['mesh']]['primitives']:
                pos = acc[primitive['attributes']['POSITION']]
                triangles += (acc[primitive['indices']]['count'] if 'indices' in primitive else pos['count']) // 3
                for corner in product(*zip(pos['min'],pos['max'])):
                    for ancestor in chain:
                        corner = transform(corner,ancestor)
                    corners.append(corner)
        for child in node.get('children',[]):
            visit(child,chain)

    for index in model['scenes'][model.get('scene',0)]['nodes']:
        visit(index,[])
    x, y, z = zip(*corners)
    bbox = dict(w=max(x)-min(x),h=max(y)-min(y),d=max(z)-min(z),minY=min(y))
    return dict(bytes=length,meshes=meshes,triangles=triangles,bboxMeters=bbox), len(specimens)


def publish(web, glb, surroundings):
    shard_dir=web/'items/scenes'/SLUG
    shard_dir.mkdir(parents=True,exist_ok=True)
    revision=digest(glb)[:16]
    model_path=f'scenes/{SLUG}/{revision}/{SLUG}.glb'
    url=f'./assets/{model_path}?rev={revision}'
    stats,tree_count=stats_for(glb)
    install(glb,web/'assets'/model_path)
    views=[]
    for key,label,stem in VIEWS:
        source=MODEL/'renders'/(stem+'.png')
        rel=f'renders/scenes/{SLUG}/{digest(source)[:16]}/{source.name}'
        install(source,web/rel)
        views.append(dict(id=key,label=label,url=f'./{rel}?rev={digest(source)[:16]}'))
    save(shard_dir/'views.json',views)
    install(HERE/'showcase.js',shard_dir/'showcase.js')
    orchard_rev=digest(surroundings)[:16]
    orchard_path=f'assets/scenes/{SLUG}/{orchard_rev}/orchard.glb'
    install(surroundings,web/orchard_path)
    desc='双山墙陶瓦住宅，玻璃门外是石露台、花境和岭南阔叶乔木。三维漫看保留树种的叶片纹理和庭院的 Cycles 日照。'
    presentation=dict(camera=dict(azimuth=160,elevation=12,distanceFactor=.77),
                      surroundings=f'./{orchard_path}?rev={orchard_rev}',
                      studio=dict(exposure=1,envIntensity=.52,bg=0xbacbd2,
                                  hemiSky=0xfff1d8,hemiGround=0x82775a,hemiIntensity=.62,
                                  keyColor=0xffeace,keyIntensity=2.75,keyPos=[9,20,-10.4],
                                  fillIntensity=.22,rimIntensity=.14))
    tree_id='mountain.forest.lingnan_broadleaf_tree'
    composition='./items/scenes/garden-studio/composition.json'
    save(shard_dir/'composition.json',dict(version=1,root=ASSET,nodes=[
        dict(id=ASSET,label='花园住宅工作室',preview=dict(file=f'../../../assets/{model_path}'),
             children=[dict(slot='garden-trees',ref=tree_id,count=tree_count,label='庭院阔叶乔木')] if tree_count else []),
        dict(id=tree_id,label='岭南阔叶乔木',children=[],
             preview=dict(file='../../../assets/mountain/forest/lingnan_broadleaf_tree.glb',node='Tree_LOD0_Foliage'))]))
    common=dict(id=ASSET,name='花园住宅工作室',category='scenes',subcategory='动态自然场景',
                path=model_path,description=desc,tags=['住宅','花园','露台','室内','Cycles'],
                requiredNodes=['GardenStudio'],animations=[],showcase=views[0]['url'][2:])
    save(shard_dir/'asset.json',dict(common,schema='viz3d.asset/3.0.0',glb=url,
         stats=stats,render=presentation,entries=dict(showcase='./items/scenes/garden-studio/showcase.js?rev='+digest(HERE/'showcase.js')[:16],
         playtest=None,composition=composition),capabilities=None,pipeline=None))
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
    parser.add_argument('--surroundings',type=Path,help='Previously baked distant orchard GLB')
    args=parser.parse_args()
    with TemporaryDirectory() as temp:
        glb=args.glb or Path(temp)/'garden-studio.glb'
        if not args.glb:
            subprocess.run(['blender','-b',str(MODEL/'blend/garden-studio.blend'),'--python-exit-code','1',
                            '-P',str(HERE/'export_scene.py'),'--',str(glb)],check=True)
        orchard=args.surroundings or Path(temp)/'orchard.glb'
        if not args.surroundings:
            source=args.web/'assets/mountain/forest/lingnan_broadleaf_tree.glb'
            subprocess.run(['blender','-b',str(MODEL/'blend/garden-studio.blend'),'--python-exit-code','1',
                            '-P',str(HERE/'render_backdrop.py'),'--',str(source.resolve()),str(orchard)],check=True)
        publish(args.web.resolve(),glb,orchard)
