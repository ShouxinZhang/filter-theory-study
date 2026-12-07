"""Qingshuang's ice blade, wrapped nacre grip, lotus crown and free silk."""
from math import cos, pi, sin, hypot

AXIS = 415.0
TAU = 2*pi

# y, half-breadth, centre ridge height in reference-pixel coordinates.
BLADE = [(398, 28, 8.5), (466, 34, 10), (536, 32, 10), (715, 31.5, 9.8),
         (909, 31, 9.4), (1090, 29, 8.4), (1177, 24, 7), (1229, 18.3, 5.2),
         (1272, 11, 3.2), (1301, 3.5, 1.2), (1312, .14, .14)]
PROFILE = [(-1, 0), (-.88,.32), (-.67,.54), (-.57,.615), (-.21,.88),
           (0,1), (.21,.88), (.57,.615), (.67,.54), (.88,.32), (1,0)]


def interpolate(stops, x):
    for a, b in zip(stops,stops[1:]):
        if a[0] <= x <= b[0]:
            t = (x-a[0]) / (b[0]-a[0])
            return tuple(v+(w-v)*t for v,w in zip(a[1:],b[1:]))
    return stops[-1][1:] if x > stops[-1][0] else stops[0][1:]


def surface(fraction, y, face=1, offset=.32):
    width, depth = interpolate(BLADE,y)
    ridge, = interpolate(PROFILE,fraction)
    return (AXIS+fraction*width, y, face*(ridge*depth+offset))


def ice_blade(g):
    g.group('青霜冰刃')
    contour = PROFILE + [(x,-d) for x,d in PROFILE[-2:0:-1]]
    materials = ['edge','ice_light','silver','ice','ice_dark']
    front = [0,1,2,3,4,3,3,2,1,0]
    bands = front + front[::-1]
    count = len(contour)
    verts,faces,ids = [],[],[]
    for i,(y,w,d) in enumerate(BLADE):
        verts.extend((AXIS+w*x, y, d*z) for x,z in contour)
        if i:
            for j in range(count):
                k=(j+1)%count
                faces.append(((i-1)*count+j,(i-1)*count+k,i*count+k,i*count+j))
                ids.append(bands[j])
    faces.extend([tuple(reversed(range(count))),tuple(range(len(verts)-count,len(verts)))])
    ids.extend([3,0])
    g.mesh('Glacier | paired cutting planes and deep azure spine',verts,faces,materials,ids)
    # Each section of the slender inlaid frost vine follows the relief of the blade.
    for face in (1,-1):
        for i,(a,b,phase) in enumerate([(471,716,.32),(676,932,1.55),(902,1145,3.65),(1102,1286,-.16)]):
            paths = []
            for j in range(18):
                t=j/17
                y=a+(b-a)*t
                x=.55*sin(t*3.9+phase)
                w=.10+1.22*sin(pi*t)**.85
                paths.append((*surface(x,y,face),w))
            g.stroke(f'Icevine | trunk {i+1} {face:+d}',paths,'frost',height=.32)
            for j in (4,8,12):
                t=j/17
                y=a+(b-a)*t
                f=.55*sin(t*3.9+phase)
                toward=1 if cos(t*3.9+phase)>0 else -1
                side=[(f,y,.1),(f+toward*.07,y-3,1.1),(f+toward*.18,y-10,.72),
                      (f+toward*.22,y-20,.1)]
                g.stroke(f'Icevine | barb {i}.{j} {face:+d}',
                         [(*surface(x,h,face,.65),w) for x,h,w in side], 'ice_light',height=.38)
        # Fine slivers lie inside the blue bevels, with alternating lengths and widths.
        for i in range(15):
            y=511+48*i+10*sin(i*2.3)
            sign=(-1)**i
            a=.70*sign
            corners=[surface(a,y-9,face,.5),surface(.65*sign,y+3,face,.5),
                     surface(.72*sign,y+14,face,.5),surface(.77*sign,y-1,face,.5)]
            g.mesh(f'Frost glint | {i+1:02} {face:+d}',corners,[(0,1,2),(0,2,3)],
                   ['ice_light','edge'],[0,1])
        snowfields=[(592,17.5,.04),(639,7.8,.03),(711,7.3,-.19),(750,17.9,.03),
                    (863,8.9,.13),(983,17.2,-.05),(1146,9.6,-.02)]
        for i,(y,r,offset) in enumerate(snowfields,1):
            x,_,z=surface(offset,y,face,1.35)
            label=f'FrostMark_{i:02d}' if face==1 else f'ReverseFlake_{i:02d}'
            g.snow(label,x,y,r,z,'frost')


def revolving_band(g,name,start,end,radius,turns,width,material,phase=0):
    """A continuous shallow metal ribbon attached to the cylindrical grip."""
    vertices,faces=[],[]
    rings=96
    rows=8
    for i in range(rings+1):
        t=i/rings
        a=TAU*turns*t+phase
        taper=.24+.76*min(1,t*12,(1-t)*12)
        r=radius(t)
        for j in range(rows):
            v=TAU*j/rows
            rr=r+sin(v)*width*.32*taper
            vertices.append((AXIS+rr*cos(a),start+(end-start)*t+cos(v)*width*taper,
                             rr*.89*sin(a)))
            if i:
                k=(j+1)%rows
                faces.append(((i-1)*rows+j,(i-1)*rows+k,i*rows+k,i*rows+j))
    faces.extend([tuple(reversed(range(rows))),tuple(range(len(vertices)-rows,len(vertices)))])
    return g.mesh(name,vertices,faces,[material],smooth=True)


def silk(g,name,controls):
    verts,faces,slots=[],[],[]
    row=[]
    for i in range(len(controls)-1):
        a=controls[max(i-1,0)]; b=controls[i]; c=controls[i+1]; d=controls[min(i+2,len(controls)-1)]
        for j in range(8):
            t=j/8
            row.append([.5*(2*p+(-o+q)*t+(2*o-5*p+4*q-r)*t*t+
                         (-o+3*p-3*q+r)*t*t*t) for o,p,q,r in zip(a,b,c,d)])
    row.append(controls[-1])
    cross=[-1.,-.92,-.64,-.32,0,.32,.64,.92,1.]
    n=len(cross)
    for i,(x,y,z,width,twist) in enumerate(row):
        v=row[min(i+1,len(row)-1)]
        u=row[max(0,i-1)]
        dx=v[0]-u[0];dy=v[1]-u[1];length=max(.01,hypot(dx,dy))
        t=i/(len(row)-1)
        for j,k in enumerate(cross):
            ww=k*max(.2,width)
            # Fine, lengthwise pleats; torsion turns the outer tail through edge-on.
            pleat=width*.14*(1-k*k)*cos(k*3*pi+t*2)
            verts.append((x-ww*cos(twist)*dy/length,
                          y+ww*cos(twist)*dx/length,
                          z+ww*sin(twist)+pleat))
            if i and j:
                cur=i*n+j
                faces.append((cur-n-1,cur-1,cur,cur-n))
                slots.append(1 if j in (1,n-1) else 0)
    return g.mesh('Silk | '+name,verts,faces,['cloth','pearl'],slots,True)


def grip(g):
    g.group('白玉握柄与飘带')
    g.lathe('Grip | inscribed nacre cylinder',
            [(99,11,10),(111,17,15),(127,19,17),(153,19.5,17.6),
             (202,19,17),(232,19.8,17.8),(249,21,19),(264,20,18),(279,16,14)],'pearl')
    # Very low-relief crossing brocade on the lower half of the grip.
    for direction in (-1,1):
        for k in range(5):
            revolving_band(g,f'Guilloche | {direction} {k}',161,244,lambda t:19.5+.65*t,
                           direction*.65,.58,'silver' if direction>0 else 'pearl',k*TAU/5)
    for k in range(4):
        data=[(-.55,20,.12),(-.13,14,.95),(.3,9,1.4),(.43,2,1.2),
              (.20,-2,.95),(-.14,-1,.80),(-.23,2,.60),(-.1,5,.12)]
        knots=[]
        for a,dy,w in data:
            a+=k*TAU/4+.2
            knots.append((AXIS+19.6*cos(a),153+dy,17.9*sin(a),w))
        g.stroke(f'Grip | carved ruyi curl {k}',knots,'silver',height=.36)
    for y,r,mat in [(112,23,'gold'),(121,21,'palegold'),(247,22,'gold'),
                    (256,22,'silver'),(268,24,'palegold')]:
        g.lathe(f'Collar | {y}',
                [(y-3,r-2,(r-2)*.89),(y-2,r,r*.89),(y,r+1,(r+1)*.89),
                 (y+2,r,r*.89),(y+3,r-2,(r-2)*.89)],mat)
    revolving_band(g,'Wrap | upper slant',117,143,lambda t:19.7,1.,2.7,'gold',-.12)
    revolving_band(g,'Wrap | lower slant',199,247,lambda t:19.8+t,1.24,2.2,'gold',.24)
    silk(g,'long frost-white streamer',
         [(434,126,6,1.,.3),(445,139,9,4,.48),(466,158,7,4,-.16),
          (498,168,6,6,.2),(532,177,3,9,.68),(554,195,-1,11,.96),
          (561,215,-3,11,1.21),(558,237,-1,10,.43),(549,255,5,6,-.20),(537,265,8,.32,-.45)])
    silk(g,'outside fork of the long streamer',
         [(497,169,5,.3,-.2),(524,175,4,3,-.12),(551,184,3,4,.24),
          (567,199,-1,5,.45),(573,215,1,3,.61),(568,225,3,.3,.3)])
    silk(g,'short folded streamer',
         [(434,126,9,1,.1),(445,143,10,4,.33),(452,160,10,7,.48),
          (451,184,8,8,.23),(454,203,6,10,.05),(461,215,4,10,.4),(471,221,2,.5,.4)])
    g.stroke('Silk | knot at collar',[(434,125,7,1),(440,129,10,4),(442,133,12,3.6),
             (439,136,9,.3)],'ice_light',height=.75)


def crown(g):
    g.group('花冠剑首')
    g.lathe('Pommel | jade pearl',
            [(76,3,3),(79,11,11),(85,17.5,17.5),(92,20,20),(99,19.5,19.5),
             (106,15.6,15.6),(111,8,8),(112,2,2)],'jade_light')
    g.lathe('Pommel | flared gold seat',
            [(109,13,12),(110,18,16),(113,22,18.7),(116,21,18),(119,17,15)],'gold')
    g.jewel('Lotus | glacier bud',AXIS,53,15.5,24.8,4,9,['ice','ice_light','ice_dark'])
    # Stacked curled petals make a freestanding flower crown seen from either side.
    paths=[
       ('central gold calyx',[(415,83,.3),(424,72,4),(430,56,4.6),(435,40,4.3),
                              (431,29,4),(420,24,3.3),(415,16,.4)],'gold',6),
       ('snow outer calyx',[(415,79,.4),(427,68,4),(436,53,4.5),(440,40,4),
                            (436,29,3),(424,22,3.2),(415,12,.3)],'pearl',2),
       ('spreading lotus petal',[(416,83,.4),(430,83,6),(447,80,7.4),(458,69,6.2),
                                 (458,57,4.6),(448,52,3.8),(440,57,1.1)],'pearl',6),
       ('recurved outer petal',[(421,86,.5),(434,89,4.5),(452,85,4.7),(464,73,3.6),
                               (466,62,.4)],'silver',1),
       ('channeled petal lip',[(421,82,.4),(433,81,2.8),(446,75,3.7),(449,64,2.8),
                               (443,57,2.4),(437,59,.3)],'palegold',11),
       ('heart scroll',[(418,82,.3),(423,73,4.2),(429,68,4.8),(437,69,3.9),
                        (439,76,2.3),(435,80,.3)],'gold',13),
    ]
    for label,path,mat,depth in paths:
        for side in (-1,1):
            for sign in (-1,1):
                knots=[(AXIS+side*(x-AXIS),y,sign*depth,w) for x,y,w in path]
                g.stroke(f'Crown | {label} {side:+} {sign:+}',knots,mat,height=.62)
    g.lathe('Pommel | upper bezel',
            [(75,7,7),(77,12,11),(79,14,13),(81,12,11),(82,10,10)],'palegold')


def build(g):
    ice_blade(g)
    grip(g)
    crown(g)


def ice_inclusions(g):
    """Fine crystalline fractures set beneath the silver border of each cutting plane."""
    import random
    rng=random.Random(4912)
    g.group('青霜冰刃')
    verts=[]; faces=[]
    def vein(points, side):
        for (x,y,width),(tx,ty,tw) in zip(points,points[1:]):
            i=len(verts)
            for f,h,w in ((x,y,width),(tx,ty,tw)):
                span,_=interpolate(BLADE,h)
                for sign in (-1,1):
                    verts.append(surface(f+sign*w/max(1,span),h,side,.28))
            faces.append((i,i+1,i+3,i+2))
    for face in (1,-1):
        for side in (1,-1):
            for i in range(23):
                y=505+i*31+rng.uniform(-12,12)
                x=side*rng.uniform(.49,.86)
                branch=[(x,y,.078),(x-side*.07,y+5,.43),(x-side*.02,y+11,.50),
                        (x-side*.21,y+27,.22),(x-side*.32,y+37,.04)]
                vein(branch,face)
                vein([branch[2],(x+side*.04,y+16,.27),(x+side*.11,y+17,.04)],face)
    g.mesh('Crystalline lattice | inclusions in both bevels',verts,faces,['edge'])
