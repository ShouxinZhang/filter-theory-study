"""Double-sided reliefs of the Qingshuang crossguard, traced in the front elevation.

The drawing grid is a 2x enlargement of the reference crop at (250, 250).
The centreline falls at 330 on that grid; relief depths are original image units.
"""
import math

AXIS = 330.0
# Width across the plume and height above its perimeter. The slightly off-centre
# ridge catches a narrow highlight, while the opposite side retains a broad curved face.
SECTION = [(-1, 0), (-.93,.34), (-.73,.66), (-.47,.85), (-.19,1.0),
           (.01,.97), (.27,.85), (.57,.67), (.80,.47), (.95,.24), (1,0)]


def drawing(x, y, depth):
    return (250 + .5*x, 250 + .5*y, depth)


def sample(knots):
    path = []
    for i in range(len(knots)-1):
        a, b = knots[max(0, i-1)], knots[i]
        c, d = knots[i+1], knots[min(len(knots)-1,i+2)]
        for n in range(7):
            t = n/7
            path.append(tuple(.5*(2*b[j] + (c[j]-a[j])*t
                                  + (2*a[j]-5*b[j]+4*c[j]-d[j])*t*t
                                  + (3*b[j]-3*c[j]+d[j]-a[j])*t*t*t)
                              for j in range(3)))
    return path+[knots[-1]]


def carve(g, name, knots, material, level, rise, *, bevel=None, stripe=None, twin=True):
    """Closed sculpted leaf with a continuous rim shared by both sides."""
    path = sample(knots)
    mats = [material]
    if bevel:
        mats.append(bevel)
    if stripe:
        mats.append(stripe)
    # Perimeter traverses the crown and then the reverse crown in the other direction.
    profile = [(w,h,1) for w,h in SECTION] + [(w,h,-1) for w,h in SECTION[::-1]]
    sides = len(profile)
    for mirror in ((1,-1) if twin else (1,)):
        verts, faces, ids = [], [], []
        for i,(x,y,width) in enumerate(path):
            prev = path[max(0,i-1)]
            nxt = path[min(len(path)-1,i+1)]
            dx,dy = nxt[0]-prev[0],nxt[1]-prev[1]
            length = max(.001,math.hypot(dx,dy))
            nx,ny = -dy/length, dx/length
            width = max(.10,width)
            # Round off the depth at a pointed tip without lifting it off its parent.
            nose = min(1.0, max(.12,width/6))
            for across, high, sign in profile:
                px=x+nx*width*across
                py=y+ny*width*across
                depth=sign*nose*(level*(.28+.72*high**.5)+rise*high)
                verts.append(drawing(AXIS + mirror*(px-AXIS),py,depth))
            if i==0:
                continue
            for j in range(sides):
                base=(i-1)*sides
                k=(j+1)%sides
                face=(base+j,base+k,base+sides+k,base+sides+j)
                faces.append(face if mirror>0 else face[::-1])
                edge=min(abs(profile[j][0]),abs(profile[k][0]))
                ridge=(profile[j][0]+profile[k][0])*.5
                if bevel and edge>.92:
                    ids.append(1)
                elif stripe and -.30<ridge<-.15:
                    ids.append(len(mats)-1)
                else:
                    ids.append(0)
        start=tuple(range(sides-1,-1,-1))
        end=tuple(range(len(verts)-sides,len(verts)))
        faces.extend((start,end) if mirror>0 else (start[::-1],end[::-1]))
        ids.extend([0,0])
        g.mesh(f'{name} · {"R" if mirror>0 else "L"}' if twin else name,
               verts,faces,mats,ids,True)


def build(g):
    g.group('02 | Nimbus wings · 镂云剑格')
    # These deep beds touch both the axial socket and each outer cloud. The
    # separate volutes leave an open crescent beneath each jade wing.
    carve(g,'Silver wing bed',[(335,254,6),(369,219,20),(418,191,25),(481,190,25),
         (536,209,22),(582,202,13),(607,173,.3)],'silver',1.4,7,bevel='palegold')
    carve(g,'Wing underside | porcelain lip',[(405,213,.4),(439,201,12),(495,204,17),
         (553,222,16),(587,222,10),(609,202,.3)],'pearl',3,6)
    carve(g,'Cloud crown | outer cushion',[(514,186,3),(552,178,17),(580,156,28),
         (594,152,23),(609,160,21),(611,182,12),(589,201,3)],'pearl',2,9)
    carve(g,'Celadon wing | waterline',[(342,246,.3),(377,211,9),(410,187,14),
         (455,174,19),(495,177,21),(537,193,23),(569,191,20),(589,172,11),
         (595,151,.3)],'jade',6,11,bevel='jade_light')
    carve(g,'Celadon wing | curling foam',[(442,178,.25),(467,172,3.8),(488,180,6),
         (496,194,5),(489,202,3.2),(477,202,.25)],'jade_light',13.4,3.0)
    carve(g,'Outer cloud | turned-over rim',[(514,165,.4),(542,171,7.5),(566,169,11),
         (575,151,13),(569,134,13),(553,126,14),(540,128,13),(535,139,9),
         (544,143,.4)],'pearl',10,8.2)
    carve(g,'Outer cloud | high lobe',[(531,140,1),(540,123,13),(557,117,14),
         (578,123,13),(588,139,10),(586,159,.4)],'pearl',3,8)
    carve(g,'Outer cloud | miniature pearl curl',[(546,156,.4),(557,161,4.8),
         (568,158,4.9),(568,151,3.5),(563,148,1.0)],'pearl',13.5,3)
    # Frost flames rise behind the outer cloud layer and narrow into a single tip.
    carve(g,'Frost plume | upward crescent',[(389,165,.3),(403,139,13),(422,117,23),
         (454,96,24),(480,75,18),(488,51,11),(483,30,4.5),(478,17,.25)],
         'ice_light',1.1,8.0,bevel='edge')
    carve(g,'Frost plume | nacre inner barb',[(391,165,.3),(405,138,7),(429,118,9),
         (457,106,10),(475,96,5),(481,81,.25)],'pearl',6,5)
    carve(g,'Frost plume | forked fine vein',[(428,110,.2),(452,91,3.3),(472,73,3.1),
         (481,54,2),(481,40,.2)],'edge',7,2.8)
    # Inner high cloud nestles between the blue central stone and the outer lobe.
    carve(g,'High cloud | three convex lobes',[(388,166,3),(399,150,15),(414,135,18),
         (435,129,16),(458,133,13),(480,140,10),(504,148,.25)],'pearl',6,8)
    carve(g,'High cloud | inward curl',[(395,165,.3),(407,147,9),(425,137,10),
         (444,139,10),(451,149,8),(443,157,7),(432,155,4.2),(434,149,.3)],'pearl',12,6.7)
    carve(g,'Cloud | basal carved scroll',[(363,272,.4),(381,245,8),(399,225,12),
         (427,212,13),(453,214,14),(476,229,14),(483,247,13),(478,260,11),
         (464,265,10),(454,260,8),(454,250,5),(461,246,.4)],'silver',6,7.7,bevel='pearl')
    carve(g,'Cloud | gilt calyx',[(342,260,.4),(351,233,8),(371,202,12),
         (397,179,14),(430,166,11),(456,165,.3)],'silver',10,9,bevel='palegold')
    carve(g,'Cloud | nacre calyx ridge',[(348,243,.3),(368,208,4.6),(390,188,5.5),
         (416,176,4),(447,166,.2)],'pearl',15.7,4.0)
    g.group('03 | Sapphire and snow rosette · 冰心')
    g.lathe('Socket | chased silver collet',
            [(259,18,12),(262,24,14),(267,26,14),(272,23,13),(278,18,12),
             (298,13,11),(325,22,12),(351,16,11),(378,12,10),(405,15,10)],'silver')
    carve(g,'Stone seat | open upper sepals',[(357,135,1),(363,109,10),(373,91,13),
         (389,76,12),(405,65,8),(413,52,.3)],'silver',3,7,bevel='pearl')
    g.jewel('Stone seat | champagne lip',415,323.5,29.0,50.7,12,9,
            ['silver','palegold','shadow'])
    g.jewel('Sapphire | glacial spear facet',415,324.9,21.8,36.0,22.5,13,
            ['ice','ice_light','ice_dark'])
    carve(g,'Mount | tapered shoulders',[(331,34,.25),(342,64,8),(355,96,9),
         (376,132,8),(384,152,5),(378,172,.3)],'pearl',14,6.7,bevel='palegold')
    carve(g,'Mount | lower bright claw',[(331,231,.35),(345,211,4.2),(361,186,4.6),
         (371,161,2.7),(375,150,.2)],'palegold',17,5.5)
    g.jewel('Blue enamel | under snowflake',415,388.5,25.5,32,14,6,
            ['ice_dark','ice','shadow'])
    carve(g,'Star mount | outward spear',[(333,298,.3),(350,283,7),(371,272,10),
         (394,269,7),(424,272,.25)],'palegold',19,6,bevel='silver')
    carve(g,'Star mount | summit',[(336,274,.3),(345,253,3),(355,240,5),
         (371,229,.3)],'silver',17.7,4,bevel='pearl')
    # The two nested, forked knees frame the blue glass blade. A central spear
    # and the thin secondary point repeat its diamond section.
    carve(g,'Throat | interior silver panel',[(347,297,2),(369,309,11),(382,335,16),
         (381,367,15),(386,389,13),(401,404,8),(410,403,.3)],'silver',5,7.5,bevel='palegold')
    carve(g,'Throat | lower staggered fang',[(377,325,.3),(373,356,5),
         (373,388,9),(379,409,12),(391,426,7),(397,448,.3)],
         'pearl',9,6,bevel='palegold')
    carve(g,'Throat | deep blue inset',[(331,466,.3),(343,439,6),(353,414,11),
         (366,399,8),(382,383,.3)],'ice_dark',9,4,bevel='silver')
    carve(g,'Throat | downward silver spear',[(428,312,.25),(408,307,5),
         (385,310,10),(364,329,12),(349,357,13),(339,390,12),
         (333,430,9),(330,466,.25)],'silver',14,9.1,bevel='palegold')
    carve(g,'Throat | upper lip',[(346,361,.3),(358,326,6),(381,303,9),
         (406,298,8),(428,312,.3)],'pearl',18.5,5,bevel='silver')
    carve(g,'Throat | gilded split shoe',[(407,403,.25),(397,424,7.2),
         (382,446,8),(371,462,4.8),(368,456,.25)],'palegold',12,5.3)
    carve(g,'Throat | long paired tenon',[(372,440,.4),(369,462,6.9),
         (352,487,7.5),(340,519,6.2),(332,557,3.7),(330,593,.25)],
         'silver',9.4,5.6,bevel='palegold')
    g.snow('GuardSnow | obverse',415,388,29.0,29.5,'frost')
    g.snow('GuardSnow | reverse',415,388,29.0,-29.5,'frost')
