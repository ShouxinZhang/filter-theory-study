"""Ji Huan. Rebuild with blender -b -P build_station.py -- <output directory>."""
import bpy, math, random, json, sys
from math import sin,cos,pi,tau
from mathutils import Vector, Matrix
from pathlib import Path
from collections import defaultdict
out=Path(sys.argv[sys.argv.index('--')+1]) if '--' in sys.argv else Path(__file__).parent
out.mkdir(parents=True,exist_ok=True); bpy.ops.wm.read_factory_settings(use_empty=True)
mats={}
def mat(name,h,metal=0,rough=.5,glow=0):
    col=tuple(((int(h[i:i+2],16)/255+.055)/1.055)**2.4 for i in (0,2,4))
    m=bpy.data.materials.new(name);m.diffuse_color=(*col,1);m.use_nodes=True
    bs=m.node_tree.nodes.get('Principled BSDF');bs.inputs['Base Color'].default_value=(*col,1);bs.inputs['Metallic'].default_value=metal;bs.inputs['Roughness'].default_value=rough
    if glow: bs.inputs['Emission Color'].default_value=(*col,1); bs.inputs['Emission Strength'].default_value=glow
    mats[name]=m;return name
iv=mat('Ivory ceramic finish','DDDCD1',.31,.37);iv2=mat('Porcelain bevels','EEEDE3',.28,.29);iv3=mat('Grey service panel','A2AAA9',.5,.42)
black=mat('Carbon composite','252D36',.56,.39); deep=mat('Black silicone','101924',.04,.68); metal=mat('Titanium','5E6974',.78,.30)
silver=mat('Satin aluminium','B9C2C6',.82,.25);gold=mat('Pale anodised gold','B79963',.76,.32);rust=mat('Safety vermilion','C35B34',.25,.39)
golds=[mat('Polyimide foil '+str(i),h,.75,.26+i*.019) for i,h in enumerate(['B58C47','BE8C3F','C59A52','AC8541','CA9D55'])]
blues=[mat('Solar silicon '+str(i),h,.61,.25) for i,h in enumerate(['17355E','1D416F','263D67','20375B','253F70','264978'])]
bus=mat('Photo cell tracery','89A1BE',.78,.32); tint=mat('Sapphire cover glass','253847',.65,.18)
lamp=mat('Ice blue luminous trim','91DCED',.13,.24,1.8); warm=mat('Amber signal','F7A951',.13,.27,1.2)
def v(x):return Vector(x)
class Mesh:
    def __init__(self):self.pts=[];self.fs=[];self.faces_m=[]
    def patch(self,points,faces,m):
        offset=len(self.pts);self.pts.extend([tuple(p) for p in points]);self.fs.extend([tuple(offset+i for i in f) for f in faces]);self.faces_m.extend([m]*len(faces))
    def box(self,pos,size,m,bevel=0):
        x,y,z=pos; a,b,c=[i/2 for i in size];d=min(a*.45,b*.45,c*.45,bevel)
        if d<=0:
            self.patch([(x+i*a,y+j*b,z+k*c) for k in(-1,1) for j in(-1,1) for i in(-1,1)],[(0,2,3,1),(4,5,7,6),(0,1,5,4),(1,3,7,5),(3,2,6,7),(2,0,4,6)],m);return
        self.plate(pos,size,d,m)
    def plate(self,pos,size,chamfer,m):
        x,y,z=pos;a,b,c=[t/2 for t in size];d=min(chamfer,a*.9,b*.9);r=min(d*.27,c*.31)
        verts=[]
        for h,e in ((-c,r),(-c+r,0),(c-r,0),(c,r)):
            A=a-e;B=b-e
            for u,w in ((-A+d,-B),(A-d,-B),(A,-B+d),(A,B-d),(A-d,B),(-A+d,B),(-A,B-d),(-A,-B+d)):verts.append((x+u,y+w,z+h))
        faces=[tuple(reversed(range(8))),tuple(range(24,32))]+[(k*8+i,k*8+(i+1)%8,(k+1)*8+(i+1)%8,(k+1)*8+i) for k in range(3) for i in range(8)]
        self.patch(verts,faces,m)
    def rod(self,p,q,r,m,n=10,r2=None):
        a=v(p);b=v(q);axis=(b-a).normalized();u=axis.cross(v((0,0,1)) if abs(axis.z)<.95 else v((1,0,0))).normalized();w=axis.cross(u)
        verts=[o+rad*(u*cos(tau*i/n)+w*sin(tau*i/n)) for o,rad in ((a,r),(b,r if r2 is None else r2)) for i in range(n)]
        self.patch(verts,[tuple(reversed(range(n))),tuple(range(n,2*n))]+[(i,(i+1)%n,n+(i+1)%n,n+i) for i in range(n)],m)
    def shell(self,profile,m,n=48,start=0,stop=tau):
        # Revolved solid section along X, with correctly oriented normals for closed profile.
        verts=[(x,r*cos(start+(stop-start)*i/n),r*sin(start+(stop-start)*i/n)) for x,r in profile for i in range(n+1)]
        faces=[(j*(n+1)+i,j*(n+1)+i+1,((j+1)%len(profile))*(n+1)+i+1,((j+1)%len(profile))*(n+1)+i) for j in range(len(profile)) for i in range(n)]
        if stop-start<tau-.001:faces += [tuple(j*(n+1) for j in reversed(range(len(profile)))),tuple(j*(n+1)+n for j in range(len(profile)))]
        self.patch(verts,faces,m)
    def band(self,x,r,w,m,n=64):
        t=min(w*.2,.022);self.shell([(x-w/2,r-t),(x-w/2+t,r),(x+w/2-t,r),(x+w/2,r-t),(x+w/2,r-.052),(x-w/2,r-.052)],m,n)
    def port(self,p,r,z,m):self.rod(p,(p[0],p[1],p[2]+z),r,m,16)
    def make(self,key):
        d=bpy.data.meshes.new(key);d.from_pydata(self.pts,[],self.fs);d.update()
        names=list(dict.fromkeys(self.faces_m))
        for name in names:d.materials.append(mats[name])
        d.polygons.foreach_set('material_index',[names.index(m) for m in self.faces_m]);return d

defs={};placements=[]; nodes={}; parts={};slotcount=defaultdict(int)
def assembly(key,title,parent=None):
    o=bpy.data.objects.new(key,None);bpy.context.collection.objects.link(o)
    if parent:o.parent=parts[parent]
    parts[key]=o; nodes[key]={'id':key,'label':title,'preview':{'file':'station.glb','node':key},'children':[]}
    if parent:nodes[parent]['children'].append({'ref':key,'slot':key,'label':title})
    return o
def leaf(key,name,mesh): defs[key]=(name,mesh.make(key))
def put(parent,key,pos=(0,0,0),rot=(0,0,0),slot=None):
    name,data=defs[key];slotcount[key]+=1;number=slotcount[key];objname=key if number==1 else f'{key}--{number:02d}'
    o=bpy.data.objects.new(objname,data);bpy.context.collection.objects.link(o);o.parent=parts[parent];o.location=pos;o.rotation_euler=rot
    nodes.setdefault(key,{'id':key,'label':name,'preview':{'file':'station.glb','node':key}})
    nodes[parent]['children'].append({'ref':key,'slot':objname,'label':slot or name});return o
def single(parent,key,name,g):
    leaf(key,name,g);return put(parent,key)

assembly('station','霁环 · 卫星道具')
central='station-hab';crown='station-crown';foil='station-thermal';skin='station-service';left='station-port-wing';right='station-starboard-wing'
for k,n in ((central,'中央舱体'),(crown,'前部封闭冠饰'),(foil,'热控外衣与后舱'),(skin,'舱外饰面'),(left,'左太阳翼'),(right,'右太阳翼')):assembly(k,n,'station')
# Drum, individual outer cladding plates and recessed belt.
g=Mesh();g.shell([(-3.56,1.06),(-3.46,1.20),(-2.70,1.30),(-2.58,1.43),(.04,1.43),(.31,1.29),(1.30,1.17),(1.45,.97),(1.45,.02),(-3.56,.02)],black,56)
for a,b in ((-3.52,1.11),(-2.67,1.39),(-2.50,1.47),(-.10,1.47),(.19,1.35),(1.30,1.21)):g.band(a,b,.082,silver)
single(central,'hab-drum','承力舱鼓与端缘',g)
g=Mesh();g.shell([(-2.49,1.45),(-2.39,1.50),(-.24,1.50),(-.14,1.45),(-.14,1.42),(-2.49,1.42)],iv,6,-.292,.292)
for x in (-2.28,-.42):
    for a in (-.225,.225):
        y,z=cos(a),sin(a);g.rod((x,1.494*y,1.494*z),(x,1.52*y,1.52*z),.035,metal,7)
for x in (-1.8,-1.64,-1.48):g.shell([(x,1.506),(x+.08,1.506),(x+.08,1.497),(x,1.497)],rust,3,.16,.22)
leaf('hab-tile','陶白防护板 · 角部锁扣',g)
for i in range(10):put(central,'hab-tile',rot=(tau*i/10,0,0),slot=f'鼓面板 {i+1:02}')
g=Mesh()
for x in [-2.6,-.04]:g.band(x,1.475,.065,gold)
for i in range(16):
    a=tau*i/16;g.shell([(.18,1.362),(.30,1.304),(.42,1.30),(.42,1.25),(.18,1.32)],iv3,3,a+.025,a+.32)
single(central,'hab-trim','舱段腰带与端部过渡',g)
g=Mesh();g.plate((-1.25,0,1.44),(1.35,.94,.17),.14,metal);g.plate((-1.25,0,1.548),(1.20,.82,.074),.13,iv2)
for y in (-.24,.24):g.plate((-1.24,y,1.59),(.83,.21,.055),.08,deep);g.plate((-1.24,y,1.618),(.74,.146,.021),.06,tint)
single(central,'hab-window','舷窗检修盖',g)

# Film prop: all illuminated details are decorative surface shaders.
import numpy as np
glass=mat('Clear lightly tinted gallery glazing','6494A8',.12,.12)
gm=mats[glass];bs=gm.node_tree.nodes.get('Principled BSDF');bs.inputs['Alpha'].default_value=.045
bs.inputs['Coat Weight'].default_value=.65;bs.inputs['Coat Roughness'].default_value=.09
gm.diffuse_color=(*gm.diffuse_color[:3],.045);gm.surface_render_method='BLENDED';gm.use_backface_culling=True
coolmetal=mat('Blue-grey polished ring edge','798B92',.74,.22)
indigo=mat('Midnight glass gasket','143643',.55,.22)
softblue=mat('Pale blue interior glints','4394AA',.40,.27,.17)
bluepoint=mat('Standby sapphire LED','4FCCFF',.03,.20,1.35)
front='station-crown'
core_x=3.16
def bracelet(g,x,r,w,depth,m,n=96,a=0,b=tau):
    bevel=min(.012,w*.16,depth*.22)
    g.shell([(x-w/2,r-bevel),(x-w/2+bevel,r),(x+w/2-bevel,r),(x+w/2,r-bevel),
             (x+w/2,r-depth+bevel),(x+w/2-bevel,r-depth),(x-w/2+bevel,r-depth),(x-w/2,r-depth+bevel)],m,n,a,b)
def revolved_cap(g,x0,x1,r,m):
    g.rod((x0,0,0),(x1,0,0),r,m,96)
def smooth_radial(mesh):
    for poly in mesh.polygons:poly.use_smooth=True

# Two plated end fittings and four narrow longitudinal mullions leave both side faces open.
g=Mesh()
for x in (1.12,5.03):
    bracelet(g,x,1.335,.24,.225,iv2)
    bracelet(g,x-.125,1.353,.065,.17,metal)
    bracelet(g,x+.09,1.342,.036,.117,gold)
    bracelet(g,x-.18,1.275,.095,.14,black)
    bracelet(g,x+.176,1.275,.088,.12,indigo)
    for j in range(18):
        a=tau*j/18+.05
        g.shell([(x-.16,1.28),(x-.14,1.345),(x-.072,1.345),(x-.065,1.28)],metal,4,a,a+.129)
        vec=(cos(a),sin(a));g.rod((x,1.334*vec[0],1.334*vec[1]),(x,1.354*vec[0],1.354*vec[1]),.026,black,6)
for a in (pi*.28,pi*.72,pi*1.28,pi*1.72):
    g.shell([(1.21,1.303),(1.27,1.325),(4.89,1.325),(4.96,1.303),(4.96,1.236),(1.21,1.236)],iv,4,a-.095,a+.095)
    for dx in (1.33,2.11,4.1,4.82):
        g.rod((dx,1.322*cos(a),1.322*sin(a)),(dx,1.34*cos(a),1.34*sin(a)),.033,black,7)
    for edge in (-.103,.103):
        y,z=cos(a+edge),sin(a+edge);g.rod((1.24,1.27*y,1.27*z),(4.95,1.27*y,1.27*z),.013,gold,7)
single(front,'crown-spine','直筒窗架与陶白纵梁',g)
g=Mesh();n=128
g.shell([(1.19,1.236),(1.27,1.261),(4.89,1.261),(4.97,1.235),(4.97,1.216),(4.88,1.241),(1.28,1.241),(1.19,1.216)],glass,n)
ob=single(front,'crown-glass','透明蓝晶观察筒',g);smooth_radial(ob.data)
# Quiet edge refraction lines are geometrical glints, embedded below the glass.
g=Mesh()
for x in (1.42,4.78):
    bracelet(g,x,1.18,.073,.057,coolmetal)
    bracelet(g,x+.049,1.16,.024,.032,softblue)
    bracelet(g,x-.062,1.19,.023,.057,indigo)
for a in (.63,2.52,3.77,5.59):
    yy,zz=cos(a),sin(a);g.rod((1.52,.995*yy,.995*zz),(4.66,.995*yy,.995*zz),.018,coolmetal,12)
single(front,'core-end-fittings','玻璃内端环与细支棱',g)
# Two intersecting display hoops: individually modeled edge lips and a satin side wall.
for name,title,rotation,radius in [('core-latitude','核心纬向银环',(0,math.radians(88),math.radians(8)),1.04),
                                  ('core-meridian','核心斜向银环',(math.radians(16),math.radians(17),math.radians(-28)),.92)]:
    g=Mesh();bracelet(g,0,radius,.105,.044,coolmetal)
    for dx in (-.05,.05):bracelet(g,dx,radius+.005,.012,.042,silver)
    leaf(name,title,g);put(front,name,(core_x,0,0),rotation)
# A seam-safe, directional procedural emission map. It is packed into both exports.
nx,ny=512,256
U,V=np.meshgrid((np.arange(nx)+.5)/nx,(np.arange(ny)+.5)/ny)
lon=U*2*np.pi;lat=(V-.5)*np.pi
X=np.cos(lon)*np.cos(lat);Y=np.sin(lon)*np.cos(lat);Z=np.sin(lat)
a=X+.42*np.sin(3*Y+2*Z);b=Y+.38*np.sin(3*Z-2*X);c=Z+.37*np.sin(3*X+2*Y)
wave=np.sin(9*a+3*np.sin(5*b+2*c))*.54+np.cos(10*b+5*np.sin(4*c+3*a))*.46
fine=np.sin(28*a+7*b+5*np.cos(3*c))*.3+np.sin(21*c+6*np.sin(6*b))*.7
filament=np.exp(-np.abs(wave+.16*fine)*12)
pale=np.clip(filament**1.4+.19*np.maximum(0,fine)**3,0,1)
pix=np.ones((ny,nx,4),dtype=np.float32)
pix[:,:,0]=.015+.91*pale**1.28;pix[:,:,1]=.35+.65*pale**.72;pix[:,:,2]=.79+.21*pale
im=bpy.data.images.new('JiHuan core | cyan filament field',width=nx,height=ny,alpha=False);im.pixels.foreach_set(pix.ravel());im.pack()
orb=mat('Blue plasma enamel | animated display core','37B8FB',.12,.21)
bs=mats[orb].node_tree.nodes.get('Principled BSDF');tex=mats[orb].node_tree.nodes.new('ShaderNodeTexImage');tex.image=im
for key in ('Base Color','Emission Color'):mats[orb].node_tree.links.new(tex.outputs['Color'],bs.inputs[key])
bs.inputs['Emission Strength'].default_value=2.65
g=Mesh();nu,nv=80,40;verts=[];uv=[]
for j in range(nv+1):
    phi=(j/nv-.5)*pi
    for i in range(nu+1):
        theta=tau*i/nu
        verts.append((.49*cos(phi)*cos(theta),.49*cos(phi)*sin(theta),.49*sin(phi)))
        uv.append((i/nu,j/nv))
g.patch(verts,[(j*(nu+1)+i,j*(nu+1)+i+1,(j+1)*(nu+1)+i+1,(j+1)*(nu+1)+i) for j in range(nv) for i in range(nu)],orb)
leaf('core-orb','发光蓝釉核心球',g);ob=put(front,'core-orb',(core_x,0,0))
layer=ob.data.uv_layers.new(name='Spherical map')
for loop in ob.data.loops:layer.data[loop.index].uv=uv[loop.vertex_index]
smooth_radial(ob.data)
# Separate curved enamel strokes slide across the textured sphere with independent rotations.
core=ob
def surface_strokes(name,count,width,radius,relief,materials,seed):
    rng=random.Random(seed); shell=Mesh()
    for i in range(count):
        longitude=rng.uniform(0,tau); latitude=math.asin(.89*(2*(i+.5)/count-1))
        phase=rng.uniform(0,tau); span=rng.uniform(1.8,3.9)
        pts=[];steps=80
        for j in range(steps+1):
            t=j/steps; a=longitude+span*t
            bend=.19*sin(2.7*a+phase)+.068*sin(6.3*a-phase)
            r=radius+relief*(.5+.5*sin(a*4.3+phase))
            feather=width*(.12+.88*sin(pi*t)**.62)*(.8+.2*cos(4*a+phase))
            for edge in (-1,1):
                b=latitude+bend+edge*feather
                pts.append((r*cos(a)*cos(b),r*sin(a)*cos(b),r*sin(b)))
        shell.patch(pts,[(j*2,j*2+2,j*2+3,j*2+1) for j in range(steps)],materials[i%len(materials)])
    o=bpy.data.objects.new(name,shell.make(name));bpy.context.collection.objects.link(o);o.parent=core
    return o
cyan=mat('Core flow | lagoon blue','21BAFF',.08,.22,2.2)
ice=mat('Core flow | white ice','A6F8FF',.08,.20,3.1)
spark=mat('Core charge | luminous cyan','6EE9FF',.04,.18,5.0)
pearl=mat('Core charge | pearl','E2FCFF',.04,.18,7.2)
flow_inner=surface_strokes('core-flow-inner',11,.018,.494,0,[cyan],53)
flow_outer=surface_strokes('core-flow-outer',8,.011,.499,0,[ice],87)
charge=surface_strokes('core-charge',46,.052,.496,.022,[spark,pearl,spark],131)
# Oversized halo: opaque carrier with slightly raised silver rims on both edges.
g=Mesh();bracelet(g,0,2.63,.178,.118,black,160)
for dx in (-.098,.098):
    bracelet(g,dx,2.66,.030,.151,coolmetal,160)
    bracelet(g,dx*1.18,2.644,.013,.115,gold,160)
for i in range(64):
    a=i*tau/64;bracelet(g,0,2.633,.166,.018,metal if i%4==0 else black,3,a+.003,a+tau/64-.003)
leaf('halo-carrier','巨型环饰与双唇镶边',g);put(front,'halo-carrier',(core_x,0,0))
# Six equally spaced decorative spokes, with a horizontal pair in axial view.
g=Mesh()
for a in (i*tau/6 for i in range(6)):
    ray=v((0,cos(a),sin(a)));q0=v((core_x+.17,0,0))+1.28*ray;q1=v((core_x,0,0))+2.525*ray
    g.rod(q0,q1,.031,metal,12);g.rod(q0,q0+.13*ray,.073,iv3,12);g.rod(q1-.1*ray,q1,.063,gold,12)
single(front,'halo-brackets','环饰后侧连接杆',g)
g=Mesh()
for a in (2.42,2.48,2.54):
    bracelet(g,0,2.641,.114,.014,bluepoint,5,a,a+.031)
leaf('halo-standby','小型蓝色待机指示灯',g);put(front,'halo-standby',(core_x,0,0))
g=Mesh()
inner=Mesh();face=Mesh()
stops=[(0,(16,217,240)),(.21,(28,141,245)),(.44,(81,47,250)),(.66,(186,38,234)),(.82,(242,54,130)),(1,(248,155,37))]
steps=42;arclen=pi*.63
for i in range(steps):
    t=i/(steps-1)
    for (t0,c0),(t1,c1) in zip(stops,stops[1:]):
        if t<=t1:
            f=(t-t0)/(t1-t0);col=tuple(round(v0*(1-f)+v1*f) for v0,v1 in zip(c0,c1));break
    # Taper the ends and slightly lower their intensity.
    edge=min(1,(i+1)/5,(steps-i)/5);color=''.join(f'{channel:02X}' for channel in col)
    pigment=mat(f'Halo enamel {i+1:02}',color,.06,.36,1.10*edge+.12)
    surface=mats[pigment].node_tree.nodes.get('Principled BSDF')
    surface.inputs['Specular IOR Level'].default_value=.12
    tint_color=surface.inputs['Base Color'].default_value
    surface.inputs['Base Color'].default_value=tuple(c*.65 for c in tint_color[:3])+(1,)
    gap=.0035 if i%6==0 else .0008
    a=1.38+t*arclen
    bracelet(g,0,2.653,.146*(.4+.6*edge),.011,pigment,4,a,a+arclen/(steps-1)-gap)
    # Every surface uses the same angular interval and hue: a single continuous wavefront.
    bracelet(inner,0,2.504,.147*(.4+.6*edge),.014,pigment,4,a,a+arclen/(steps-1)-gap)
    for side in (-1,1):
        bracelet(face,side*.126,2.616,.007,.068*(.4+.6*edge),pigment,4,a,a+arclen/(steps-1)-gap)
leaf('halo-pulse','渐变旋转光带',g);pulse=put(front,'halo-pulse',(core_x,0,0))
def wave_surface(key,batch):
    obj=bpy.data.objects.new(key,batch.make(key));bpy.context.collection.objects.link(obj);obj.parent=pulse;return obj
pulse_inner=wave_surface('halo-pulse-inner',inner)
pulse_sides=wave_surface('halo-pulse-sides',face)
# Narrow forward tube begins at a defined annular shoulder; its diameter stays constant.
g=Mesh();g.shell([(4.98,1.24),(5.13,1.24),(5.25,1.10),(5.27,.84),(5.43,.84),(5.48,.72),(5.48,.025),(4.98,.025)],black,96)
for x,r,width in ((5.10,1.284,.08),(5.273,.974,.094),(5.455,.78,.052)):bracelet(g,x,r,width,.078,gold if x>5.4 else coolmetal)
for i in range(22):
    a=tau*i/22;bracelet(g,5.21,1.128,.135,.107,metal,4,a+.02,a+.19)
single(front,'crown-collars','台阶肩部与过渡饰圈',g)
g=Mesh()
revolved_cap(g,5.40,7.66,.677,black)
for i in range(8):
    a=tau*i/8
    g.shell([(5.46,.666),(5.50,.719),(7.52,.719),(7.57,.681),(7.57,.66),(5.46,.66)],iv,12,a+.015,a+tau/8-.015)
    aa=a+tau/16
    for x in (5.55,7.46):
        y,z=cos(aa),sin(aa);g.rod((x,.714*y,.714*z),(x,.729*y,.729*z),.022,black,7)
for x in (5.43,7.58):bracelet(g,x,.741,.083,.079,gold)
single(front,'crown-petal','细管分缝陶瓷外衣',g)
# Closed short dorsal and ventral guards, relieved from the tube but positively attached.
g=Mesh()
profile=[(5.64,.80),(5.76,1.01),(5.96,1.106),(7.01,1.106),(7.26,1.15),(7.39,1.211),(7.43,1.195),(7.35,1.10),(7.12,1.032),(6.10,1.01),(5.95,.964),(5.81,.825)]
k=len(profile);pts=[(x,y,z) for y in (-.16,.16) for x,z in profile]
g.patch(pts,[tuple(range(k)),tuple(reversed(range(k,2*k)))]+[(i,k+i,k+(i+1)%k,(i+1)%k) for i in range(k)],iv2)
for y in (-.165,.165):
    p=[(5.78,y,.856),(5.98,y,1.005),(6.17,y,1.028),(7.03,y,1.057),(7.25,y,1.094),(7.39,y,1.16)]
    for aa,bb in zip(p,p[1:]):g.rod(aa,bb,.012,gold,8)
for x in (5.92,6.91):
    g.box((x,0,.844),(.094,.16,.29),metal,.026)
    g.box((x,0,.722),(.196,.22,.058),gold,.018)
leaf('crown-guards','短护片与锚座',g)
for i in range(3):
    put(front,'crown-guards',rot=(i*tau/3,0,0),slot=f'短护片 · {i*120}°')
g=Mesh();g.shell([(7.59,.671),(7.67,.692),(7.99,.683),(8.11,.630),(8.19,.571),(8.26,.553),(8.30,.489),(8.30,.021),(7.59,.021)],black,96)
for x,r,w in ((7.66,.723,.092),(7.99,.708,.082),(8.127,.650,.077),(8.215,.590,.078)):
    bracelet(g,x,r,w,.078,silver if x<8.15 else metal)
for j in range(14):
    a=j*tau/14;g.shell([(7.69,.665),(7.72,.701),(7.95,.697),(7.996,.674),(8.00,.635),(7.69,.631)],metal,5,a+.023,a+.274)
    g.shell([(7.72,.686),(7.94,.686),(7.94,.678),(7.72,.678)],softblue,3,a+.284,a+.401)
single(front,'crown-bezel','封闭端帽的分段装饰壳',g)
g=Mesh();g.shell([(8.17,.52),(8.235,.526),(8.29,.481),(8.315,.402),(8.336,.26),(8.348,.008),(8.17,.008)],tint,96)
for x,r in ((8.245,.50),(8.284,.46)):bracelet(g,x,r,.024,.035,gold if x<8.26 else coolmetal)
ob=single(front,'crown-seal','烟晶封闭端盘',g);smooth_radial(ob.data)

# Foil blankets: stitched pieces with triangulated faceted creases at several scales.
g=Mesh();g.shell([(-5.12,.20),(-5.06,.99),(-4.84,1.13),(-3.54,1.20),(-3.45,1.12),(-3.46,.03),(-5.12,.03)],deep,48)
for x,r in ((-5.03,1.07),(-4.82,1.19),(-3.55,1.26)):g.band(x,r,.095,silver)
single(foil,'thermal-tail','后舱端盖与固定框',g)
g=Mesh();rng=random.Random(41); vs=[];fs=[];nu,nv=12,10
for i in range(nu+1):
    t=i/nu
    for j in range(nv+1):
        s=j/nv;a=(s-.5)*.725
        edge=sin(pi*t)*sin(pi*s)
        r=1.17+.055*t+.035*sin(28*t+8*s)*sin(9*s)+edge*(.036*sin(14*s+8*t)+rng.uniform(-.027,.028))
        vs.append((-4.85+t*1.26,r*cos(a),r*sin(a)))
for i in range(nu):
    for j in range(nv):
        k=i*(nv+1)+j;f1=(k,k+1,k+nv+2);f2=(k,k+nv+2,k+nv+1)
        for face in (f1,f2):g.patch([vs[q] for q in face],[(0,1,2)],golds[rng.choices(range(5),weights=[5,2,2,1,1])[0]])
for a in (-.365,.365):
    g.rod((-4.86,1.177*cos(a),1.177*sin(a)),(-3.58,1.232*cos(a),1.232*sin(a)),.017,deep)
leaf('thermal-foil','折皱金色隔热毯片',g)
for i in range(8):put(foil,'thermal-foil',rot=(i*tau/8,0,0),slot=f'金箔毯位 {i+1}')
g=Mesh();g.band(-4.25,1.25,.045,black);g.band(-4.27,1.252,.009,gold)
single(foil,'thermal-binding','约束带与缝合边',g)
g=Mesh()
for i in range(5):
    a=tau*i/5+.1;g.shell([(-5.055,.59),(-5.035,1.0),(-4.99,1.05),(-4.97,.59)],iv3,5,a,a+1.14)
g.rod((-5.17,0,0),(-5.05,0,0),.56,metal,32);g.rod((-5.19,0,0),(-5.16,0,0),.44,iv3,32)
single(foil,'thermal-cap','尾端检修挡片',g)
# Service fittings: double-wall radiator, aerial dish, harness lacing and stencils.
g=Mesh()
for x in (-2.16,-1.52,-.88):
    for y in (-.20,.20):g.rod((x,y,1.45),(x,y,1.62),.033,silver)
    g.rod((x,-.20,1.62),(x,.20,1.62),.034,gold)
leaf('service-grips','舱外抓扶环',g)
for i,a in enumerate((.90,2.23,-.92)):put(skin,'service-grips',rot=(a,0,0),slot=f'扶手段 {i+1}')
g=Mesh();g.plate((-.65,0,1.36),(1.32,.78,.15),.11,black)
for i in range(10):g.box((-1.19+i*.12,0,1.49),(.034,.69,.19),iv3,.01)
g.plate((-.65,0,1.34),(1.42,.85,.075),.08,silver)
leaf('service-radiator','错片散热百叶外饰',g)
for i,a in enumerate((2.93,4.14)):put(skin,'service-radiator',rot=(a,0,0),slot=f'百叶区 {i+1}')
g=Mesh()
for j in range(3):
    pts=[(x,-1.42-.042*j+.035*cos(x*3.8),.19+.047*j+.044*sin(x*5+.15*j)) for x in [-2.75+i*.15 for i in range(21)]]
    for a,b in zip(pts,pts[1:]):g.rod(a,b,.025,deep if j%2 else gold,8)
for i in range(7):g.box((-2.56+i*.42,-1.46,.237),(.043,.15,.18),iv3,.015)
single(skin,'service-loom','舱外包覆线束及卡箍',g)
g=Mesh();dishbase=v((-3.36,-.55,1.21));axis=v((-.19,-.33,.92)).normalized();u=axis.cross(v((1,0,0))).normalized();w=axis.cross(u)
g.rod((-3.51,-.23,.88),dishbase,.123,silver,16)
rings=[(.018,0),(.25,.03),(.45,.09),(.66,.20),(.70,.237),(.68,.258),(.45,.13),(.25,.061),(.018,.038)]
verts=[dishbase+axis*h+r*(cos(tau*i/48)*u+sin(tau*i/48)*w) for r,h in rings for i in range(48)]
g.patch(verts,[(j*48+i,j*48+(i+1)%48,(j+1)*48+(i+1)%48,(j+1)*48+i) for j in range(len(rings)-1) for i in range(48)],iv2)
for i in range(3):
    a=tau*i/3;g.rod(dishbase+.66*(cos(a)*u+sin(a)*w)+.24*axis,dishbase+.64*axis,.018,metal,8)
g.rod(dishbase+.596*axis,dishbase+.72*axis,.069,gold,12)
single(skin,'service-dish','通讯碟与三脚支架',g)
# Stencil face is tangent to the upper quarter of the drum, mirrored on the opposite side.
g=Mesh();g.plate((-.93,.0,1.507),(1.43,.40,.032),.05,black)
for i in range(7):g.box((-1.51+.035*i,-.138,1.526),(.011,.039,.004),silver)
for i in range(2):g.box((-.44+.057*i,-.106,1.527),(.034,.092,.006),rust)
# Typeface geometry from Blender's bundled Bfont (no external font required).
def lettering(mesh,text,p,size,m):
    cur=bpy.data.curves.new('Temporary stencil','FONT');cur.body=text;cur.size=size;cur.extrude=.0007;cur.resolution_u=3;cur.space_character=1.12
    obj=bpy.data.objects.new('Temporary stencil',cur);bpy.context.collection.objects.link(obj);dg=bpy.context.evaluated_depsgraph_get();ev=obj.evaluated_get(dg);d=ev.to_mesh();d.calc_loop_triangles()
    mesh.patch([tuple(v(p)+vv.co) for vv in d.vertices],[tuple(t.vertices) for t in d.loop_triangles],m)
    ev.to_mesh_clear();bpy.data.objects.remove(obj,do_unlink=True);bpy.data.curves.remove(cur)
lettering(g,'JI HUAN',(-1.56,-.035,1.525),.212,iv2);lettering(g,'ORBITAL  /  07',(-1.20,-.145,1.526),.074,iv3)
leaf('service-plate','JI HUAN 型号铭牌',g)
for i,a in enumerate((-.60,.62)):put(skin,'service-plate',rot=(a,0,0),slot=f'编号铭牌 {i+1}')
# Shared solar assembly uses identical local geometry on both sides; mirrored by root yaw.
g=Mesh();g.rod((0,-.12,0),(0,.48,0),.245,black,24);g.rod((0,.08,0),(0,.20,0),.265,silver,24)
for x in (-.20,.20):
    g.plate((x,.22,0),(.12,.64,.36),.05,iv)
    g.rod((x-.08,.41,0),(x+.08,.41,0),.14,gold,16)
leaf('solar-hinge','翼根转轴外壳',g)
g=Mesh()
for x in (-.17,.17):
    g.rod((x,.35,.04),(x*3.25,1.21,.04),.056,silver,10)
    g.rod((x,.36,-.04),(x*3.25,1.21,-.07),.046,metal,10)
g.rod((-.55,1.22,0),(.55,1.22,0),.06,gold)
leaf('solar-yoke','翼根展开支架',g)
g=Mesh()
for x in (-1.34,1.34):
    g.box((x,3.87,0),(.085,5.40,.145),silver,.035)
    g.box((x,3.87,.082),(.105,5.38,.026),gold,.015)
for y in (1.20,3.87,6.54):g.box((0,y,0),(2.72,.068,.145),silver,.024)
leaf('solar-frame','双面太阳翼承边框',g)
def panel_geometry():
    g=Mesh();g.plate((0,3.87,.031),(2.59,5.26,.060),.072,deep)
    rows,cols=16,8;cx=.308;cy=.313
    rng=random.Random(983)
    for i in range(cols):
        for j in range(rows):
            x=(i-(cols-1)/2)*.320;y=1.31+(j+.5)*.319+(j>=8)*.031
            g.plate((x,y,.071),(cx,cy,.016),.026,rng.choice(blues))
            for h in (-.08,0,.08):g.box((x+h,y,.081),(.0039,.280,.0018),bus)
            for k in (-.07,.071):g.box((x,y+k,.081),(.270,.002,.0011),bus)
    return g
leaf('solar-panel','蓝晶太阳翼板',panel_geometry())
g=Mesh()
for x in (-1.12,0,1.12):g.box((x,3.87,-.083),(.045,5.21,.09),metal,.008)
for j in range(6):
    y0=1.26+j*.85;y1=y0+.84
    for s in (-1,1):g.rod((s*1.12,y0,-.08),(0,y1,-.08),.023,iv3,8)
    g.box((0,y0,-.062),(2.48,.041,.08),silver,.008)
leaf('solar-braces','翼背加强筋与斜撑',g)
scene=bpy.context.scene;scene.render.fps=24;scene.frame_start=0;scene.frame_end=288;scene.frame_set(0)
for wing,sign in ((left,1),(right,-1)):
    root=parts[wing];root.location=(-1.53,1.48*sign,.11)
    base_z=0 if sign==1 else pi
    # Rest pose is fully extended, the demonstration folds then unfolds from there.
    for f,angle in [(1,0),(23,0),(66,57),(81,57),(133,0),(145,0)]:
        root.rotation_euler=(math.radians(angle),0,base_z);root.keyframe_insert(data_path='rotation_euler',frame=f)
    ad=root.animation_data;ac=ad.action;actslot=ad.action_slot
    tr=ad.nla_tracks.new();tr.name='WingDeployment';st=tr.strips.new('WingDeployment',1,ac);st.action_slot=actslot;ad.action=None
    for key in ('solar-hinge','solar-yoke','solar-frame','solar-panel','solar-braces'):put(wing,key)
# A short independent display sweep around the local X axis. Idle hides under the carrier.
for frame,angle,radial in [(0,0,.982),(12,0,.982),(17,25,1.0),(24,80,1.0),(32,142,1.0),(40,209,1.0),(48,279,1.0),(55,335,1.0),(60,360,.982)]:
    pulse.rotation_euler=(math.radians(angle),0,0);pulse.scale=(1,radial,radial)
    for channel in ('rotation_euler','scale'):
        pulse.keyframe_insert(data_path=channel,frame=frame)
    opening=(radial-.982)/.018
    compensation=1.0/radial
    r_inner=(1+.015*(1-opening))*compensation
    pulse_inner.scale=(1,r_inner,r_inner)
    pulse_sides.scale=(.905+.095*opening,compensation,compensation)
    pulse_inner.keyframe_insert(data_path='scale',frame=frame)
    pulse_sides.keyframe_insert(data_path='scale',frame=frame)
# Progressive exposure of the charge strokes also plays in standard glTF offline viewers.
for frame,size in [(0,.934),(4,.948),(8,.974),(12,1.0),(17,.999),(27,.979),(39,.951),(48,.934),(60,.934)]:
    charge.scale=(size,)*3;charge.keyframe_insert(data_path='scale',frame=frame)

def bind_clip(part,name):
    ad=part.animation_data;action=ad.action;slot=ad.action_slot
    track=ad.nla_tracks.new();track.name=name
    strip=track.strips.new(name,0,action);strip.action_slot=slot;ad.action=None
for part in (pulse,pulse_inner,pulse_sides,charge):bind_clip(part,'HaloPulse')
bpy.context.preferences.edit.keyframe_new_interpolation_type='LINEAR'
for part,axis,turns in [(core,2,1),(flow_inner,0,-2),(flow_outer,1,3)]:
    for frame in range(0,289,12):
        part.rotation_euler[axis]=tau*turns*frame/288
        part.keyframe_insert(data_path='rotation_euler',frame=frame)
    bind_clip(part,'CoreIdle')
scene.frame_set(0)
for obj in parts.values():obj.empty_display_size=.12;obj.empty_display_type='PLAIN_AXES'
scene.world=bpy.data.worlds.new('Studio world');scene.world.use_nodes=True
for scr in bpy.data.screens:
    for area in scr.areas:
        if area.type=='VIEW_3D':
            sp=area.spaces.active;sp.region_3d.view_distance=22;sp.region_3d.view_location=(.5,0,0)
            sp.region_3d.view_rotation=v((-.59,-.66,-.39)).to_track_quat('-Z','Y');sp.shading.color_type='MATERIAL'
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(out/'station.blend'),compress=True)
bpy.ops.export_scene.gltf(filepath=str(out/'station.glb'),export_format='GLB',export_animations=True,export_animation_mode='ACTIONS',export_merge_animation='NLA_TRACK',export_force_sampling=False,export_frame_range=False,export_extras=True,export_yup=True)
for node in nodes.values():node['thumbnail']='thumbs/'+node['id']+'.webp'
(out/'station-composition.json').write_text(json.dumps({'version':1,'root':'station','nodes':list(nodes.values())},ensure_ascii=False,indent=2))
print('STATION COMPLETE',len(defs),'physical prototypes;',sum(slotcount.values()),'instances')
# Keep the legacy deployment first for clients that select clips by array index.
import struct
glb=out/'station.glb';raw=glb.read_bytes();size=struct.unpack_from('<I',raw,12)[0]
model=json.loads(raw[20:20+size]);model['animations'].sort(key=lambda a:['WingDeployment','HaloPulse','CoreIdle'].index(a['name']))
js=json.dumps(model,ensure_ascii=False,separators=(',',':')).encode();js+=b' '*(-len(js)%4);tail=raw[20+size:]
glb.write_bytes(b'glTF'+struct.pack('<IIII',2,20+len(js)+len(tail),len(js),0x4e4f534a)+js+tail)
