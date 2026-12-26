"""Share the same event identification between live play and the preview stage."""

from omni.physx.bindings._physx import ContactEventType
from pxr import PhysicsSchemaTools, PhysxSchema


def watch_balls(stage, paths):
    for name in paths:
        PhysxSchema.PhysxContactReportAPI.Apply(stage.GetPrimAtPath(name)).CreateThresholdAttr().Set(0.05)


class Contacts:
    def __init__(self, stage, paths, events):
        self.events = events
        self.ids = {PhysicsSchemaTools.sdfPathToInt(p + "/Collision"): i for i, p in enumerate(paths)}
        for rail in stage.GetPrimAtPath("/World/Table/Cushions").GetChildren():
            self.ids[PhysicsSchemaTools.sdfPathToInt(str(rail.GetPath()))] = -1

    def __call__(self, headers, data):
        for h in headers:
            if h.type == ContactEventType.CONTACT_LOST:
                continue
            a, b = self.ids.get(h.collider0), self.ids.get(h.collider1)
            if a is None or b is None:
                continue
            for i in range(h.contact_data_offset, h.contact_data_offset + h.num_contact_data):
                j = data[i].impulse
                if j.x * j.x + j.y * j.y > 1e-10:
                    self.events.contact(a, b)
                    break
