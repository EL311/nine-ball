"""Optional Mitsuba CPU preview. Read geometry, colors and views from NineBall.usd."""
from pathlib import Path
import sys
import numpy as np
import mitsuba as mi
from pxr import Usd, UsdGeom, UsdShade
mi.set_variant('llvm_ad_rgb')
root=Path(__file__).resolve().parents[1]
stage=Usd.Stage.Open(str(root/'NineBall.usd'))
cache=UsdGeom.XformCache()
def world(p):
    return np.array(cache.GetLocalToWorldTransform(p))
shapes={}
lights={}
for p in stage.Traverse():
    if p.GetTypeName()=='RectLight':
        t=world(p).T
        size=[p.GetAttribute('inputs:'+k).Get()/2 for k in ('width','height')]
        lights[p.GetName()]={'type':'rectangle','flip_normals':True,'to_world':mi.ScalarTransform4f(t) @ mi.ScalarTransform4f.scale(size+[1]),
             'emitter':{'type':'area','radiance':{'type':'rgb','value':np.array(p.GetAttribute('inputs:color').Get())*p.GetAttribute('inputs:intensity').Get()/105}}}
    if not p.IsA(UsdGeom.Mesh): continue
    m=UsdGeom.Mesh(p)
    if m.ComputeVisibility()=='invisible': continue
    mat=UsdShade.MaterialBindingAPI(p).ComputeBoundMaterial()[0]
    shader=mat.GetPrim().GetChild('Surface')
    props=[shader.GetAttribute('inputs:'+name).Get() for name in ('diffuseColor','roughness','metallic')]
    key=mat.GetPrim().GetName()
    t=world(p)
    pts=np.array(m.GetPointsAttr().Get())@t[:3,:3]+t[3,:3]
    fc=np.array(m.GetFaceVertexCountsAttr().Get())
    fi=np.array(m.GetFaceVertexIndicesAttr().Get())
    off=fc.cumsum()-fc
    ix=[]
    for k in range(2,max(fc)+1):
        if k==max(fc): break
        i=off[fc>k]
        ix.append(np.column_stack([fi[i],fi[i+k-1],fi[i+k]]))
    fs=np.concatenate(ix)
    norm=m.GetNormalsAttr().Get()
    if norm is None:
        pts=pts[fs.flatten()]
        fs=np.arange(len(pts)).reshape(-1,3)
        e=pts[1::3]-pts[::3]; g=pts[2::3]-pts[::3]
        norm=np.cross(e,g).repeat(3,axis=0)
    else: norm=np.array(norm)@t[:3,:3]
    norm/=np.maximum(np.linalg.norm(norm,axis=1,keepdims=True),1e-20)
    data=shapes.setdefault(key,[props,[],[],[],0])
    data[1].append(pts);data[2].append(fs+data[4]);data[3].append(norm);data[4]+=len(pts)
scene={'type':'scene','integrator':{'type':'path','max_depth':5,'hide_emitters':True},**lights,
       'sky':{'type':'constant','radiance':{'type':'rgb','value':[.092,.105,.13]}}}
for name,((color,rough,metal),pts,faces,norm,count) in shapes.items():
    f=np.concatenate(faces)
    params=mi.Properties()
    params['bsdf']=mi.load_dict({'type':'principled','base_color':{'type':'rgb','value':list(color)},
                                  'roughness':rough,'metallic':metal})
    shape=mi.Mesh(name,count,len(f),params,has_vertex_normals=True)
    buff=mi.traverse(shape)
    for attr,arr in [('vertex_positions',np.concatenate(pts)),('faces',f),('vertex_normals',np.concatenate(norm))]:
        buff[attr]=arr.ravel()
    buff.update()
    scene[name]=shape
s=mi.load_dict(scene)
w=int(sys.argv[1]); spp=int(sys.argv[2])
for k in sys.argv[3:]:
    cam=stage.GetPrimAtPath('/World/Views/'+k)
    t=world(cam)
    focal=cam.GetAttribute('focalLength').Get()
    sensor=mi.load_dict({'type':'perspective','fov':float(np.degrees(2*np.arctan(18/focal))),'fov_axis':'x',
        'to_world':mi.ScalarTransform4f.look_at(origin=t[3,:3],target=t[3,:3]-t[2,:3],up=t[1,:3]),
        'film':{'type':'hdrfilm','width':w,'height':int(w*9/16),'filter':{'type':'gaussian'}}})
    img=mi.render(s,sensor=sensor,spp=spp)
    mi.util.write_bitmap(str(root/(k+'.png')),img)
    print('rendered',k,flush=True)
