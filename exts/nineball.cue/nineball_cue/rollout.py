"""Separate Kit process running the original table on a private CPU PhysX stage."""

import json
import os
import sys
import time
import traceback
from pathlib import Path

import carb
import omni.kit.app
import omni.physx
from omni.physx.bindings import _physx
from pxr import Gf, Usd, UsdUtils

sys.path.insert(0, os.environ["NB_MODULE"])
from contacts import Contacts, watch_balls
from rules import Events
from shot import BALLS, BED, CUE

work = Path(os.environ["NB_WORK"])
request = work / "request"
quit_file = work / "quit"


def stamp():
    try:
        return request.stat().st_mtime_ns
    except FileNotFoundError:
        return 0


def run():
    stage = Usd.Stage.Open(os.environ["NB_SCENE"])
    layer = stage.GetSessionLayer()
    stage.SetEditTarget(layer)
    stage_id = UsdUtils.StageCache.Get().Insert(stage).ToLongInt()
    hz = stage.GetPrimAtPath("/World/PhysicsScene").GetAttribute("physxScene:timeStepsPerSecond").Get()
    sim = omni.physx.get_physx_simulation_interface()
    phys = omni.physx.get_physx_interface()
    carb.settings.get_settings().set_bool(_physx.SETTING_UPDATE_TO_USD, False)
    last_id = 0
    while work.is_dir() and not quit_file.exists() and os.getppid() == int(os.environ["NB_PARENT"]):
        version = stamp()
        if not version or version == last_id:
            time.sleep(0.015)
            continue
        last_id = version
        try:
            job = json.loads(request.read_text())
        except FileNotFoundError:
            continue
        layer.Clear()
        watch_balls(stage, BALLS)
        for obj in stage.GetPrimAtPath(CUE).GetChildren():
            if obj.HasAttribute("physics:collisionEnabled"):
                obj.GetAttribute("physics:collisionEnabled").Set(False)
        for i, path in enumerate(BALLS):
            b = stage.GetPrimAtPath(path)
            if str(i) not in job["balls"]:
                b.SetActive(False)
                continue
            p = job["balls"][str(i)]
            b.GetAttribute("xformOp:translate").Set(Gf.Vec3d(*p[:3]))
            b.GetAttribute("xformOp:orient").Set(Gf.Quatf(*p[3:]))
            if not i:
                b.GetAttribute("physics:velocity").Set(Gf.Vec3f(*job["vel"]))
                b.GetAttribute("physics:angularVelocity").Set(Gf.Vec3f(*job["spin"]))
        events = Events()
        sub = sim.subscribe_contact_report_events(Contacts(stage, BALLS, events))
        lines = [[], []]
        done = set()
        sim.attach_stage(stage_id)
        try:
            for i in range(18 * hz):
                if i % 64 == 0 and (quit_file.exists() or stamp() != last_id):
                    break
                sim.simulate(1 / hz, i / hz)
                sim.fetch_results()
                if i % 4:
                    continue
                for j, n in enumerate((0, events.first)):
                    if j in done or (j == 1 and not n):
                        continue
                    p = phys.get_rigidbody_transformation(BALLS[n])["position"]
                    if p[2] < BED or abs(p[0]) > 1.4 or abs(p[1]) > 0.77:
                        done.add(j)
                        continue
                    if not lines[j]:
                        lines[j].append(job["balls"][str(n)][:2])
                    x, y = lines[j][-1]
                    if (p[0] - x) ** 2 + (p[1] - y) ** 2 > 1e-6:
                        lines[j].append((p[0], p[1]))
                if i % (hz // 2) == 0 and i >= hz:
                    if all(
                        sim.is_sleeping(stage_id, PhysicsSchemaTools.sdfPathToInt(BALLS[int(k)]))
                        for k in job["balls"]
                    ):
                        break
            if stamp() != last_id:
                continue
            result = work / "new_answer"
            result.write_text(json.dumps({"id": job["id"], "target": events.first, "lines": lines}))
            result.replace(work / "answer")
        finally:
            sim.detach_stage()
            del sub  # Release callbacks before attaching the next preview stage.


try:
    from pxr import PhysicsSchemaTools

    run()
except Exception:
    traceback.print_exc()
finally:
    omni.kit.app.get_app().post_quit()
