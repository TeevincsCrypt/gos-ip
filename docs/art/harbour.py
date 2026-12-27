# The harbour artwork used on the site, built from code with Blender (pip install bpy).
# python harbour.py 2560 1600 56 "$PWD/harbour.png"          the headland view
# python harbour.py 2400 1350 48 "$PWD/lighthouse.png" close  the lighthouse view
import bpy,sys,math,numpy as np
from mathutils import Vector,Matrix
W,H,S,OUT=int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]),sys.argv[4]
rng=np.random.default_rng(11)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene;col=sc.collection
def lin(h):
    c=[int(h[i:i+2],16)/255 for i in(1,3,5)];return [x/12.92 if x<=.04045 else((x+.055)/1.055)**2.4 for x in c]+[1]
# ---------- noise
P=rng.permutation(256);P=np.concatenate([P,P,P])
def vn(x,y):
    xi,yi=np.floor(x).astype(int),np.floor(y).astype(int);xf,yf=x-xi,y-yi
    u,v=xf*xf*xf*(xf*(xf*6-15)+10),yf*yf*yf*(yf*(yf*6-15)+10);xi&=255;yi&=255
    g=lambda a,b:P[P[a&255]+(b&255)]/255
    return (g(xi,yi)*(1-u)+g(xi+1,yi)*u)*(1-v)+(g(xi,yi+1)*(1-u)+g(xi+1,yi+1)*u)*v
def fbm(x,y,o=5):
    s=0;a=.5
    for _ in range(o):s=s+a*(vn(x,y)-.5);x,y,a=x*2.03+17.1,y*2.03+9.7,a*.5
    return s*2
def G(x,y,cx,cy,rx,ry):return np.exp(-((x-cx)/rx)**2-((y-cy)/ry)**2)
def ground(x,y):
    z=4.1-.092*y+7.6*G(x,y,-31,40,21,19)+5.2*G(x,y,36,38,17,17)+1.2*G(x,y,-9,9,9,7)
    z=z+fbm(x*.05,y*.05)*1.5+fbm(x*.25,y*.25,3)*.18
    return z-np.maximum(0,y-52)*.25
def pathd(x,y):
    c=-1.5+4.2*np.sin(y*.1+.2)+.02*y;return np.abs(x-c)/(.6+.016*y)
# ---------- materials with aerial fog
def mat(name,base,rough=.9,var=None,trans=0,node=None,spec=.2):
    m=bpy.data.materials.new(name);m.use_nodes=True;t=m.node_tree;n=t.nodes;L=t.links;n.clear()
    b=n.new('ShaderNodeBsdfPrincipled');b.inputs['Roughness'].default_value=rough;b.inputs['Specular IOR Level'].default_value=spec
    b.inputs['Base Color'].default_value=lin(base)
    if var:
        # colour varies per instance and in broad patches
        oi=n.new('ShaderNodeObjectInfo');ge=n.new('ShaderNodeNewGeometry');no=n.new('ShaderNodeTexNoise');no.inputs['Scale'].default_value=.16
        L.new(ge.outputs['Position'],no.inputs['Vector']);ad=n.new('ShaderNodeMath');ad.operation='MULTIPLY_ADD'
        L.new(oi.outputs['Random'],ad.inputs[0]);ad.inputs[1].default_value=.45;mu=n.new('ShaderNodeMath');mu.operation='MULTIPLY';mu.inputs[1].default_value=.6
        L.new(no.outputs[0],mu.inputs[0]);L.new(mu.outputs[0],ad.inputs[2])
        r=n.new('ShaderNodeValToRGB');r.color_ramp.elements[0].color=lin(var[0]);r.color_ramp.elements[1].color=lin(var[-1]);r.color_ramp.elements[0].position=.15;r.color_ramp.elements[1].position=.85
        for i,v in enumerate(var[1:-1]):r.color_ramp.elements.new(.15+.7*(i+1)/(len(var)-1)).color=lin(v)
        L.new(ad.outputs[0],r.inputs[0]);L.new(r.outputs[0],b.inputs['Base Color'])
    sh=b.outputs[0]
    if trans:
        tr=n.new('ShaderNodeBsdfTranslucent');tr.inputs[0].default_value=lin(var[-1] if var else base);mx=n.new('ShaderNodeMixShader');mx.inputs[0].default_value=trans
        L.new(sh,mx.inputs[1]);L.new(tr.outputs[0],mx.inputs[2]);sh=mx.outputs[0]
    if node:node(n,L,b)
    cd=n.new('ShaderNodeCameraData');ge=n.new('ShaderNodeNewGeometry');sx=n.new('ShaderNodeSeparateXYZ');L.new(ge.outputs['Position'],sx.inputs[0])
    def M(op,a,bv=None,c=None):
        q=n.new('ShaderNodeMath');q.operation=op
        for i,v in enumerate((a,bv,c)):
            if v is None:continue
            if isinstance(v,(int,float)):q.inputs[i].default_value=v
            else:L.new(v,q.inputs[i])
        return q.outputs[0]
    d=M('MAXIMUM',M('SUBTRACT',cd.outputs['View Distance'],24),0);z=M('MAXIMUM',sx.outputs[2],0)
    dens=M('MULTIPLY_ADD',M('EXPONENT',M('MULTIPLY',z,-.075)),.0046,.00105)
    f=M('SUBTRACT',1,M('EXPONENT',M('MULTIPLY',M('MULTIPLY',d,dens),-1)))
    em=n.new('ShaderNodeEmission');em.inputs[0].default_value=lin('#efe8d8');mx=n.new('ShaderNodeMixShader');L.new(f,mx.inputs[0]);L.new(sh,mx.inputs[1]);L.new(em.outputs[0],mx.inputs[2])
    o=n.new('ShaderNodeOutputMaterial');L.new(mx.outputs[0],o.inputs[0]);return m
def mesh(name,v,f,m,smooth=False,mi=None):
    me=bpy.data.meshes.new(name);me.from_pydata(np.asarray(v).tolist() if not isinstance(v,list) else v,[],np.asarray(f).tolist() if not isinstance(f,list) else f)
    for x in(m if isinstance(m,list) else [m]):me.materials.append(x)
    if mi is not None:me.polygons.foreach_set('material_index',np.asarray(mi,dtype=np.int32))
    if smooth:me.polygons.foreach_set('use_smooth',[True]*len(me.polygons))
    me.update();o=bpy.data.objects.new(name,me);col.objects.link(o);return o
def grid(name,xs,ys,fn,m):
    X,Y=np.meshgrid(xs,ys);Z=fn(X,Y);v=np.stack([X,Y,Z],-1).reshape(-1,3);a,b=len(xs),len(ys)
    i=(np.arange(b-1)[:,None]*a+np.arange(a-1)).ravel();return mesh(name,v,np.stack([i,i+1,i+a+1,i+a],1),m,True)
# ---------- ground
soil=mat('soil','#4b5a33',var=['#3a4a28','#4d5f33','#66733f']);sand=mat('sand','#cdbb93',var=['#b9a57c','#d3c39d'])
g=grid('ground',np.linspace(-75,75,420),np.linspace(1,74,300),ground,[soil,sand])
c=np.array([p.center[:] for p in g.data.polygons]);w=fbm(c[:,0]*.6,c[:,1]*.6,3)*.7
shore=(c[:,2]<.75+w*.6);g.data.polygons.foreach_set('material_index',((pathd(c[:,0],c[:,1])+w<1)|shore).astype(np.int32))
# ---------- water
def wn(n,L,b):
    t=n.new('ShaderNodeTexNoise');t.inputs['Scale'].default_value=1;t.inputs['Detail'].default_value=3;mp=n.new('ShaderNodeMapping');mp.inputs['Scale'].default_value=(.35,1.5,1)
    ge=n.new('ShaderNodeNewGeometry');L.new(ge.outputs['Position'],mp.inputs[0]);L.new(mp.outputs[0],t.inputs[0]);bp=n.new('ShaderNodeBump');bp.inputs['Strength'].default_value=.05;bp.inputs['Distance'].default_value=.2
    L.new(t.outputs[0],bp.inputs['Height']);L.new(bp.outputs[0],b.inputs['Normal'])
mesh('water',[(-3000,20,0),(3000,20,0),(3000,4000,0),(-3000,4000,0)],[(0,1,2,3)],mat('water','#4c6b69',rough=.07,node=wn,spec=.6))
# ---------- far shore and ridges
far=mat('far','#44583c',var=['#33472f','#4a5e3f','#65734c'])
grid('shore',np.linspace(-420,420,260),np.linspace(215,420,70),lambda x,y:-2+9*np.clip((y-222-18*fbm(x*.01,y*0+3))/60,0,1)+14*np.clip((y-290)/120,0,1)*(.6+fbm(x*.012,y*.012))+fbm(x*.05,y*.05)*1.5,far)
for y0,h,s,sd in((520,62,.0046,1),(900,150,.0026,7),(1500,300,.0017,23)):
    grid('ridge',np.linspace(-y0*1.1,y0*1.1,300),np.linspace(y0,y0+h*5,40),lambda x,y,y0=y0,h=h,s=s,sd=sd:h*(.62+1.15*fbm(x*s+sd,y*s*.4+sd,6))*np.sin(np.clip((y-y0)/(h*5),0,1)*math.pi*.5)-2,far)
# ---------- plants
def tube(pts,rad,k=7):
    v=[];f=[]
    for i,(p,r) in enumerate(zip(pts,rad)):
        d=(Vector(pts[min(i+1,len(pts)-1)])-Vector(pts[max(i-1,0)])).normalized();q=d.to_track_quat('Z','Y')
        for j in range(k):
            a=j/k*2*math.pi;v.append(tuple(Vector(p)+q@Vector((math.cos(a)*r,math.sin(a)*r,0))))
        if i:f+=[((i-1)*k+j,(i-1)*k+(j+1)%k,i*k+(j+1)%k,i*k+j) for j in range(k)]
    return v,f
bark=mat('bark','#5a4a3a');needle=mat('needle','#33482b',var=['#1f3320','#2f472a','#4a6134'],trans=.25);leaf=mat('leaf','#5c6b3a',var=['#3f5230','#5a6b3b','#84894f'],trans=.35)
def leaves(cs,rs,n,size,long):
    """small quads scattered through ellipsoid pads, denser near the top surface"""
    k=rng.choice(len(cs),n,p=(rs.prod(1)**(2/3))/(rs.prod(1)**(2/3)).sum());d=rng.normal(size=(n,3));d/=np.linalg.norm(d,axis=1)[:,None]
    p=cs[k]+d*rs[k]*(rng.random(n)**.28)[:,None]*(1+.18*rng.normal(size=n))[:,None]
    u=rng.normal(size=(n,3))+d*.9;u/=np.linalg.norm(u,axis=1)[:,None];t=np.cross(u,rng.normal(size=(n,3)));t/=np.linalg.norm(t,axis=1)[:,None]
    s=(size*rng.uniform(.6,1.3,n))[:,None];q=np.stack([p-t*s*long,p+u*s-t*s*.1,p+u*s*2,p+t*s*long],1).reshape(-1,3)
    return q,np.arange(n*4).reshape(-1,4)
def tree(kind,seed,h):
    global rng;rng=np.random.default_rng(seed);V=[];F=[];MI=[];cs=[];rs=[]
    def add(v,f,m):
        o=sum(len(a) for a in V);V.append(np.asarray(v,float));F.extend([tuple(int(i)+o for i in q) for q in f]);MI.extend([m]*len(f))
    lean=rng.uniform(.12,.3)*(1 if kind=='pine' else .3);n=9
    tr=[(h*lean*(i/n)**1.4+.1*math.sin(i*1.3+seed),.12*math.sin(i*.9+seed*2),h*.9*i/n) for i in range(n+1)]
    add(*tube(tr,[h*.026*(1-.75*i/n)+.02 for i in range(n+1)]),0)
    for b in range(15 if kind=='pine' else 24):
        t=rng.uniform(.38 if kind=='pine' else .25,1);i=min(int(t*n),n-1);p=np.array(tr[i])+(np.array(tr[i+1])-np.array(tr[i]))*(t*n-i)
        a=rng.uniform(0,2*math.pi);ln=h*(.40 if kind=='pine' else .36)*(1.15-t*.75)*rng.uniform(.65,1.15);up=rng.uniform(.02,.22) if kind=='pine' else rng.uniform(.2,.75)
        e=[p+np.array([math.cos(a)*ln*q+.12*ln*q*(kind=='pine'),math.sin(a)*ln*q,ln*up*q**1.6+.03*math.sin(q*7)]) for q in np.linspace(0,1,6)]
        add(*tube([tuple(x) for x in e],[h*.0085*(1-.8*q)+.006 for q in np.linspace(0,1,6)],5),0)
        for q,sz in((1,1),(.66,.85)):
            r=h*(.105 if kind=='pine' else .125)*sz*rng.uniform(.8,1.25);cs.append(e[-1 if q==1 else 3]+np.array([0,0,r*.2]));rs.append((r*1.45,r*1.45,r*(.42 if kind=='pine' else .95)))
    cs.append(np.array(tr[-1]));rs.append((h*.14,h*.14,h*.07))
    v,f=leaves(np.array(cs),np.array(rs),52000 if kind=='pine' else 60000,h*(.0075 if kind=='pine' else .0085),.22 if kind=='pine' else .55);add(v,f,1)
    return mesh(kind+str(seed),np.concatenate(V),F,[bark,needle if kind=='pine' else leaf],mi=MI)
T=[tree('pine',s,8) for s in(3,8,14)]+[tree('leaf',s,8) for s in(5,9)]
for o in T:o.location=(0,-500,0)
def put(i,x,y,s,rz=None,z=None):
    o=bpy.data.objects.new('t',T[i].data);col.objects.link(o);o.location=(x,y,(ground(np.array(x),np.array(y)) if z is None else z)-.1);o.scale=(s,)*3;o.rotation_euler=(0,0,rng.uniform(0,6.3) if rz is None else rz)
for a in((3,-19.5,35,1.0),(4,-24,38,1.2),(0,-14.5,31,.9,.2),(1,-29,40,1.2,0),(3,-15.5,43,.85),(4,-31,46,1.25),(2,-10.2,38,.62,.3),(4,-20,47,1.0),(3,-26,33,1.05),
          (1,20.2,33,1.0,2.9),(0,24.5,37,1.1,3.3),(3,27,43,1.05),(4,23,46,.95),(2,18.6,40,.55,3),(3,31,40,1.2)):put(*a)
r2=np.random.default_rng(4)
for _ in range(520):
    x,y=r2.uniform(-330,330),r2.uniform(250,415)
    put(int(r2.integers(0,5)),x,y,r2.uniform(.8,1.5),z=-2+9*min(1,(y-222)/60)+max(0,(y-290)/120)*9)
# ---------- shrubs and grass by face instancing
def inst(child,xy,size,tilt):
    n=len(xy);z=ground(xy[:,0],xy[:,1]);nr=np.stack([r2.normal(0,tilt,n),r2.normal(0,tilt,n),np.ones(n)],1);nr/=np.linalg.norm(nr,axis=1)[:,None]
    a=r2.uniform(0,2*np.pi,n);u=np.stack([np.cos(a),np.sin(a),np.zeros(n)],1);u-=nr*(u*nr).sum(1)[:,None];u/=np.linalg.norm(u,axis=1)[:,None];w=np.cross(nr,u);s=(size/2)[:,None];c=np.stack([xy[:,0],xy[:,1],z],1)
    v=np.stack([c-u*s-w*s,c+u*s-w*s,c+u*s+w*s,c-u*s+w*s],1).reshape(-1,3);o=mesh('inst',v,np.arange(n*4).reshape(-1,4),soil)
    child.parent=o;child.location=(0,0,0);o.instance_type='FACES';o.use_instance_faces_scale=True;o.show_instancer_for_render=False
grass=[mat('grass%d'%i,'#5d7038',var=v,trans=.3) for i,v in enumerate((['#3d5128','#566b34','#7a8547'],['#4a5c2f','#6b7a40','#a39c62']))]
def clump(sd,n,h,m):
    r=np.random.default_rng(sd);V=[];F=[]
    for _ in range(n):
        a,b=r.uniform(0,6.28,2);p=np.array([math.cos(a),math.sin(a),0])*r.uniform(0,.5);d=np.array([math.cos(b),math.sin(b),0]);s=np.array([-d[1],d[0],0])*.016;hh=h*r.uniform(.5,1.1);o=len(V);be=r.uniform(.15,.6)
        for q in(0,.4,.75):
            c=p+d*be*hh*q**2+np.array([0,0,hh*q]);V+=[tuple(c-s*(1-q*.6)),tuple(c+s*(1-q*.6))]
        V.append(tuple(p+d*be*hh+np.array([0,0,hh*.95])));F+=[(o,o+1,o+3,o+2),(o+2,o+3,o+5,o+4),(o+4,o+5,o+6)]
    return mesh('cl',V,F,m)
def scatter(n,lo=2.2,hi=60):
    y=lo*(hi/lo)**(r2.random(n)**.8);x=r2.uniform(-1,1,n)*(y*.78+3);z=ground(x,y);k=(pathd(x,y)+fbm(x*.6,y*.6,3)*.7>1.05)&(z>.8);return np.stack([x,y],1)[k]
for i,(n,h,cn) in enumerate(((190000,.62,16),(60000,.95,12))):
    p=scatter(n);inst(clump(i,cn,h,grass[i]),p,r2.uniform(.28,.6,len(p))*(1+p[:,1]*.012),.12)
p=scatter(520,13,50);p=p[(vn(p[:,0]*.13+5,p[:,1]*.13)>.6)&(np.abs(p[:,0]-1)>.2*p[:,1]+1.5)];b=tree('leaf',21,1.6);b.data.materials[1]=mat('shrub','#5d6f3c',var=['#46592f','#66783f','#8b9352'],trans=.4);inst(b,p,r2.uniform(.3,.8,len(p)),.05)
# ---------- town, breakwater, lighthouse
wall=mat('wall','#e6ddca',var=['#d8cbb2','#efe8da','#cdbfa6']);roof=mat('roof','#6d6a66',var=['#5a5f60','#7d6a5c','#8a5f4c']);stone=mat('stone','#8d897c');white=mat('white','#f6f2e8',rough=.6);dark=mat('dark','#2e3a35')
def house(x,y,z,w,d,h,rz):
    a,b=w/2,d/2;v=[(-a,-b,0),(a,-b,0),(a,b,0),(-a,b,0),(-a,-b,h),(a,-b,h),(a,b,h),(-a,b,h),(-a-.3,0,h+b*.95),(a+.3,0,h+b*.95),(-a-.3,-b-.4,h-.2),(a+.3,-b-.4,h-.2),(a+.3,b+.4,h-.2),(-a-.3,b+.4,h-.2)]
    f=[(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7),(4,8,7),(5,6,9),(10,11,9,8),(12,13,8,9)];mi=[0]*6+[1]*2
    for q in np.arange(-a+1.1,a-.6,2.1):
        for zz in np.arange(1.1,h-1.2,2.6):
            o=len(v);v+=[(q,-b-.03,zz),(q+.8,-b-.03,zz),(q+.8,-b-.03,zz+1.3),(q,-b-.03,zz+1.3)];f.append((o,o+1,o+2,o+3));mi.append(2)
    o=mesh('house',v,f,[wall,roof,dark],mi=mi);o.location=(x,y,z);o.rotation_euler=(0,0,rz)
for _ in range(64):
    y=r2.triangular(226,232,275);x=r2.normal(-8,30);house(x,y,-.5+7.5*np.clip((y-226)/50,0,1),r2.uniform(6,11),r2.uniform(5,7),r2.uniform(4,8.5),r2.uniform(-.25,.25))
def lathe(prof,m,loc):
    v,f=tube([(0,0,z) for z,_ in prof],[r for _,r in prof],28);o=mesh('l',v,f,m,True);o.location=loc;return o
LX,LY=37,150
q=[(LX+130*t,LY+75*t+6*math.sin(t*3)) for t in np.linspace(-.05,1,40)]
v=[];f=[]
for i,(x,y) in enumerate(q):
    v+=[(x,y-3.4,-1),(x,y-1.9,1.9+.12*math.sin(i*2.1)),(x,y+1.9,1.9),(x,y+3.4,-1)]
    if i:f+=[((i-1)*4+j,(i-1)*4+j+1,i*4+j+1,i*4+j) for j in range(3)]
mesh('mole',v,f,stone)
lathe([(1.5,2.5),(2.4,2.5),(2.4,2.0),(13,1.35),(13.01,1.95),(13.4,1.95)],white,(LX,LY,0));lathe([(13.4,.95),(15.3,.95)],dark,(LX,LY,0));lathe([(15.3,1.35),(16.6,.12),(17.4,.05)],roof,(LX,LY,0))
# ---------- surveyor's tripod
wood=mat('wood','#8a6a43',rough=.6);brass=mat('brass','#3c4a40',rough=.35,spec=.5)
tx,ty=7.4,14.5;tz=float(ground(np.array(tx),np.array(ty)))
for k in range(3):
    a=k*2.094+.5;v,f=tube([(tx+math.cos(a)*.62,ty+math.sin(a)*.62,tz-.05),(tx+math.cos(a)*.07,ty+math.sin(a)*.07,tz+1.42)],[.028,.036],8);mesh('leg',v,f,wood)
lathe([(0,.0),(0,.16),(.05,.16),(.05,.09),(.14,.09),(.14,.13),(.2,.13),(.2,0)],brass,(tx,ty,tz+1.4))
v,f=tube([(tx-.22,ty+.10,tz+1.74),(tx-.18,ty+.08,tz+1.74),(tx+.16,ty-.07,tz+1.74),(tx+.24,ty-.11,tz+1.74)],[.045,.06,.06,.075],14);mesh('scope',v,f,brass,True)
for sx in(-.1,.1):v,f=tube([(tx+sx*.4,ty+sx,tz+1.6),(tx+sx*.4,ty+sx,tz+1.84)],[.022,.022],6);mesh('y',v,f,brass)
# ---------- light, camera, render
su=bpy.data.lights.new('sun','SUN');su.energy=3.7;su.angle=.14;su.color=(1,.9,.74);so=bpy.data.objects.new('sun',su);col.objects.link(so);so.rotation_euler=(math.radians(58),0,math.radians(-52))
wd=bpy.data.worlds.new('w');sc.world=wd;wd.use_nodes=True;n=wd.node_tree.nodes;L=wd.node_tree.links;n.clear();tc=n.new('ShaderNodeTexCoord');sx=n.new('ShaderNodeSeparateXYZ');r=n.new('ShaderNodeValToRGB');L.new(tc.outputs['Generated'],sx.inputs[0]);L.new(sx.outputs[2],r.inputs[0])
e=r.color_ramp.elements;e[0].position=0;e[0].color=lin('#efe8d8');e[1].position=.7;e[1].color=lin('#f1eee4');e.new(.2).color=lin('#f3eee1')
bg=n.new('ShaderNodeBackground');L.new(r.outputs[0],bg.inputs[0]);bg.inputs[1].default_value=1;o=n.new('ShaderNodeOutputWorld');L.new(bg.outputs[0],o.inputs[0])
CL=len(sys.argv)>5
ca=bpy.data.cameras.new('c');co=bpy.data.objects.new('c',ca);col.objects.link(co);sc.camera=co;ca.lens=29;ca.shift_y=.115;ca.clip_end=6000;co.location=(0,0,float(ground(np.array(0.),np.array(2.)))+2.3);co.rotation_euler=(math.pi/2,0,0)
if CL:
    ca.lens=62;ca.shift_y=.13;co.location=(9,46,3.6);co.rotation_euler=(math.pi/2,0,math.radians(-9))
sc.render.engine='CYCLES';cy=sc.cycles;cy.device='CPU';cy.samples=S;cy.use_denoising=True;cy.denoiser='OPENIMAGEDENOISE';cy.max_bounces=5;cy.use_adaptive_sampling=True;cy.adaptive_threshold=.03
sc.render.resolution_x=W;sc.render.resolution_y=H;sc.view_settings.view_transform='Standard';sc.render.image_settings.file_format='PNG';sc.render.filepath=OUT
bpy.ops.render.render(write_still=True)
