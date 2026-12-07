"""Build or render Qingshuang. Usage: blender -b -P build.py -- build|proof|stills|movie OUTPUT."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from geometry import Geometry, tint_crystals

def setup_gpu(scene):
    prefs=bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type='OPTIX'
    prefs.refresh_devices()
    devices=[]
    for dev in prefs.devices:
        dev.use=dev.type=='OPTIX'
        if dev.use: devices.append(dev.name)
    if not devices:
        raise RuntimeError('Cycles OptiX GPU unavailable')
    scene.render.engine='CYCLES'
    scene.cycles.device='GPU'
    scene.cycles.use_denoising=True
    scene.cycles.samples=48
    scene.cycles.max_bounces=7
    scene.cycles.transparent_max_bounces=12
    scene.cycles.adaptive_threshold=.023
    scene['Render device']='OptiX / '+', '.join(devices)
    print(scene['Render device'],flush=True)

def track(obj,target):
    obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()

def studio(g,scene):
    group=g.group('Studio')
    def area(name,loc,aim,color,power,w,h):
        lamp=bpy.data.lights.new(name,'AREA')
        lamp.shape='RECTANGLE'; lamp.size=w; lamp.size_y=h
        lamp.energy=power; lamp.color=color
        obj=bpy.data.objects.new(name,lamp);group.objects.link(obj)
        obj.location=loc;track(obj,aim)
    area('Silk | ivory key',(-3.8,-5,7),(0,0,2.3),(1,.91,.80),540,4,8)
    area('Ice | broad return',(3,-3,1.5),(0,0,1),(.56,.80,1),380,2.4,10)
    area('Moon | silver rim',(-3,1.5,1.2),(0,0,2),(.48,.78,1),630,2.2,12)
    area('Amber | narrow rim',(2,2,6),(0,0,3.5),(1,.80,.55),395,2,4.5)
    area('Reflection | blade card',(-2,-3,-4),(0,0,-3.6),(.70,.86,1),280,1.2,6.5)
    area('Reflection | gemstone',(.75,-4.6,5),(0,0,3.1),(1,.98,.91),95,.58,3.7)
    world=bpy.data.worlds.new('Blue hour')
    world.use_nodes=True
    world.node_tree.nodes['Background'].inputs[0].default_value=(.28,.36,.47,1)
    world.node_tree.nodes['Background'].inputs[1].default_value=.35
    scene.world=world
    mat=bpy.data.materials.new('Night blue | studio cyclorama')
    mat.use_nodes=True
    tree=mat.node_tree
    tree.nodes.clear()
    coord=tree.nodes.new('ShaderNodeTexCoord')
    dist=tree.nodes.new('ShaderNodeVectorMath');dist.operation='DISTANCE'
    tree.links.new(coord.outputs['Window'],dist.inputs[0])
    dist.inputs[1].default_value=(.47,.56,0)
    ramp=tree.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color=(.056,.115,.153,1)
    ramp.color_ramp.elements[1].position=.79
    ramp.color_ramp.elements[1].color=(.004,.010,.025,1)
    tree.links.new(dist.outputs['Value'],ramp.inputs[0])
    em=tree.nodes.new('ShaderNodeEmission')
    tree.links.new(ramp.outputs[0],em.inputs[0])
    output=tree.nodes.new('ShaderNodeOutputMaterial')
    tree.links.new(em.outputs[0],output.inputs[0])
    wall=g.mesh('Cyclorama',[(-6500,-3500,-600),(6500,-3500,-600),(6500,4400,-600),(-6500,4400,-600)],[(0,1,2,3)],[mat])
    for attr in ('visible_shadow','visible_diffuse','visible_glossy','visible_transmission','visible_volume_scatter'):
        setattr(wall,attr,False)
    wall.hide_select=True
    def ortho(name,aim,angle,scale,rise):
        c=bpy.data.cameras.new(name);c.type='ORTHO';c.ortho_scale=scale
        obj=bpy.data.objects.new(name,c);group.objects.link(obj)
        a=math.radians(angle);obj.location=(aim[0]+17*math.sin(a),-17*math.cos(a),aim[2]+rise)
        track(obj,aim)
        return obj
    scene.camera=ortho('Front elevation',(.12,0,.02),0,14.22,0)
    ortho('Cloud guard',(.0,0,2.99),32,3.82,.47)
    glowtree=bpy.data.node_groups.new('Frost | optical diffusion','CompositorNodeTree')
    scene.compositing_node_group=glowtree
    glowtree.interface.new_socket(name='Image',in_out='OUTPUT',socket_type='NodeSocketColor')
    layers=glowtree.nodes.new('CompositorNodeRLayers');glow=glowtree.nodes.new('CompositorNodeGlare')
    glow.inputs['Type'].default_value='Fog Glow';glow.inputs['Threshold'].default_value=1.65
    glow.inputs['Strength'].default_value=.36;glow.inputs['Size'].default_value=.36
    end=glowtree.nodes.new('NodeGroupOutput')
    glowtree.links.new(layers.outputs['Image'],glow.inputs['Image'])
    glowtree.links.new(glow.outputs['Image'],end.inputs['Image'])

def size(scene,width,height):
    scene.render.resolution_x=width; scene.render.resolution_y=height
    scene.render.resolution_percentage=100

def build(out):
    import body,hilt,frost
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    setup_gpu(scene)
    g=Geometry()
    body.build(g);hilt.build(g)
    body.ice_inclusions(g);tint_crystals(g)
    g.orient_closed_meshes()
    frost.build(g)
    studio(g,scene)
    scene.frame_start=1; scene.frame_end=96; scene.frame_set(1)
    scene.render.fps=24;scene.render.fps_base=1
    scene.render.image_settings.color_mode='RGB'
    scene.render.image_settings.file_format='PNG'
    size(scene,640,1280)
    scene.render.filepath='//frames/frost_'
    scene.view_settings.view_transform='AgX'
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                area.spaces.active.region_3d.view_perspective='CAMERA'
                area.spaces.active.overlay.show_overlays=False
                area.spaces.active.shading.color_type='MATERIAL'
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'Qingshuang.blend'))

def render(mode,out):
    bpy.ops.wm.open_mainfile(filepath=str(out/'Qingshuang.blend'))
    scene=bpy.context.scene
    setup_gpu(scene)
    if mode=='movie':
        size(scene,640,1280)
        scene.cycles.samples=28
        scene.render.use_persistent_data=True
        dest=out/'frames';dest.mkdir(exist_ok=True)
        scene.render.filepath=str(dest/'frost_')
        bpy.ops.render.render(animation=True)
        return
    for camera,w,h,frame,file in [('Front elevation',940,2120,17,'01-elevation'),('Cloud guard',1320,1240,7,'02-cloud-guard')]:
        scene.camera=bpy.data.objects[camera]
        size(scene,w,h)
        scene.frame_set(frame)
        scene.cycles.samples=80
        prefix=''
        if mode=='proof':
            scene.render.resolution_percentage=41; scene.cycles.samples=16;prefix='proof-'
        scene.render.filepath=str(out/(prefix+file+'.png'))
        bpy.ops.render.render(write_still=True)

if __name__=='__main__':
    mode,target=sys.argv[sys.argv.index('--')+1:]
    out=Path(target).resolve();out.mkdir(parents=True,exist_ok=True)
    if mode=='build': build(out)
    elif mode in ('proof','stills','movie'): render(mode,out)
    else: raise ValueError(mode)
