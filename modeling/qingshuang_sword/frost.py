"""Qingshuang's four-second frost current. Positions are expressed in Blender units."""
import math

import bpy
from mathutils import Vector

TAU = 2 * math.pi
FRAMES = 96
FPS = 24
TOP = 2.02
TIP = -6.41


def animate_linear(target, path):
    action = target.animation_data.action
    slot = target.animation_data.action_slot
    bag = action.layers[0].strips[0].channelbag(slot)
    for curve in bag.fcurves:
        if curve.data_path == path:
            for key in curve.keyframe_points:
                key.interpolation = 'LINEAR'
            curve.modifiers.new('CYCLES')


def nodes(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    return mat


def membrane(lane):
    mat = nodes('Rime / wandering silver threads ' + str(lane + 1))
    nt = mat.node_tree
    def feed(inp, value):
        if isinstance(value, (float, int)):
            inp.default_value = value
        else:
            nt.links.new(value, inp)
    def op(kind, a, b=0):
        n = nt.nodes.new('ShaderNodeMath')
        n.operation = kind
        feed(n.inputs[0], a)
        feed(n.inputs[1], b)
        return n.outputs[0]
    def ridge(q,center,half):
        return op('MAXIMUM',0,op('SUBTRACT',1,op('DIVIDE',op('ABSOLUTE',op('SUBTRACT',q,center)),half)))
    uv = nt.nodes.new('ShaderNodeTexCoord').outputs['UV']
    xyz = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(uv,xyz.inputs[0])
    q,u = xyz.outputs['X'],xyz.outputs['Y']
    clock = nt.nodes.new('ShaderNodeValue')
    clock.name = 'RimePhase'
    sock = clock.outputs[0]
    for f,val in [(1,0.),(97,1.)]:
        sock.default_value=val
        sock.keyframe_insert('default_value',frame=f)
    animate_linear(nt,sock.path_from_id('default_value'))
    phase = op('ADD',op('SUBTRACT',op('MULTIPLY',1.7,u),sock),.31*lane)
    crest = op('POWER',op('ADD',.5,op('MULTIPLY',.5,op('COSINE',op('MULTIPLY',TAU,phase)))),5)
    rib = ridge(q,.30,.14)
    ripple = op('SINE',op('MULTIPLY',TAU,op('ADD',op('MULTIPLY',u,3.3),.27*lane)))
    vein = ridge(q,op('ADD',.64,op('MULTIPLY',.15,ripple)),.065)
    outer = ridge(q,.91,.045)
    threads = op('ADD',rib,op('ADD',op('MULTIPLY',.60,vein),op('MULTIPLY',.58,outer)))
    opacity = op('MULTIPLY',op('ADD',op('MULTIPLY',.18,op('SINE',op('MULTIPLY',math.pi,q))),threads),
                 op('ADD',.65,op('MULTIPLY',.35,crest)))
    mix = nt.nodes.new('ShaderNodeMixRGB')
    feed(mix.inputs[0],op('MULTIPLY',rib,op('ADD',.37,op('MULTIPLY',.63,crest))))
    mix.inputs[1].default_value = ((.18,.61,1,1),(.40,.82,1,1))[lane]
    mix.inputs[2].default_value = (.84,1,1,1)
    em=nt.nodes.new('ShaderNodeEmission')
    feed(em.inputs[0],mix.outputs[0])
    feed(em.inputs[1],op('ADD',1.65,op('MULTIPLY',4.9,crest)))
    blend=nt.nodes.new('ShaderNodeMixShader')
    feed(blend.inputs[0],opacity)
    nt.links.new(nt.nodes.new('ShaderNodeBsdfTransparent').outputs[0],blend.inputs[1])
    nt.links.new(em.outputs[0],blend.inputs[2])
    out=nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(blend.outputs[0],out.inputs[0])
    # Put every operation to the left of its consumer.
    depth={}
    def walk(n,d):
        if depth.get(n.name,-1)>=d:
            return
        depth[n.name]=d
        for inp in n.inputs:
            for edge in inp.links:
                walk(edge.from_node,d+1)
    walk(out,0)
    rows={}
    for n in nt.nodes:
        d=depth[n.name]
        n.location=(-d*180,-rows.get(d,0)*170)
        rows[d]=rows.get(d,0)+1
    return mat


def gaussian(u,c,w):
    return math.exp(-((u-c)/w)**2)


def spiral(u,lane):
    angle=TAU*((2.23-.36*lane)*u+.085*math.sin(TAU*u)+.47*lane+.04)
    folds=gaussian(u,.21+.065*lane,.11)+.95*gaussian(u,.57+.07*lane,.15)
    taper=max(.0,math.sin(math.pi*u))**.65
    radius=.055+taper*(.29+.60*folds+.13*(1-lane))
    center=Vector((radius*math.cos(angle),radius*math.sin(angle),TOP+(TIP-TOP)*u))
    return center,angle,folds,taper


def mesh(group,name,vertices,faces,material):
    geo=bpy.data.meshes.new(name)
    geo.from_pydata(vertices,[],faces)
    geo.materials.append(material)
    geo.update()
    obj=bpy.data.objects.new(name,geo)
    group.objects.link(obj)
    return obj


def ribbon(group,rotor,lane):
    verts=[]; faces=[]; tex=[]
    steps=240; across=10
    for i in range(steps+1):
        u=i/steps
        c,a,fold,taper=spiral(u,lane)
        tangent=spiral(min(1,u+.0005),lane)[0]-spiral(max(0,u-.0005),lane)[0]
        radial=Vector((math.cos(a),math.sin(a),0))
        side=tangent.normalized().cross(radial).normalized()
        width=(.018+.19*fold)*(.74 if lane else 1)*(.025+taper)
        for j in range(across+1):
            q=j/across
            verts.append(c+side*(width*(q*2-1))+radial*width*.36*math.sin(math.pi*q))
            tex.append((q,u))
            if i and j:
                k=i*(across+1)+j
                faces.append((k-across-2,k-1,k,k-across-1))
    obj=mesh(group,'FrostCurrent_'+str(lane+1),verts,faces,membrane(lane))
    obj.parent=rotor; obj['frost_kind']='sheet'; obj['lane']=lane
    uv=obj.data.uv_layers.new(name='Across / Along')
    for loop in obj.data.loops:
        uv.data[loop.index].uv=tex[loop.vertex_index]
    return obj


def pulse_material(name,peak,width,strength,color):
    mat=nodes(name)
    nt=mat.node_tree
    emit=nt.nodes.new('ShaderNodeEmission')
    emit.inputs[0].default_value=(*color,1)
    emit.inputs[1].default_value=strength
    mix=nt.nodes.new('ShaderNodeMixShader')
    mix.name='Pulse envelope'
    sock=mix.inputs[0]
    # A cosine lobe fades through zero on both sides, including across the loop seam.
    for f in range(1,98,2):
        t=(f-1)/FRAMES
        delta=abs((t-peak+.5)%1-.5)
        sock.default_value=.5+.5*math.cos(math.pi*delta/width) if delta<width else 0
        sock.keyframe_insert('default_value',frame=f)
    animate_linear(nt,sock.path_from_id('default_value'))
    transparent=nt.nodes.new('ShaderNodeBsdfTransparent')
    out=nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(transparent.outputs[0],mix.inputs[1])
    nt.links.new(emit.outputs[0],mix.inputs[2])
    nt.links.new(mix.outputs[0],out.inputs[0])
    transparent.location=emit.location=(-240,0)
    transparent.location.y=150
    out.location.x=230
    return mat


def set_pulse(obj,kind,peak,width,strength,color):
    obj['frost_kind']=kind
    obj['peak']=peak
    obj['width']=width
    obj['strength']=strength
    obj['frost_color']=color


def gleaming_marks(group):
    marks=[obj for obj in bpy.context.scene.objects if obj.name.startswith('FrostMark') and obj.type=='MESH']
    for mark in marks:
        verts=[mark.matrix_world @ v.co for v in mark.data.vertices]
        z=sum(v.z for v in verts)/len(verts)
        u=max(0,min(1,(TOP-z)/(TOP-TIP)))
        center_y=sum(v.y for v in verts)/len(verts)
        outward=-1 if center_y<=0 else 1
        verts=[(v.x,v.y+.008*outward,v.z) for v in verts]
        peak=.07+.81*u
        width=.125; strength=4.4; color=(.52,.91,1.)
        mat=pulse_material('Illuminated engraving / '+mark.name,peak,width,strength,color)
        faces=[tuple(p.vertices) for p in mark.data.polygons]
        obj=mesh(group,'RimeBloom_'+mark.name,verts,faces,mat)
        set_pulse(obj,'mark',peak,width,strength,color)


def ice_stars(group,rotor):
    for i,u in enumerate((.13,.19,.26,.33,.46,.54,.62,.68,.79,.89,.93)):
        lane=i%2; c,a,*_=spiral(u,lane)
        c+=Vector((math.cos(a),math.sin(a),0))*(.16+(i%3)*.09)
        r=(.033,.062,.045,.077)[i%4]
        # A six-armed crystalline glint with a biconic centre. Its orientation
        # turns with the ribbons, revealing the lenticular profile obliquely.
        verts=[c+Vector((0,-r*.24,0)),c+Vector((0,r*.24,0))]
        for k in range(12):
            theta=k*TAU/12+.055*i
            arm=r*(1 if k%2==0 else .16)
            verts.append(c+Vector((math.sin(theta)*arm,0,math.cos(theta)*arm*1.17)))
        faces=[]
        for j in range(12):
            n=(j+1)%12
            faces.extend([(0,2+j,2+n),(1,2+n,2+j)])
        peak=(.07+.81*u+(.05 if lane else -.04))%1
        width=.145; strength=5.3; color=(.62,.91,1.)
        mat=pulse_material('Ice mote glint / %02d'%i,peak,width,strength,color)
        obj=mesh(group,'SnowSpark_%02d'%i,verts,faces,mat)
        obj.parent=rotor
        set_pulse(obj,'star',peak,width,strength,color)


def build(g):
    group=g.group('FrostFX')
    rotor=bpy.data.objects.new('FrostOrbit',None)
    group.objects.link(rotor)
    rotor.empty_display_size=.15
    for f,angle in [(1,0.),(FRAMES+1,-TAU)]:
        rotor.rotation_euler[2]=angle
        rotor.keyframe_insert('rotation_euler',frame=f)
    animate_linear(rotor,'rotation_euler')
    for lane in range(2):
        ribbon(group,rotor,lane)
    bpy.context.view_layer.update()
    gleaming_marks(group)
    ice_stars(group,rotor)
    scene=bpy.context.scene
    scene.frame_start=1; scene.frame_end=FRAMES
    scene.render.fps=FPS; scene.render.fps_base=1
    scene.frame_set(1)
    return group


def export_fx(scene):
    """Serialize rotor-local meshes in Y-up coordinates; vertices already share the blade origin."""
    group=scene.collection.children.get('FrostFX') or bpy.data.collections['FrostFX']
    parts=[]
    for obj in group.objects:
        if obj.type!='MESH':
            continue
        data=obj.data
        data.calc_loop_triangles()
        part=dict(name=obj.name,kind=obj['frost_kind'],positions=[],indices=[])
        for v in data.vertices:
            x,y,z=v.co
            part['positions'].extend(round(value,6) for value in (x,z,-y))
        for tri in data.loop_triangles:
            part['indices'].extend(tri.vertices)
        if part['kind']=='sheet':
            part['lane']=obj['lane']
            uv=[None]*len(data.vertices)
            layer=data.uv_layers.active.data
            for loop in data.loops:
                uv[loop.vertex_index]=layer[loop.index].uv[:]
            part['uv']=[round(value,6) for coords in uv for value in coords]
        else:
            part.update(peak=obj['peak'],width=obj['width'],strength=obj['strength'],color=list(obj['frost_color']))
        parts.append(part)
    return dict(frames=FRAMES,fps=FPS,parts=parts)
