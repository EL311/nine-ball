"""Run with Isaac Sim 5.1 Kit via test.sh. Writes Replay.usd and verification.json."""
import os, traceback, math, json
from pathlib import Path
import omni.kit.app
import omni.physx as px
from omni.physx.bindings import _physx
import carb
from pxr import Usd, UsdUtils, UsdPhysics, UsdGeom, Gf, PhysxSchema, Sdf

sim=px.get_physx_simulation_interface()
cache=UsdUtils.StageCache.Get()
carb.settings.get_settings().set_bool(_physx.SETTING_UPDATE_TO_USD,True)
root=Path(os.environ['NINE_ROOT'])
report={'engine':'Isaac Sim 5.1 / Kit PhysX CPU', 'OpenUSD':str(Usd.GetVersion())}
R=.028575
def make(demo=False):
    global stage,balls,stick,hz
    stage=Usd.Stage.Open(str(root/('Break.usda' if demo else 'NineBall.usd')))
    stage.SetEditTarget(stage.GetSessionLayer())
    balls=[stage.GetPrimAtPath('/World/Balls/'+('Ball_%02d'%i if i else 'CueBall')) for i in range(10)]
    stick=stage.GetPrimAtPath('/World/Cue')
    scene=PhysxSchema.PhysxSceneAPI(stage.GetPrimAtPath('/World/PhysicsScene'))
    hz=scene.GetTimeStepsPerSecondAttr().Get()
    assert not scene.GetEnableGPUDynamicsAttr().Get() and scene.GetEnableCCDAttr().Get()
    report['Hz']=hz

def get(b,a):return b.GetAttribute(a).Get()
def pos(b):return get(b,'xformOp:translate')
def vel(b):return get(b,'physics:velocity')
def spin(b):return get(b,'physics:angularVelocity')
def launch(b,p,v):
    b.GetAttribute('xformOp:translate').Set((*p,.762+R))
    b.GetAttribute('physics:velocity').Set((*v,0.))
def step(seconds):
    key=cache.Insert(stage)
    sim.attach_stage(key.ToLongInt())
    try:
        for i in range(round(seconds*hz)):
            sim.simulate(1/hz,i/hz)
            sim.fetch_results()
            yield i+1
    finally:
        sim.detach_stage()
        cache.Erase(key)

def check_roll():
    make()
    assert stage.GetDefaultPrim().GetName()=='World' and UsdGeom.GetStageMetersPerUnit(stage)==1.
    assert abs(pos(balls[9])[0]-.635)<1e-6
    for b in balls:
        assert abs(UsdPhysics.MassAPI(b).GetMassAttr().Get()-.168)<1e-6
        assert abs(get(b.GetChild('Collision'),'radius')-R)<1e-7
        assert UsdPhysics.RigidBodyAPI(b) and not get(b,'physics:kinematicEnabled')
    launch(balls[0],(-.72,-.25),(1.,0.))
    initial=[pos(b) for b in balls[1:]]
    for i in step(1.):
        v=vel(balls[0])[0]
        rv=R*math.radians(spin(balls[0])[1])
        if i==96:report['slide_mu_measured']=round((1-v)/.981,5)
        if 'roll_start_s' not in report and abs(v-rv)<.001:
            report['roll_start_s']=round(i/hz,5)
        if i==hz:
            report['rolling_at_1s_m_s']={'v':round(v,6),'omega_r':round(rv,6)}
            assert .5<v<.7 and abs(v-rv)<.001
            drift=max((pos(b)-x).GetLength() for b,x in zip(balls[1:],initial))
            assert drift<.00002
            report['rack_drift_mm']=round(1000*drift,6)
    assert .18<report['slide_mu_measured']<.22

def check_pockets():
    make()
    for i,b in enumerate(balls):
        if i>=6:
            b.SetActive(False)
            continue
        x=i%3-1
        y=1 if i>=3 else -1
        launch(b,(1.12*x,.485*y),(.85*x,.85*y))
    for i in step(2):
        if i==2*hz:
            heights=[round(pos(b)[2],5) for b in balls[:6]]
    report['six_pocket_final_center_z_m']=heights
    assert all(abs(z-(.762-.38+R))<.002 for z in heights)

def check_rails():
    make()
    for b in balls[6:]: b.SetActive(False)
    axes=[]
    for i,b in enumerate(balls[:6]):
        sign=1 if i>=3 else -1
        if i%3==1:
            launch(b,(sign*.75,.19),(sign*1.5,0.))
            axes.append((0,sign))
        else:
            launch(b,((i%3-1)*.45,sign*.115),(0.,sign*1.5))
            axes.append((1,sign))
    prev=[1.5]*6
    ratios=[None]*6
    for i in step(.6):
        for j,(axis,sign) in enumerate(axes):
            v=vel(balls[j])[axis]*sign
            if prev[j]>0>v: ratios[j]=round(-v/prev[j],5)
            prev[j]=v
    report['six_rail_normal_speed_ratios']=ratios
    assert all(v and .76<v<.94 for v in ratios),ratios

def check_pair():
    make()
    launch(balls[0],(-.31,.22),(1.7,0))
    launch(balls[1],(-.14,.22),(0,0))
    prev=1.7
    for i in step(.15):
        a,b=[vel(p)[0] for p in balls[:2]]
        if b>0 and 'ball_pair_speed_ratio' not in report:
            report['ball_pair_speed_ratio']=round((b-a)/prev,5)
        prev=a
    assert .88<report['ball_pair_speed_ratio']<1,report

def replay():
    make(True)
    # Bake into an independent stage with no physics APIs to avoid double simulation.
    layer=Sdf.Layer.CreateAnonymous()
    layer.TransferContent(Sdf.Layer.FindOrOpen(str(root/'NineBall.usd')))
    out=Usd.Stage.Open(layer)
    paths=[p.GetPath() for p in [stick,*balls]]
    dst=[out.GetPrimAtPath(p) for p in paths]
    for p in reversed(list(out.Traverse())):
        if p.GetTypeName()=='PhysicsScene' or p.GetName()=='PhysicsMaterials' or p.GetName().endswith('Collision') or 'BodyCollision_' in p.GetName():
            out.RemovePrim(p.GetPath())
            continue
        for api in p.GetAppliedSchemas():
            if api.startswith(('Physx','Physics')):p.RemoveAppliedSchema(api)
        for name in p.GetAuthoredPropertyNames():
            if name.startswith(('physx','physics:','material:binding:physics')):
                p.RemoveProperty(name)
    def sample(t):
        for p,q in zip([stick,*balls],dst):
            for a in ('xformOp:translate','xformOp:orient'):
                q.GetAttribute(a).Set(get(p,a),t)
    sample(0.)
    peak=0.
    ref=None
    start=[pos(b) for b in balls]
    axis=Gf.Vec3d(vel(stick)).GetNormalized()
    clearance=1.
    for i in step(14):
        if i<=hz//4 or i%(hz//120)==0:
            sample(i*60/hz)
        if i<hz//5:
            peak=max(peak,vel(balls[0]).GetLength())
        if i>=hz//10 and i%4==0:
            for b in balls:
                v=pos(b)-pos(stick)
                length=max(.0063,min(1.47,-Gf.Dot(v,axis)))
                clearance=min(clearance,(v+length*axis).GetLength()-R-(.0063+length*.0065))
        if i==hz*12:ref=[pos(b) for b in balls]
        if i==hz*14:
            report['break_peak_cue_ball_m_s']=round(peak,4)
            report['potted']=[j for j,b in enumerate(balls) if pos(b)[2]<.70]
            report['max_drift_12_to_14s_mm']=round(max((pos(b)-p).GetLength() for b,p in zip(balls,ref))*1000,6)
            assert report['max_drift_12_to_14s_mm']<.1,report
            assert 6<peak<11 and all((pos(b)-p).GetLength()>.01 for b,p in zip(balls,start))
            assert all(.4<pos(b)[2]<.8 for b in balls)
    report['min_cue_clearance_after_100ms_mm']=round(clearance*1000,3)
    assert clearance>.003,report
    out.SetEndTimeCode(840)
    layer.Export(str(root/'Replay.usd'))

def validate():
    for name in ['NineBall.usd','Break.usda','Replay.usd']:
        cc=UsdUtils.ComplianceChecker()
        cc.CheckCompliance(str(root/name))
        issues=cc.GetErrors()+cc.GetFailedChecks()+cc.GetWarnings()
        assert not issues,issues
        s=Usd.Stage.Open(str(root/name))
        assert s.GetDefaultPrim().GetName()=='World'
        if name=='Replay.usd':
            assert not any(p.HasAPI(UsdPhysics.RigidBodyAPI) for p in s.Traverse())
            a=s.GetPrimAtPath('/World/Balls/CueBall').GetAttribute('xformOp:translate')
            assert a.GetNumTimeSamples()>1000 and (a.Get(6)-a.Get(0)).GetLength()>.6
            assert s.GetEndTimeCode()==840
        report[name]='USD compliance passed'

try:
    check_roll()
    check_pockets()
    check_rails()
    check_pair()
    replay()
    validate()
    (root/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASSED NineBall',flush=True)
except Exception:
    print('FAILED',report,flush=True)
    traceback.print_exc()
finally:
    omni.kit.app.get_app().post_quit()
