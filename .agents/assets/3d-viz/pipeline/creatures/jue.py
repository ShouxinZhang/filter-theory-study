"""Convert Jue's supplied PMX mesh, weights and expressions to a local flight study."""
import argparse
import io
import json
import math
import runpy
import struct
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
BASIS = np.array([[0., 0., -1.], [0., 1., 0.], [-1., 0., 0.]])
CLIPS = dict(Grounded=4.8, Lift=1.6, Hover=4., Glide=3.0, Climb=3.2, Descend=3.8, Alight=1.8)

class GLB:
    def __init__(self):
        self.data = bytearray()
        self.j = {k: [] for k in ('nodes','meshes','skins','animations','materials','textures','images','bufferViews','accessors')}
        self.j.update(asset=dict(version='2.0',generator='Jue PMX flight study',copyright='鸣潮 / 白泽'),scene=0,scenes=[dict(nodes=[0])])
    def view(self,data):
        self.data.extend(bytes(-len(self.data)%4))
        i=len(self.j['bufferViews'])
        raw=bytes(data)
        self.j['bufferViews'].append(dict(buffer=0,byteOffset=len(self.data),byteLength=len(raw)))
        self.data.extend(raw)
        return i
    def acc(self,a,dtype='<f4',shape='VEC3',sparse=False):
        a=np.ascontiguousarray(a,dtype=dtype)
        ct={'<f4':5126,'<u2':5123,'<u4':5125}[dtype]
        d=dict(componentType=ct,count=len(a),type=shape)
        if shape in ('VEC3','SCALAR'):
            d.update(min=a.reshape(len(a),-1).min(axis=0).tolist(), max=a.reshape(len(a),-1).max(axis=0).tolist())
        if sparse:
            ix=np.flatnonzero(np.any(a!=0,axis=1))
            if len(ix):
                d['sparse']=dict(count=len(ix),indices=dict(bufferView=self.view(ix.astype('<u2')),componentType=5123),values=dict(bufferView=self.view(a[ix])))
        else:d['bufferView']=self.view(a)
        i=len(self.j['accessors']);self.j['accessors'].append(d);return i
    def save(self,path):
        self.data.extend(bytes(-len(self.data)%4))
        self.j['buffers']=[dict(byteLength=len(self.data))]
        h=json.dumps(self.j,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode();h+=b' '*(-len(h)%4)
        path.write_bytes(struct.pack('<4sIIII',b'glTF',2,28+len(h)+len(self.data),len(h),0x4e4f534a)+h+struct.pack('<II',len(self.data),0x004e4942)+self.data)

def influences(m):
    jj=np.zeros((len(m.vertices),4),dtype='uint16');ww=np.zeros_like(jj,dtype='float32')
    for i,v in enumerate(m.vertices):
        w=v.weight
        weights={0:lambda:[1.],1:lambda:[w.weights[0],1-w.weights[0]],2:lambda:w.weights}[w.type]()
        for k,(n,p) in enumerate(zip(w.bones,weights)):
            if n>=0 and p>0:jj[i,k]=n;ww[i,k]=p
    assert ww.sum(axis=1).min()>.99
    ww/=ww.sum(axis=1,keepdims=True)
    return jj,ww

def expressions(m,coords,joints,weights,scale):
    pos=np.array([b.location for b in m.bones]);targets=[]
    for morph in m.morphs:
        diff=np.zeros_like(coords)
        if type(morph).__name__=='VertexMorph':
            for o in morph.offsets:diff[o.index]=o.offset
        else:
            # Bake the neutral mouth phoneme's original local bone transforms into a
            # morph delta. This preserves the endpoint with ordinary glTF skinning.
            offsets={o.index:o for o in morph.offsets};mats={}
            def world(i):
                if i in mats:return mats[i]
                parent=m.bones[i].parent
                rel=np.eye(4);rel[:3,3]=pos[i]-(pos[parent] if parent>=0 else 0)
                if i in offsets:
                    o=offsets[i];rel[:3,:3]=Rotation.from_quat(o.rotation_offset).as_matrix();rel[:3,3]+=o.location_offset
                mats[i]=(world(parent)@rel if parent>=0 else rel);return mats[i]
            for i in np.unique(joints):
                mat=world(int(i));dr=mat[:3,:3]-np.eye(3);dt=mat[:3,3]-pos[i]
                if np.max(abs(dr))+np.max(abs(dt))<1e-8:continue
                mask=(weights*(joints==i)).sum(axis=1);valid=mask>0
                diff[valid]+=((coords[valid]-pos[i])@dr.T+dt)*mask[valid,None]
        targets.append((diff@BASIS.T)*scale)
    return targets

AXIAL = [16,17,*range(19,42)]
LIMBS = {49:(-1,-8),51:(-1,-33),56:(-1,34),61:(-1,-12),85:(1,-8),87:(1,-33),92:(1,34),97:(1,-12),
         121:(-1,-32),122:(-1,32),123:(-1,-18),126:(1,-32),127:(1,32),128:(1,-18),
         307:(-1,-32),308:(-1,32),309:(-1,-18),311:(1,-32),312:(1,32),313:(1,-18)}
def frame(m,coords,i,phase,flight,pace,lift,static):
    z=coords[i,2]
    angles={}
    # Curve sampled in head-to-tail arc length. The PMX branches in the opposite
    # directions at the waist; rotations are relative to each branch's parent.
    def target(b):
        if b not in AXIAL:return Rotation.identity()
        u=np.clip((coords[b,2]+22.76)/79,0,1)
        gain=.24+.76*np.sin(u*np.pi/2)
        wave=phase-2*np.pi*(1.0+pace*.20)*u
        yaw= ((11+flight*20+pace*4)*np.sin(wave)+flight*6*np.sin(2*wave+.8))*gain + (6+6*flight)*np.sin(np.pi*2*u)
        pitch= ((.4+flight*(9+2*pace))*np.sin(wave+.9))*gain+lift*(1-u)**2+4*flight*np.cos(2*np.pi*u)
        roll= flight*(4+3*pace)*gain*np.sin(wave-.6)
        return Rotation.from_euler('YZX',[yaw,pitch,roll],degrees=True)
    if i in AXIAL:return target(m.bones[i].parent).inv()*target(i)
    if i in LIMBS:
        side,fold=LIMBS[i];w=phase+side*.65+z*.035
        return Rotation.from_euler('ZXY',[flight*(fold+(3+pace*2)*np.sin(w)),side*flight*(3+2*np.cos(w)),0],degrees=True)
    sign=1 if coords[i,0]<0 else -1
    if 162<=i<=175:
        segment=(i-162)%7
        sweep=(37 if segment==0 else 4.4)*(0.60+.4*flight)
        return Rotation.from_euler('YX',[-sign*(sweep+(3 if segment==0 else 1.3)*np.sin(phase-segment*.29)),sign*((6 if segment==0 else 2)*np.sin(phase-segment*.36+.9))],degrees=True)
    if 158<=i<=306:
        p=m.bones[i].parent;depth=0
        while p>=158 and p<=306:depth+=1;p=m.bones[p].parent
        wave=phase-.55*depth-.16*z
        return Rotation.from_euler('ZY',[(1.5+flight*3.5)*np.sin(wave),sign*(1+flight*2)*np.cos(wave+.44)],degrees=True)
    return Rotation.identity()

def animate(g,m):
    coords=np.array([b.location for b in m.bones])
    bones=sorted(set(AXIAL+list(LIMBS)+list(range(158,307))))
    for name,period in CLIPS.items():
        frames=round(period*14)+1;times=np.linspace(0,period,frames)
        ti=g.acc(times,shape='SCALAR');anim=dict(name=name,channels=[],samplers=[])
        tracks={i:[] for i in bones}
        for t in times:
            unit=t/period
            blend=unit*unit*(3-2*unit)
            strength={'Grounded':0,'Lift':blend,'Hover':.80,'Glide':1,'Climb':.95,'Descend':.85,'Alight':1-blend}[name]
            pitch={'Climb':13,'Descend':-10,'Lift':11*np.sin(np.pi*unit),'Alight':-6*np.sin(np.pi*unit)}.get(name,0)
            phase=2*np.pi*unit
            for i in bones:
                tracks[i].append(frame(m,coords,i,phase,strength,float(name=='Glide'),pitch,name=='Grounded').as_quat())
        for i,track in tracks.items():
            qs=np.array(track)
            for k in range(1,len(qs)):
                if np.dot(qs[k-1],qs[k])<0:qs[k]*=-1
            si=len(anim['samplers']);anim['samplers'].append(dict(input=ti,output=g.acc(qs,shape='VEC4'),interpolation='LINEAR'))
            anim['channels'].append(dict(sampler=si,target=dict(node=i+1,path='rotation')))
        g.j['animations'].append(anim)

def export(pmx,out):
    reader=next(Path.home().glob('.config/blender/*/extensions/*/mmd_tools/core/pmx/__init__.py'))
    m=runpy.run_path(str(reader))['load'](str(pmx))
    gl=GLB();g=gl.j
    pos=np.array([v.co for v in m.vertices]);rest=pos@BASIS.T
    scale=16/np.ptp(rest[:,0]);rest*=scale
    offset=np.array([-(rest[:,0].min()+rest[:,0].max())/2,-rest[:,1].min(),0])
    rest+=offset; bones=np.array([b.location for b in m.bones])@BASIS.T*scale+offset
    norm=np.asarray([v.normal for v in m.vertices])@BASIS.T
    uv=np.asarray([v.uv for v in m.vertices]);jj,ww=influences(m)
    targets=expressions(m,pos,jj,ww,scale)
    g['nodes'].append(dict(name='Jue',children=[]))
    for i,b in enumerate(m.bones):
        g['nodes'].append(dict(name=b.name,translation=(bones[i]-(bones[b.parent] if b.parent>=0 else 0)).tolist()))
    for i,b in enumerate(m.bones):
        g['nodes'][b.parent+1].setdefault('children',[]).append(i+1)
    meshnode=len(g['nodes']);g['nodes'].append(dict(name='Jue_Mesh',mesh=0,skin=0));g['nodes'][0]['children'].append(meshnode)
    ib=np.repeat(np.eye(4)[None],len(bones),axis=0);ib[:,3,:3]=-bones
    g['skins'].append(dict(name='Original_PMX_Skin',skeleton=0,joints=list(range(1,1+len(bones))),inverseBindMatrices=gl.acc(ib,shape='MAT4')))
    mesh=dict(name='角',primitives=[],weights=[0.]*len(targets),extras=dict(targetNames=[x.name for x in m.morphs]));g['meshes'].append(mesh)
    faces=np.array(m.faces);end=0
    for i,mat in enumerate(m.materials):
        start=end;end+=mat.vertex_count//3
        ids,idx=np.unique(faces[start:end].ravel(),return_inverse=True)
        primitive=dict(indices=gl.acc(idx.reshape(-1),'<u2','SCALAR'),material=i,
            attributes=dict(POSITION=gl.acc(rest[ids]),NORMAL=gl.acc(norm[ids]),TEXCOORD_0=gl.acc(uv[ids],shape='VEC2'),
                JOINTS_0=gl.acc(jj[ids],'<u2','VEC4'),WEIGHTS_0=gl.acc(ww[ids],shape='VEC4')),
            targets=[dict(POSITION=gl.acc(a[ids],sparse=True)) for a in targets])
        mesh['primitives'].append(primitive)
        file=Path(m.textures[mat.texture].path)
        g['images'].append(dict(name=file.stem,bufferView=gl.view(file.read_bytes()),mimeType='image/png'))
        g['textures'].append(dict(source=i))
        g['materials'].append(dict(name=mat.name,doubleSided=mat.is_double_sided,pbrMetallicRoughness=dict(baseColorTexture=dict(index=i),
            roughnessFactor=.75,metallicFactor=.03)))
    assert end==len(faces)
    animate(gl,m);gl.save(out)
    stats=dict(bones=len(bones),vertices=len(pos),triangles=len(faces),files=[Path(m.textures[x.texture].path).name for x in m.materials],morphs=mesh['extras']['targetNames'],clips=CLIPS,
        weights={'minSum':float(ww.sum(axis=1).min()),'maxSum':float(ww.sum(axis=1).max()),'influencedBones':len(np.unique(jj[ww>0]))},restBounds=[rest.min(axis=0).tolist(),rest.max(axis=0).tolist()])
    out.with_suffix('.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2))
    print(out,out.stat().st_size,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('pmx',type=Path);p.add_argument('out',type=Path);a=p.parse_args();export(a.pmx,a.out)
