"""Build an animated volumetric popcorn bloom. Run Blender -b -P burst.py -- output_directory."""
import json
import math
import random
import struct
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

TAU = math.tau
rng = random.Random(7141)
out = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
out.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24
scene.frame_start = 0
scene.frame_end = 36
bpy.context.preferences.filepaths.save_version = 0

def material(name, color, rough=.42, metallic=0.0, glow=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = (*color, 1)
    bs = m.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value = (*color, 1)
    bs.inputs['Roughness'].default_value = rough
    bs.inputs['Metallic'].default_value = metallic
    if glow:
        bs.inputs['Emission Color'].default_value = (*color, 1)
        bs.inputs['Emission Strength'].default_value = glow
    return m

cream = material('Ivory starch with toasted folds', (.98,.80,.44), .58)
vcol = cream.node_tree.nodes.new('ShaderNodeVertexColor')
vcol.layer_name = 'Toast'
cream.node_tree.links.new(vcol.outputs['Color'], cream.node_tree.nodes.get('Principled BSDF').inputs['Base Color'])
amber = material('Caramel kernel skin', (.95,.31,.013), .26)
gold = material('Butter yellow flint', (1,.64,.024), .32)
ivory = material('Inner shell pith', (1,.82,.32), .56)
seam = material('Chestnut shell breaks', (.32,.083,.018), .40)
green = material('Split lime bract', (.38,.67,.044), .47)
mint = material('Pale leaf vein', (.69,.83,.10), .46)
pollen = material('Pollen glints', (1,.74,.10), .33, glow=.23)
warmdust = material('Honeyed ground vapour', (.87,.55,.22), .7)
paledust = material('Cream ground vapour', (.97,.77,.42), .7)

def new_mesh(name, pts, faces, mats, slots=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(pts, [], faces)
    me.update()
    for m in mats: me.materials.append(m)
    if slots is not None: me.polygons.foreach_set('material_index', slots)
    me.polygons.foreach_set('use_smooth', np.ones(len(me.polygons), dtype=bool))
    return me

def obj(name, data=None, parent=None):
    o = bpy.data.objects.new(name, data)
    scene.collection.objects.link(o)
    if parent: o.parent = parent
    if data is None: o.empty_display_size = .09
    return o

root = obj('BurstRoot')
def family(name): return obj(name, parent=root)
flower = family('Burst_FlowerCrown')
core = family('Burst_ShellCup')
scatter = family('Burst_TumblingFlakes')
rings = family('Burst_RippleBands')
dust = family('Burst_GroundPuffs')
accents = family('Burst_PollenStars')
seeds = family('Burst_LittlePops')

def mix_min(a, b, k):
    h = np.maximum(k-np.abs(a-b), 0.0)/k
    return np.minimum(a,b) - .25*k*h*h

def popcorn_mesh(label, seed):
    """Extract a smooth union of a folded popped starch body and five asymmetric lobes."""
    rr = random.Random(seed)
    step = .081
    ax = np.arange(-1.48, 1.51, step)
    xx, yy, zz = np.meshgrid(ax, ax, ax, indexing='ij')
    phase = rr.uniform(-2.7,2.7)
    lobes = [((.05,.03,-.07),(.72,.57,.59))]
    for i in range(5):
        a = TAU*i/5 + phase + rr.uniform(-.23,.23)
        r = rr.uniform(.43,.66)
        cz = rr.uniform(-.32,.26)
        lobes.append(((r*math.cos(a),r*math.sin(a),cz),
                      (rr.uniform(.32,.56),rr.uniform(.34,.52),rr.uniform(.39,.65))))
    lobes.append(((rr.uniform(-.19,.19),rr.uniform(-.20,.20),.46),(.40,.43,.43)))
    def distances(x,y,z):
        return np.stack([(np.sqrt(((x-c[0])/rad[0])**2 + ((y-c[1])/rad[1])**2 + ((z-c[2])/rad[2])**2)-1)*min(rad)
                         for c,rad in lobes])
    ds = distances(xx,yy,zz)
    f = ds[0].copy()
    for d in ds[1:]: f=mix_min(f,d,.115)
    f += .030*(np.sin(xx*11+phase)*np.cos(zz*9-yy*4)+np.sin(yy*8+zz*5))
    corners=[(i,j,k) for i in (0,1) for j in (0,1) for k in (0,1)]
    n = len(ax)-1
    corner_f=np.stack([f[i:i+n,j:j+n,k:k+n] for i,j,k in corners])
    active=(corner_f.min(axis=0)<0) & (corner_f.max(axis=0)>=0)
    ix=np.argwhere(active)
    cell_id=np.full((n,n,n),-1,np.int32)
    cell_id[tuple(ix.T)] = np.arange(len(ix))
    vertex=np.zeros((len(ix),3));count=np.zeros(len(ix))
    for i,c in enumerate(corners):
        for j,b in enumerate(corners[i+1:],i+1):
            if sum(abs(c[l]-b[l]) for l in range(3))!=1:continue
            d0=corner_f[(i,)+tuple(ix.T)];d1=corner_f[(j,)+tuple(ix.T)]
            valid=(d0<0)!=(d1<0)
            t=d0[valid]/(d0[valid]-d1[valid])
            vertex[valid]+=np.array(c)+(np.array(b)-np.array(c))*t[:,None]
            count[valid]+=1
    vertex=(ix+vertex/count[:,None])*step+ax[0]
    quads=[]
    for dim in range(3):
        a1=(dim+1)%3;a2=(dim+2)%3
        sl=[slice(0,-1)]*3;ns=[slice(0,-1)]*3;ns[dim]=slice(1,None)
        crossing=(f[tuple(sl)]<0)!=(f[tuple(ns)]<0)
        ci=np.argwhere(crossing)
        e1=np.eye(3,dtype=int)[a1];e2=np.eye(3,dtype=int)[a2]
        face=np.column_stack([cell_id[tuple((ci-delta).T)] for delta in (e1+e2,e2,np.zeros(3,int),e1)])
        inward=f[tuple(ci.T)]>=0
        face[inward]=face[inward][:,::-1]
        if (face<0).any(): raise RuntimeError('Open popcorn surface')
        quads.extend(face.tolist())
    # A popped seed retains fragments of chestnut hull tucked into its splits.
    # Place the scars by surface direction so they remain visible on differently sized lobes.
    x,y,z=vertex.T
    az=np.arctan2(y,x);lat=np.arctan2(z,np.sqrt(x*x+y*y))
    scar=np.zeros(len(vertex))
    for direction,height in ((phase-.3,-.15),(phase+2.13,.38),(phase-2.18,-.43)):
        da=(az-direction+math.pi)%TAU-math.pi
        dv=lat-height+.25*da+.05*np.sin(da*14)
        q=(da/.43)**2+(dv/.165)**2
        scar=np.maximum(scar,np.exp(-q*1.15))
    near=np.sort(distances(x,y,z),axis=0)
    crease=np.exp(-((near[1]-near[0])/.112)**2)
    fine=.5+.5*np.sin(x*14+phase)*np.sin(y*17-z*8)
    vertex*= (1-.068*scar+.013*fine)[:,None]
    me=new_mesh(label,vertex.tolist(),quads,[cream])
    toast=np.clip(.74*crease*(.6+.4*fine)+.065*(1-np.clip((z+.6)/1.3,0,1)),0,1)
    base=np.array([1.0,.89,.59])
    color=base+(np.array([.66,.33,.085])-base)*toast[:,None]
    membrane=np.clip((scar-.25)*1.8,0,1)
    color+=(np.array([.32,.115,.025])-color)*membrane[:,None]
    ca=me.color_attributes.new(name='Toast',type='FLOAT_COLOR',domain='POINT')
    ca.data.foreach_set('color',np.column_stack((color,np.ones(len(vertex)))).astype('f').ravel())
    return me

pops=[popcorn_mesh('Sculpted starch '+str(i+1),s) for i,s in enumerate((19,81,56,108))]
def petal_mesh(label, flake=False):
    pts=[];faces=[];mids=[];across=7;along=9
    for layer in (0,1):
        for j in range(along):
            t=j/(along-1)
            w=(.08+.31*math.sin(math.pi*t)**.69)*(1-.60*t)
            for i in range(across):
                u=2*i/(across-1)-1
                x=t*.83+.12*math.sin(math.pi*t)
                y=u*w+.10*t*t
                z=.15*math.sin(math.pi*t)+.44*t*t+.095*u*u*math.sin(math.pi*t)
                z+=.042*(max(0,t-.75)/.25)*(math.sin(i*2.7)+.5)
                pts.append((x,y,z+layer*.035*(1-.60*t)))
    span=across*along
    for layer in (0,1):
        off=layer*span
        for j in range(along-1):
            for i in range(across-1):
                a=off+j*across+i;q=(a,a+across,a+across+1,a+1)
                faces.append(q if layer else q[::-1]);mids.append((2 if (i in (2,3) and j<6) else 1) if layer else 0)
    boundary=list(range(across))+[j*across+across-1 for j in range(1,along)]+list(range(span-2,span-across-1,-1))+[j*across for j in range(along-2,0,-1)]
    for a,b in zip(boundary,boundary[1:]+boundary[:1]):
        faces.append((a,b,b+span,a+span));mids.append(3)
    return new_mesh(label,pts,faces,[green,mint,ivory,green] if flake else [amber,gold,ivory,seam],mids)
shell=petal_mesh('Serrated caramel husk')
leaf=petal_mesh('Lime paper bract',True)

def ring_mesh(label,shift):
    pts=[];faces=[]
    for i in range(73):
        a=shift+TAU*i/72*.87
        e=.055+math.sin(math.pi*i/72)**.58
        r=1+.029*math.sin(6*a+2*shift)+.018*math.sin(11*a)
        for j in range(8):
            b=TAU*j/8
            pts.append(((r+.032*e*math.cos(b))*math.cos(a),(r+.032*e*math.cos(b))*math.sin(a),.024+.012*math.sin(5*a)+.019*e*math.sin(b)))
    for i in range(72):
        for j in range(8):faces.append((8*i+j,8*(i+1)+j,8*(i+1)+(j+1)%8,8*i+(j+1)%8))
    return new_mesh(label,pts,faces,[pollen if not shift else warmdust])

def star_mesh():
    pts=[(0,0,-.17),(0,0,.17)]
    for i in range(8):
        a=TAU*i/8;r=1 if i%2==0 else .26
        pts.append((r*math.cos(a),r*math.sin(a),0))
    return new_mesh('Sugar glint facets',pts,[(z,2+i,2+(i+1)%8) if z else (z,2+(i+1)%8,2+i) for z in (0,1) for i in range(8)],[pollen])
star=star_mesh()

# Store the peak default transforms independently of the one-shot action.
animated=[]
def motion(o, keys):
    for frame, pos, rot, scale in keys:
        o.location=pos;o.rotation_euler=rot;o.scale=scale
        for path in ('location','rotation_euler','scale'):o.keyframe_insert(data_path=path,frame=frame)
    animated.append(o)

def pop_cloud(name,parent,mes,pos,size,start,middle,end,turn,late=False):
    o=obj(name,mes,parent); x,y,z=pos
    rot=(rng.uniform(-.7,.7),rng.uniform(-.7,.7),rng.uniform(-math.pi,math.pi))
    sx,sy,sz=size
    s=lambda f:(sx*f,sy*f,sz*f)
    lift=.19 if parent==flower else .36
    motion(o,[(0,(x*.18,y*.18,.13),rot,s(.001)),(start,(x*.20,y*.20,.15),rot,s(.002)),
              (middle,(x,y,z),rot,s(1)),(max(middle+4,end-8),(x*1.14,y*1.14,z+lift),(rot[0]+turn*.33,rot[1]+turn*.28,rot[2]),s(.78)),
              (end,(x*1.29,y*1.29,z+lift*1.65),(rot[0]+turn,rot[1]+turn*.5,rot[2]),s(.001)),
              (36,(x*1.29,y*1.29,z+lift*1.65),(rot[0]+turn,rot[1]+turn*.5,rot[2]),s(.001))])
    return o

# A crown of distinct overlapping kernels: ochre broken cup below, ivory mantle above.
for i in range(7):
    a=TAU*i/7+.14; r=.84+(.15 if i in (1,4) else -.10)
    o=pop_cloud('Crown_Petal_%02d'%i,flower,pops[i%4],(r*math.cos(a),r*math.sin(a),.83+.15*math.sin(a*2)),
                (.55,.52,.6),2+(i%3),9+(i%3),28+(i%4),rng.uniform(-.7,.7))
for i,(x,y,z,s) in enumerate(((-.18,.05,1.40,.66),(.31,.26,1.66,.43),(-.34,.25,1.84,.35),(.13,-.43,1.23,.47))):
    pop_cloud('Crown_Heart_%02d'%i,flower,pops[(i+2)%4],(x,y,z),(s,s*.87,s*1.02),1+i%3,10+i%2,30+i,.45+i*.12)
for i in range(7):
    a=TAU*i/7+.29;rot=(0,-.12+rng.uniform(-.12,.12),a)
    o=obj('Cracked_Cup_%02d'%i,shell,core)
    base=(.11*math.cos(a),.11*math.sin(a),.13)
    folded=(0,-1.28,a)
    motion(o,[(0,base,folded,(.26,.37,.28)),(3,base,folded,(.62,.68,.62)),(8,base,rot,(1.02,.99,.96)),
              (14,base,rot,(1.03,.99,.96)),(26,base,(0,.02,a),(.002,.002,.002)),(36,base,rot,(.001,)*3)])
for i in range(15):
    a=TAU*i/15+.2+rng.uniform(-.12,.12);r=rng.uniform(1.08,1.68);z=rng.uniform(.6,1.80)
    scale=rng.uniform(.106,.25)
    pop_cloud('Little_Pop_%02d'%i,seeds,pops[(i+1)%4],(r*math.cos(a),r*math.sin(a),z),
              (scale,scale*.83,scale*1.09),3+i%4,10+i%5,29+i%7,1.2+i*.15)
for i in range(13):
    a=TAU*i/13-.21;r=rng.uniform(.84,1.55);z=rng.uniform(.36,1.62);s=rng.uniform(.28,.54)
    o=obj('Flying_Bract_%02d'%i,leaf if i%3==0 else shell,scatter)
    start=(.20*math.cos(a),.20*math.sin(a),.36)
    peak=(r*math.cos(a),r*math.sin(a),z);hit=((r+.45)*math.cos(a),(r+.45)*math.sin(a),.15)
    motion(o,[(0,start,(0,-.7,a),(.001,)*3),(4+i%3,start,(0,-.7,a),(.002,)*3),
              (10+i%4,peak,(.34,-.53+i%3*.28,a),(s,s,s)),(22+i%3,hit,(.05,-.12,a+.6),(s*.64,)*3),
              (25+i%3,(hit[0]*1.02,hit[1]*1.02,.23),(.17,.1,a+.8),(s*.57,)*3),(34,hit,(0,0,a+.9),(.001,)*3)])
for i in range(2):
    o=obj('Ground_Wave_%02d'%i,ring_mesh('Handcut ripple '+str(i),i*2.),rings)
    rot=(0,0,i*2.12)
    motion(o,[(0,(0,0,.01),rot,(.001,)*3),(4+i*2,(0,0,.015+i*.013),rot,(.04,.04,.1)),
              (10+i*2,(0,0,.016+i*.013),rot,(1.43-i*.25,1.43-i*.25,1.)),
              (18+i*3,(0,0,.016+i*.014),rot,(1.77-i*.24,1.77-i*.24,.55)),
              (27+i*2,(0,0,-.09),rot,(1.88,1.88,.02)),(36,(0,0,-.09),rot,(.001,)*3)])
for i in range(12):
    a=TAU*i/12+.33;r=.97+.16*math.cos(3*a)
    o=obj('Butter_Dust_%02d'%i,pops[i%4],dust)
    # Replace shared surface by a honey-colored matte dust material on this instance.
    o.material_slots[0].link='OBJECT';o.material_slots[0].material=paledust if i%3 else warmdust
    rot=(.10,.03,a);size=(.32,.17,.145)
    pos=(r*math.cos(a),r*math.sin(a),.13)
    motion(o,[(0,(0,0,.07),rot,(.001,)*3),(5+i%3,(pos[0]*.4,pos[1]*.4,.08),rot,(.002,)*3),
              (11+i%2,pos,rot,size),(22,(pos[0]*1.43,pos[1]*1.43,.22),rot,(.27,.14,.12)),
              (33+i%3,(pos[0]*1.53,pos[1]*1.53,.25),rot,(.001,)*3)])
for i in range(9):
    a=TAU*i/9+.37;r=1.36+rng.uniform(-.1,.32);z=rng.uniform(.70,1.68)
    o=obj('Pollen_Flash_%02d'%i,star,accents)
    rot=(1.14,.26,a);s=rng.uniform(.055,.13);pos=(r*math.cos(a),r*math.sin(a),z)
    motion(o,[(0,pos,rot,(.001,)*3),(6+i%4,pos,rot,(.001,)*3),(10+i%4,pos,rot,(s,s*1.5,s)),
              (18+i%5,pos,(1.14,.26,a+.6),(.001,)*3)])
# Each rigid piece has a local action. Identically named tracks export as one synchronized GLB clip.
for ob in animated:
    ad=ob.animation_data;act=ad.action;slot=ad.action_slot
    act.name='Pop / '+ob.name
    for layer in act.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    for key in fc.keyframe_points:
                        key.interpolation='BEZIER'
                        key.handle_left_type='AUTO_CLAMPED';key.handle_right_type='AUTO_CLAMPED'
    ad.action=None
    tr=ad.nla_tracks.new();tr.name='Pop'
    strip=tr.strips.new('Pop',0,act);strip.action_slot=slot
    strip.extrapolation='HOLD'
scene.frame_set(10)
bpy.context.view_layer.update()
root['assetLabel']='Butterburst · 奶油爆米花'
root['peakFrame']=10
root['frameRate']=24
bpy.ops.wm.save_as_mainfile(filepath=str(out/'popcorn_burst.blend'),compress=True)
# Snapshot local Blender matrices for an explicit glTF peak rest pose.
peak={}
for ob in animated:
    loc,quat,scale=ob.matrix_basis.decompose()
    peak[ob.name]={'translation':[loc.x,loc.z,-loc.y],
                   'rotation':[quat.x,quat.z,-quat.y,quat.w],
                   'scale':[scale.x,scale.z,scale.y]}
target=out/'popcorn_burst.glb'
bpy.ops.export_scene.gltf(filepath=str(target),export_format='GLB',export_animations=True,
    export_animation_mode='NLA_TRACKS',export_force_sampling=True,export_frame_range=True,export_extras=True)
raw=target.read_bytes();n=struct.unpack_from('<I',raw,12)[0];j=json.loads(raw[20:20+n])
assert [a['name'] for a in j['animations']]==['Pop'],[a['name'] for a in j['animations']]
seen=set()
for node in j['nodes']:
    if node['name'] in peak:
        node.pop('matrix',None);node.update(peak[node['name']]);seen.add(node['name'])
assert seen==set(peak)
head=json.dumps(j,ensure_ascii=False,separators=(',',':')).encode();head+=b' '*(-len(head)%4)
tail=raw[20+n:];target.write_bytes(b'glTF'+struct.pack('<IIII',2,20+len(head)+len(tail),len(head),0x4E4F534A)+head+tail)
families=[
 ('flower','奶油花冠',flower,[('flower-veined','皱褶爆花 · 扁瓣','Crown_Petal_00'),('flower-curled','皱褶爆花 · 卷瓣','Crown_Petal_01'),('flower-ridged','皱褶爆花 · 斜冠','Crown_Petal_02'),('flower-wide','皱褶爆花 · 阔瓣','Crown_Petal_03')]),
 ('cup','金黄裂壳芯',core,[('cup-shell','破开的籽壳瓣','Cracked_Cup_00')]),
 ('flakes','翻飞薄壳与叶屑',scatter,[('greenflake','青绿苞叶屑','Flying_Bract_00'),('goldflake','焦糖壳屑','Flying_Bract_01')]),
 ('rings','双层地面扩散环',rings,[('goldwave','奶油亮环','Ground_Wave_00'),('dustwave','蜜色尘环','Ground_Wave_01')]),
 ('dust','低掠尘团',dust,[('dustpuff','带暖色的尘团','Butter_Dust_00')]),
 ('stars','金黄闪花',accents,[('glint','四瓣糖晶','Pollen_Flash_00')]),
 ('satellites','外散爆米花粒',seeds,[('littlepuff','微型爆花','Little_Pop_00')])]
def rec(key,title,obname):
    return {'id':key,'label':title,'preview':{'file':'popcorn_burst.glb','node':obname}}
nodes=[rec('burst','爆米花绽放',root.name)]
nodes[0]['children']=[]
for key,title,group,children in families:
    id='burst-'+key
    nodes[0]['children'].append({'slot':key,'label':title,'ref':id})
    n=rec(id,title,group.name);n['children']=[];nodes.append(n)
    for small,caption,obname in children:
        cid='burst-'+small
        n['children'].append({'slot':small,'label':caption,'ref':cid})
        nodes.append(rec(cid,caption,obname))
(out/'composition.json').write_text(json.dumps({'version':1,'root':'burst','nodes':nodes},ensure_ascii=False,indent=2)+'\n')
print('POPCORN EXPORTED',len(j['meshes']),len(j['nodes']),'bytes',target.stat().st_size)
