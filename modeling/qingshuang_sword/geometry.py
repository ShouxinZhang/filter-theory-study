"""Relief, stone-setting and repoussé tools for the Qingshuang front elevation."""
import math

import bmesh
import bpy
from mathutils import Vector


def create_materials():
    # Linear RGB. The pearl, metal and crystal planes catch different studio cards.
    recipes = {
        'gold': ('Gilded silver', (.83,.47,.16), .84,.225,.05),
        'palegold': ('Champagne edge', (.97,.74,.43), .77,.205,.02),
        'shadegold': ('Antique vermeil', (.40,.205,.071), .80,.285,0),
        'pearl': ('Mother of pearl', (.85,.84,.97), .23,.235,0),
        'silver': ('Polished frost silver', (.58,.66,.80), .82,.205,0),
        'shadow': ('Blue steel recess', (.14,.18,.29), .69,.26,0),
        'jade': ('Celadon', (.19,.67,.59), .24,.22,.025),
        'jade_light': ('Pale celadon lip', (.47,.87,.78), .25,.215,.045),
        'ice': ('Sapphire ice', (.035,.33,.91), .30,.145,.105),
        'ice_dark': ('Glacier heart', (.027,.099,.50), .38,.155,.065),
        'ice_light': ('Blue ice facet', (.26,.74,.99), .35,.18,.16),
        'edge': ('Ice edge', (.55,.90,1), .36,.16,.67),
        'frost': ('Snow crystal', (.83,.94,1), .33,.205,.56),
        'cloth': ('Pearl silk', (.62,.72,.94), .12,.30,0),
    }
    materials = {}
    for key,(name,rgb,metal,rough,glow) in recipes.items():
        mat=bpy.data.materials.new(name)
        mat.diffuse_color=(*rgb,1)
        mat.use_nodes=True
        shader=mat.node_tree.nodes.get('Principled BSDF')
        for prop,value in [('Base Color',(*rgb,1)),('Metallic',metal),('Roughness',rough),
                           ('Coat Weight',.27),('Coat Roughness',.15),
                           ('Emission Color',(*rgb,1)),('Emission Strength',glow)]:
            shader.inputs[prop].default_value=value
        if key in ('ice','ice_light','ice_dark','edge'):
            shader.inputs['Transmission Weight'].default_value=.18
            shader.inputs['IOR'].default_value=1.57
        if key in ('jade','jade_light','pearl'):
            shader.inputs['Subsurface Weight'].default_value=.09
            shader.inputs['Subsurface Scale'].default_value=.019
            shader.inputs['Thin Film Thickness'].default_value=235
            shader.inputs['Thin Film IOR'].default_value=1.35
        if key=='cloth':
            shader.inputs['Sheen Weight'].default_value=.46
        materials[key]=mat
    return materials


class Geometry:
    axis = 415.
    def __init__(self):
        self.mats=create_materials()
        self.active=None

    def group(self,name):
        collection=bpy.data.collections.get(name)
        if collection is None:
            collection=bpy.data.collections.new(name)
            bpy.context.scene.collection.children.link(collection)
        self.active=collection
        return collection

    @staticmethod
    def point(x,y,depth):
        return ((x-415.)*.01,-depth*.01,(665.-y)*.01)

    def mesh(self,name,verts,faces,mats,indices=None,smooth=False):
        data=bpy.data.meshes.new(name)
        data.from_pydata([self.point(*v) for v in verts],[],faces)
        for mat in mats:
            data.materials.append(self.mats[mat] if isinstance(mat,str) else mat)
        for i,poly in enumerate(data.polygons):
            if indices is not None: poly.material_index=indices[i]
            poly.use_smooth=smooth
        data.update()
        obj=bpy.data.objects.new(name,data)
        self.active.objects.link(obj)
        return obj

    @staticmethod
    def interpolate(knots,steps=6):
        rows=[Vector(row) for row in knots]
        path=[]
        for i,(b,c) in enumerate(zip(rows,rows[1:])):
            a,d=rows[max(i-1,0)],rows[min(i+2,len(rows)-1)]
            for k in range(steps):
                t=k/steps
                path.append(.5*(2*b+t*((-a+c)+t*((2*a-5*b+4*c-d)+t*(-a+3*b-3*c+d)))))
        return path+[rows[-1]]

    def stroke(self,name,knots,mat,height=.55):
        path=self.interpolate(knots)
        verts=[];faces=[]
        sides=16
        for i,(x,y,d,width) in enumerate(path):
            tangent=path[min(i+1,len(path)-1)]-path[max(i-1,0)]
            norm=math.hypot(tangent.x,tangent.y) or 1
            nx,ny=-tangent.y/norm,tangent.x/norm
            width=max(.03,width)
            for j in range(sides):
                a=math.tau*j/sides
                across=width*math.cos(a)
                relief=width*height*math.sin(a)
                verts.append((x+nx*across,y+ny*across,d+relief))
                if i:
                    n=(j+1)%sides
                    faces.append(((i-1)*sides+j,(i-1)*sides+n,i*sides+n,i*sides+j))
        faces.extend([tuple(reversed(range(sides))),tuple(range(len(verts)-sides,len(verts)))])
        return self.mesh(name,verts,faces,[mat],smooth=True)

    def lathe(self,name,levels,mat,sides=64):
        verts=[];faces=[]
        for i,(y,r,d) in enumerate(levels):
            for j in range(sides):
                a=math.tau*j/sides
                verts.append((self.axis+r*math.cos(a),y,d*math.sin(a)))
                if i:
                    k=(j+1)%sides
                    faces.append(((i-1)*sides+j,(i-1)*sides+k,i*sides+k,i*sides+j))
        faces.extend([tuple(reversed(range(sides))),tuple(range(len(verts)-sides,len(verts)))])
        return self.mesh(name,verts,faces,[mat],smooth=True)

    def jewel(self,name,x,y,w,h,base,relief,palette):
        # A kite-shaped table with triangular step cuts grows lighter near its point.
        contour=[(0,-1),(.72,-.36),(1,-.08),(.67,.28),(0,1),(-.67,.28),(-1,-.08),(-.72,-.36)]
        created=[]
        for side in (1,-1):
            verts=[]; faces=[]; indices=[]
            for scale,step in ((.95,-.18),(1,0),(.61,.62)):
                verts.extend((x+dx*w*scale,y+dy*h*scale,side*(base+relief*step)) for dx,dy in contour)
            verts.append((x-w*.07,y-h*.15,side*(base+relief)))
            for j in range(8):
                k=(j+1)%8
                faces.extend([(j,k,8+k,8+j),(8+j,8+k,16+k),(8+j,16+k,16+j),(16+j,16+k,24)])
                indices.extend([2,(0,2,1,1,0,1,2,0)[j],(1,0,1,0,1,0,2,1)[j],(2,0,1,1,1,0,2,0)[j]])
            faces.append(tuple(reversed(range(8))))
            indices.append(2)
            created.append(self.mesh(name+(' • obverse' if side==1 else ' • reverse'),verts,faces,palette,[idx%len(palette) for idx in indices]))
        return created

    def snow(self,name,x,y,radius,depth,mat):
        # Each ice fern consists of six radial keels and paired forward branches.
        verts=[];faces=[]
        def spur(ax,ay,bx,by,half):
            dx,dy=bx-ax,by-ay
            norm=math.hypot(dx,dy)
            nx,ny=-dy/norm,dx/norm
            i=len(verts)
            for f,w in ((0,.50),(.22,1),(.77,.75),(1,.035)):
                px=x+ax+f*dx; py=y+ay+f*dy
                verts.extend([(px+nx*w*half,py+ny*w*half,depth),
                              (px,py,depth+w*half*.6),(px-nx*w*half,py-ny*w*half,depth),
                              (px,py,depth-w*half*.5)])
            for k in range(3):
                for j in range(4):
                    n=(j+1)%4; root=i+k*4
                    faces.append((root+j,root+n,root+4+n,root+4+j))
            faces.extend([(i+3,i+2,i+1,i),(i+12,i+13,i+14,i+15)])
        for j in range(6):
            a=math.tau*j/6-math.pi*.5
            ux,uy=math.cos(a),math.sin(a)
            spur(0,0,radius*ux,radius*uy,radius*.065)
            for t,length in ((.35,.29),(.57,.245),(.77,.16)):
                for sign in (-1,1):
                    ang=a+sign*.87
                    startx=radius*t*ux;starty=radius*t*uy
                    spur(startx,starty,startx+radius*length*math.cos(ang),
                         starty+radius*length*math.sin(ang),radius*.045)
        return self.mesh(name,verts,faces,[mat])

    def orient_closed_meshes(self):
        # Correct reflected relief winding; leave open silk and light sheets intact.
        for obj in bpy.context.scene.objects:
            if obj.type!='MESH': continue
            bm=bmesh.new()
            bm.from_mesh(obj.data)
            if all(edge.is_manifold for edge in bm.edges):
                bmesh.ops.recalc_face_normals(bm,faces=bm.faces)
                bm.to_mesh(obj.data)
            bm.free()


def tint_crystals(g):
    """Glacial colour zoning baked to glTF-compatible vertex colour attributes."""
    for obj in bpy.context.scene.objects:
        stone=obj.name.startswith(('Sapphire |','Glacier |','Crown crystal','Pommel gem'))
        if not stone or obj.type!='MESH': continue
        data=obj.data
        heights=[v.co.z for v in data.vertices]
        bot,top=min(heights),max(heights)
        blade=obj.name.startswith('Glacier |')
        colors=data.color_attributes.new(name='Ice zoning',type='FLOAT_COLOR',domain='CORNER')
        for poly in data.polygons:
            original=data.materials[poly.material_index]
            rgb=original.diffuse_color
            for loop in poly.loop_indices:
                coord=data.vertices[data.loops[loop].vertex_index].co
                t=(coord.z-bot)/max(1e-8,top-bot)
                if blade:
                    value=.16+.27*(1-t)+.12*(.5+.5*math.sin(t*30+coord.x*20))
                    color=tuple((1-value)*rgb[k]+value*(.27,.76,1)[k] for k in range(3))
                else:
                    glow=max(0,1-t)**2
                    topglint=max(0,(t-.73)/.27)
                    sapphire=(.008+.30*rgb[0],.047+.30*rgb[1],min(1,.59+.6*rgb[2]))
                    color=tuple(sapphire[k]*(1-glow)*(1-.6*topglint)+(.23,.85,1)[k]*glow+
                                (.44,.77,1)[k]*.6*topglint for k in range(3))
                colors.data[loop].color=(*color,1)
        for i,old in enumerate(list(data.materials)):
            label=old.name+' | zoned '+('blade' if blade else 'jewel')
            mat=bpy.data.materials.get(label)
            if mat is None:
                mat=old.copy();mat.name=label
                tree=mat.node_tree
                attr=tree.nodes.new('ShaderNodeVertexColor');attr.layer_name=colors.name
                shader=tree.nodes.get('Principled BSDF')
                shader.inputs['Base Color'].default_value=(1,1,1,1)
                tree.links.new(attr.outputs['Color'],shader.inputs['Base Color'])
                if not blade:
                    shader.inputs['Emission Color'].default_value=(.008,.09,.76,1)
                    shader.inputs['Emission Strength'].default_value=.30
                    shader.inputs['Roughness'].default_value=.105
                    shader.inputs['Metallic'].default_value=.43
            data.materials[i]=mat
