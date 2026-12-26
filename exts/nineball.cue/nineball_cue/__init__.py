"""Isaac Sim / Kit extension entry point."""

import asyncio
import traceback
from pathlib import Path

import carb
import omni.ext
import omni.kit.actions.core
import omni.kit.app
import omni.kit.menu.utils as menus
import omni.timeline
import omni.ui as ui
import omni.usd
from carb.eventdispatcher import get_eventdispatcher

from .shot import BALLS, LIMIT, WHITE, clamp_point
from .table import Table, compatible

TITLE = "Nineball Cue"
PAD = 162
MAP = 344
GOLD = 0xFF66C8FF
REASONS = {
    "break": ("開球區內開球", "Break from the box"),
    "miss": ("未碰到子球", "No object ball hit"),
    "wrong": ("先碰錯球", "Wrong first ball"),
    "scratch": ("母球落袋或離桌", "Scratch or white off table"),
    "off": ("子球離桌", "Object ball off table"),
    "no_rail": ("碰球後未進球也未碰庫", "No pot or rail after contact"),
    "weak": ("開球未進球且不足四顆碰庫", "Break short of four rails"),
    "win": ("合法打進九號", "Legal nine"),
    "three": ("對手連續三次犯規", "Three consecutive fouls"),
    "continue": ("進球，繼續擊球", "Ball potted, shoot again"),
    "change": ("未進球，換手", "No pot, turn passes"),
    "soft": ("開球未達三球規定", "Three-ball break rule"),
    "push": ("推球後選擇擊球方", "Push out, choose shooter"),
    "pass": ("交還對手", "Passed back"),
    "accept": ("接受球位", "Table accepted"),
}
ACCENT = 0xFFD8D154
CREAM = 0xFFF1F4F7
DIM = 0xFFB6A99A
STYLE = {
    "Window": {"background_color": 0xFF211D19},
    "Label": {"color": CREAM, "font_size": 15},
    "Label::heading": {"color": ACCENT, "font_size": 16},
    "Label::small": {"color": DIM, "font_size": 14},
    "Button": {"background_color": 0xFF40372E, "border_radius": 4, "color": CREAM, "font_size": 15},
    "Button:hovered": {"background_color": 0xFF605247},
    "Button:pressed": {"background_color": 0xFF46371F},
    "Button::fire": {"background_color": 0xFF7E6613, "color": 0xFFFFFFFF, "font_size": 18},
    "Button::fire:hovered": {"background_color": 0xFF95842A},
    "Button:disabled": {"background_color": 0xFF322D27, "color": 0xFF7C756C},
    "Slider": {
        "background_color": 0xFF373029,
        "secondary_color": 0xFF84682A,
        "color": CREAM,
        "border_radius": 3,
        "font_size": 14,
    },
    "Field": {"background_color": 0xFF14110F, "color": CREAM, "font_size": 15},
}


class CuePanel(omni.ext.IExt):
    def on_startup(self, ext_id):
        self.ext_id = ext_id
        self.table = None
        self.app = omni.kit.app.get_app()
        self.ctx = omni.usd.get_context()
        self.tl = omni.timeline.get_timeline_interface()
        self.syncing = False
        self.stage_id = None
        self.drag = self.moving_white = False
        self.wait = None
        settings = carb.settings.get_settings()
        self.zh = settings.get("/exts/nineball.cue/zh")
        self.window = ui.Window(
            TITLE, width=402, height=696, visible=True, raster_policy=ui.RasterPolicy.NEVER
        )
        self.window.frame.set_style(STYLE)
        self._build()
        self.window.set_visibility_changed_fn(self._visibility)
        registry = omni.kit.actions.core.get_action_registry()
        registry.register_action(ext_id, "show_panel", self.show)
        self.menu = [menus.MenuItemDescription(name=TITLE, onclick_action=(ext_id, "show_panel"))]
        menus.add_menu_items(self.menu, "Window")
        self.subscription = self.app.get_post_update_event_stream().create_subscription_to_pop(
            self._tick, name="Nineball cue controls"
        )
        self.shutdown_sub = get_eventdispatcher().observe_event(
            event_name=omni.kit.app.GLOBAL_EVENT_PRE_SHUTDOWN,
            on_event=self._stop_worker,
            observer_name="Nineball preview cleanup",
        )
        scene = settings.get("/exts/nineball.cue/scene")
        # Only the fresh process started by run_cue.sh requests automatic loading.
        if scene:
            settings.set_string("/exts/nineball.cue/scene", "")
            self.wait = asyncio.ensure_future(self._open(scene))

    async def _open(self, scene):
        for _ in range(25):
            await self.app.next_update_async()
        stage = self.ctx.get_stage()
        if stage and not (self.ctx.is_new_stage() or stage.GetRootLayer().anonymous):
            carb.log_warn("Nineball: leaving existing stage open. Open NineBall.usd to start.")
            return
        if Path(scene).is_file():
            ok, msg = await self.ctx.open_stage_async(scene)
            if not ok:
                carb.log_error(f"Nineball: {msg}")
        for _ in range(20):
            await self.app.next_update_async()
        stage_window = ui.Workspace.get_window("Stage")
        if stage_window and stage_window.position_x > 0:
            self.window.setPosition(stage_window.position_x + 6, 54)
        self.show()

    def show(self):
        self.window.visible = True
        self.window.focus()

    def _visibility(self, visible):
        if not visible and self.table:
            self.table.close()
            self.table = None
            self.stage_id = None

    def _stop_worker(self, event):
        # Kit fast shutdown can exit without calling extension on_shutdown.
        self.subscription = None
        if self.table and self.table.predictor:
            self.table.predictor.close()
            self.table.predictor = None

    def on_shutdown(self):
        self.shutdown_sub = None
        self.subscription = None
        if self.wait and not self.wait.done():
            self.wait.cancel()
        if self.table:
            self.table.close()
            self.table = None
        menus.remove_menu_items(self.menu, "Window")
        omni.kit.actions.core.get_action_registry().deregister_all_actions_for_extension(self.ext_id)
        self.window.set_visibility_changed_fn(None)
        self.window.destroy()
        self.window = None

    def tr(self, zh, en):
        return zh if self.zh else en

    def _build(self):
        tr = self.tr
        self.models = {}
        self.spin_buttons = []
        with self.window.frame:
            with ui.ScrollingFrame(horizontal_scrollbar_policy=ui.ScrollBarPolicy.SCROLLBAR_ALWAYS_OFF):
                with ui.VStack(spacing=7, height=0):
                    ui.Spacer(height=2)
                    with ui.HStack(height=24):
                        ui.Label(
                            "  NINEBALL   /   " + tr("球桿控制", "CUE CONTROL"), name="heading", width=175
                        )
                        ui.Button(
                            tr("全景", "Table"), width=60, clicked_fn=lambda: self._camera("Overview")
                        )
                        ui.Button(tr("俯視", "Top"), width=60, clicked_fn=lambda: self._camera("Overhead"))
                        self.state = ui.Label("", alignment=ui.Alignment.RIGHT_CENTER)
                    self.turn = ui.Label("", height=22, alignment=ui.Alignment.CENTER)
                    self.notice = ui.Label(
                        tr("請開啟 NineBall.usd", "Open NineBall.usd"),
                        height=31,
                        alignment=ui.Alignment.CENTER,
                        word_wrap=True,
                    )
                    with ui.HStack(height=32, spacing=6, visible=False) as self.choice:
                        ui.Button(tr("接受球位", "Accept"), clicked_fn=lambda: self._decide(False))
                        ui.Button(tr("交還對手", "Pass back"), clicked_fn=lambda: self._decide(True))
                    self._build_map()
                    with ui.VStack(spacing=7, height=0) as controls:
                        self.controls = controls
                        self._slider("angle", tr("角度 (度)", "Aim (deg)"), -180, 180, 0.1)
                        with ui.HStack(spacing=5, height=27):
                            ui.Button("-0.5", clicked_fn=lambda: self._nudge(-0.5))
                            ui.Button("-0.1", clicked_fn=lambda: self._nudge(-0.1))
                            ui.Button(tr("瞄準最小號", "Aim lowest"), width=116, clicked_fn=self._aim)
                            ui.Button("+0.1", clicked_fn=lambda: self._nudge(0.1))
                            ui.Button("+0.5", clicked_fn=lambda: self._nudge(0.5))
                        self._slider("speed", tr("力道 m/s", "Cue m/s"), 0.3, 8.0, 0.05)
                        self.readout = ui.Label("", height=20, name="small", alignment=ui.Alignment.CENTER)
                        ui.Line(height=2, style={"color": 0xFF433A32})
                        with ui.HStack(height=23):
                            ui.Label(tr("  母球擊球點", "  CONTACT POINT"), name="heading")
                            ui.Label(
                                tr("拖曳圓盤  /  半徑 14 mm", "Drag pad  /  14 mm max"),
                                name="small",
                                alignment=ui.Alignment.RIGHT_CENTER,
                            )
                        with ui.HStack(height=PAD, spacing=10):
                            ui.Spacer(width=3)
                            self._pad()
                            with ui.VStack(spacing=5):
                                for zh, en, x, y in [
                                    ("推桿", "Follow", 0, 12),
                                    ("左塞", "Left", -11, 0),
                                    ("中心", "Center", 0, 0),
                                    ("右塞", "Right", 11, 0),
                                    ("拉桿", "Draw", 0, -12),
                                ]:
                                    self.spin_buttons.append(
                                        ui.Button(
                                            tr(zh, en),
                                            height=28,
                                            clicked_fn=lambda x=x, y=y: self._point(x, y),
                                        )
                                    )
                            ui.Spacer(width=3)
                        self._slider("spin_x", tr("左右 mm", "Side mm"), -14, 14, 0.1)
                        self._slider("spin_y", tr("高低 mm", "High mm"), -14, 14, 0.1)
                        with ui.HStack(height=29, spacing=5):
                            self.guide = ui.Button(
                                tr("隱藏預測", "Hide paths"), width=96, clicked_fn=self._guide
                            )
                            self.white_key = ui.Label(
                                tr("母球", "Cue"),
                                width=48,
                                alignment=ui.Alignment.CENTER,
                                style={"color": ACCENT},
                            )
                            self.target_key = ui.Label(
                                "", width=95, alignment=ui.Alignment.CENTER, style={"color": GOLD}
                            )
                            self.quality = ui.Label("", name="small", alignment=ui.Alignment.CENTER)
                    with ui.HStack(height=42, spacing=6):
                        self.place_button = ui.Button(
                            tr("開球擺位", "Break box"),
                            width=115,
                            visible=False,
                            clicked_fn=self._toggle_map,
                        )
                        self.push = ui.Button(
                            tr("宣告推球", "Push out"), width=124, visible=False, clicked_fn=self._push
                        )
                        self.shoot = ui.Button(tr("出  桿", "SHOOT"), name="fire", clicked_fn=self._fire)
                    ui.Spacer(height=2)
        self._enabled(False)

    def _build_map(self):
        with ui.VStack(height=0, spacing=5, visible=False) as self.map_group:
            with ui.HStack(height=MAP // 2):
                ui.Spacer()
                with ui.ZStack(width=MAP, height=MAP // 2):
                    ui.Rectangle(style={"background_color": 0xFF67615B, "border_radius": 6})
                    with ui.Placer(
                        width=MAP / 4, height=MAP / 4, offset_y=MAP / 8, stable_size=True
                    ) as self.box:
                        ui.Rectangle(style={"background_color": 0x885CC294})
                    for x in (0, MAP / 2 - 6, MAP - 12):
                        for y in (0, MAP / 2 - 12):
                            with ui.Placer(width=12, height=12, offset_x=x, offset_y=y, stable_size=True):
                                ui.Circle(style={"background_color": 0xFF241F19})
                    self.dots = []
                    for n in range(10):
                        with ui.Placer(width=9, height=9, stable_size=True) as dot:
                            self.dots.append(dot)
                            ui.Circle(
                                style={
                                    "background_color": 0xFFFFFFFF if n == 0 else GOLD,
                                    "border_color": 0xFF252525,
                                    "border_width": 1,
                                }
                            )
                    self.map_pad = ui.Rectangle(
                        width=MAP,
                        height=MAP // 2,
                        opaque_for_mouse_events=True,
                        style={"background_color": 0},
                        mouse_pressed_fn=self._map_press,
                        mouse_moved_fn=self._map_move,
                        mouse_released_fn=self._map_up,
                    )
                ui.Spacer()
            with ui.HStack(height=26, spacing=6):
                self.coords = []
                for title, limit in [("X mm", 1270), ("Y mm", 635)]:
                    ui.Label(title, width=52, alignment=ui.Alignment.RIGHT_CENTER)
                    model = ui.SimpleFloatModel(0.0, min=-limit, max=limit)
                    self.coords.append(model)
                    ui.FloatField(model=model, min=-limit, max=limit)
                    model.add_value_changed_fn(self._coord_change)

    def _map_press(self, x, y, button, *_):
        self.moving_white = button == 0
        self._map_move(x, y)

    def _map_move(self, x, y, *_):
        if self.moving_white and self._ready():
            self._place(
                2.54 * ((x - self.map_pad.screen_position_x) / MAP - 0.5),
                2.54 * (0.25 - (y - self.map_pad.screen_position_y) / MAP),
            )

    def _map_up(self, *_):
        self.moving_white = False

    def _coord_change(self, model):
        if not self.syncing and self._ready():
            self._place(*(m.get_value_as_float() * 0.001 for m in self.coords), fields=False)

    def _place(self, x, y, fields=True):
        t = self.table
        if t.place(x, y):
            self._legend()
        self._map_positions(x, y, fields)
        self._enabled(True)

    def _map_positions(self, x, y, fields=True):
        if fields:
            self.syncing = True
            try:
                for model, v in zip(self.coords, [x, y]):
                    model.set_value(round(1000 * v, 3))
            finally:
                self.syncing = False
        for i, dot in enumerate(self.dots):
            dot.visible = BALLS[i] in self.table.positions
            if dot.visible:
                u, v = (x, y) if not i else self.table.positions[BALLS[i]][0][:2]
                dot.offset_x = MAP * (0.5 + u / 2.54) - 4.5
                dot.offset_y = MAP * (0.25 - v / 2.54) - 4.5

    def _toggle_map(self):
        if self._ready():
            self.table.invalid = ""
            self._map_visible(not self.map_group.visible)
            self._enabled(True)

    def _map_visible(self, visible):
        self.map_group.visible = visible
        self.window.height = 906 if visible else 696
        if visible:
            self.box.visible = self.table.game.opening
            self._map_positions(*self.table.positions[WHITE][0][:2])

    def _slider(self, key, title, low, high, step):
        model = self.models[key] = ui.SimpleFloatModel(0.0, min=low, max=high)
        with ui.HStack(height=29, spacing=6):
            ui.Label("  " + title, width=85)
            ui.FloatSlider(model=model, min=low, max=high, step=step, format="%.2f", identifier=key)
            ui.FloatField(model=model, width=65, format="%.2f", min=low, max=high)
        model.add_value_changed_fn(lambda m: self._changed(key, m.get_value_as_float()))

    def _pad(self):
        mid = PAD / 2
        with ui.ZStack(width=PAD, height=PAD):
            ui.Circle(style={"background_color": 0xFFE5EBEF})
            for size, color in [(138, 0xFFBDC8CA), (136, 0xFFF3F6F8), (72, 0xFFD7DDDC), (70, 0xFFF3F6F8)]:
                with ui.Placer(
                    width=size,
                    height=size,
                    offset_x=mid - size / 2,
                    offset_y=mid - size / 2,
                    stable_size=True,
                ):
                    ui.Circle(width=size, height=size, style={"background_color": color})
            for w, h in [(1, 150), (150, 1)]:
                with ui.Placer(
                    width=w, height=h, offset_x=mid - w / 2, offset_y=mid - h / 2, stable_size=True
                ):
                    ui.Rectangle(width=w, height=h, style={"background_color": 0xFF938473})
            with ui.Placer(
                width=14, height=14, offset_x=mid - 7, offset_y=mid - 7, stable_size=True
            ) as self.mark:
                ui.Circle(
                    width=14,
                    height=14,
                    style={"background_color": 0xFF3544DB, "border_color": 0xFF182075, "border_width": 1.5},
                )
            self.pad = ui.Rectangle(
                width=PAD,
                height=PAD,
                style={"background_color": 0x00000000},
                opaque_for_mouse_events=True,
                mouse_pressed_fn=self._press,
                mouse_moved_fn=self._move,
                mouse_released_fn=self._release,
            )

    def _press(self, x, y, button, *_):
        self.drag = button == 0
        self._move(x, y)

    def _move(self, x, y, *_):
        if self.drag:
            self._point(
                (x - self.pad.screen_position_x - PAD / 2) * LIMIT / 74,
                (PAD / 2 - y + self.pad.screen_position_y) * LIMIT / 74,
            )

    def _release(self, *_):
        self.drag = False

    def _ready(self):
        return self.table and self.table.phase == "ready" and self.tl.is_stopped()

    def _point(self, x, y):
        if self._ready():
            self.table.spin_x, self.table.spin_y = clamp_point(x, y)
            self._sync()

    def _nudge(self, delta):
        if self._ready():
            self.models["angle"].set_value((self.table.angle + delta + 180) % 360 - 180)

    def _aim(self):
        if self._ready():
            self.models["angle"].set_value(self.table.auto_angle())

    def _changed(self, key, value):
        if not self.syncing and self._ready():
            setattr(self.table, key, value)
            self._point(self.table.spin_x, self.table.spin_y)

    def _camera(self, name):
        if self.table:
            from omni.kit.viewport.utility import get_active_viewport

            viewport = get_active_viewport()
            if viewport:
                viewport.camera_path = "/World/Views/" + name

    def _guide(self):
        if self._ready():
            self.table.show_line = not self.table.show_line
            self._sync()

    def _decide(self, back):
        if self._ready():
            self.table.game.decide(back)
            self._enabled(True)

    def _push(self):
        if self._ready() and self.table.game.can_push:
            game = self.table.game
            game.push = not game.push
            self._enabled(True)

    def _legend(self):
        t = self.table
        self.guide.text = (
            self.tr("隱藏預測", "Hide paths") if t.show_line else self.tr("顯示預測", "Show paths")
        )
        self.white_key.visible = self.target_key.visible = self.quality.visible = t.show_line
        self.target_key.text = (
            self.tr("目標 ", "Target ") + str(t.predicted) if t.predicted else self.tr("未碰球", "No hit")
        )
        self.quality.text = "PhysX" if t.refined else self.tr("即時估算", "Estimate")

    def _sync(self):
        t = self.table
        self.syncing = True
        try:
            for key, model in self.models.items():
                model.set_value(getattr(t, key))
        finally:
            self.syncing = False
        self.mark.offset_x = PAD / 2 - 7 + t.spin_x * 74 / LIMIT
        self.mark.offset_y = PAD / 2 - 7 - t.spin_y * 74 / LIMIT
        t.preview()
        self._legend()
        self.readout.text = (
            self.tr("母球初速", "Ball speed")
            + f"  {t.plan.velocity.GetLength():.2f} m/s     "
            + self.tr("轉速", "Spin")
            + f"  {t.plan.spin.GetLength() / 6:.0f} rpm"
        )

    def _fire(self):
        if self._ready():
            if self.table.game.winner:
                self.table.next_rack()
                self._sync()
                self._enabled(True)
                return
            self.table.fire()
            if self.table.phase != "stroke":
                return
            self._map_visible(False)
            self._enabled(False)

    def _enabled(self, ready):
        t = self.table
        tr = self.tr
        self.controls.enabled = self.shoot.enabled = ready
        self.map_group.enabled = ready
        self.state.text = (
            tr("準備  ", "READY  ")
            if ready
            else tr("進行中  ", "IN PLAY  ")
            if t
            else tr("等待球桌  ", "NO TABLE  ")
        )
        if not t:
            self.choice.visible = self.map_group.visible = self.push.visible = self.place_button.visible = (
                False
            )
            self.turn.text = ""
            return
        g = t.game
        self.controls.enabled = ready and not (g.choice or g.winner)
        self.shoot.enabled = ready and not (g.choice or t.invalid)
        self.shoot.text = tr("下一局", "Next rack") if g.winner else tr("出  桿", "SHOOT")
        self.push.visible = ready and g.can_push
        self.push.text = tr("取消推球", "Cancel push") if g.push else tr("宣告推球", "Push out")
        self.choice.visible = bool(ready and g.choice)
        self.place_button.visible = ready and (g.hand or g.opening)
        self.place_button.text = (
            tr("收合擺位", "Hide map") if self.map_group.visible else tr("擺放母球", "Place white")
        )
        target = t.lowest()
        self.turn.text = (
            f"P{g.player}    "
            + tr("先碰", "Hit")
            + f" {target}    |    "
            + tr("連犯", "Fouls")
            + f"   P1  {g.fouls[1]}    P2  {g.fouls[2]}"
        )
        if g.fouls[g.player] == 2:
            self.turn.text += tr("   再犯判負", "   On two!")
        note = tr(*REASONS[g.result])
        if not ready:
            note = tr("球停後自動判定", "Scoring after balls stop")
        elif g.winner:
            self.turn.text = f"P{g.winner}  " + tr("贏得本局", "wins the rack")
        elif t.invalid:
            note = tr("無效位置，請避開庫邊、子球和限制區", "Invalid position. Choose a clear spot.")
        elif g.hand:
            note += tr("，自由球可拖曳擺位", " / Ball in hand. Drag to place.")
        elif g.push:
            note = tr("已宣告推球，免首碰和碰庫限制", "Push out declared. No first-hit or rail required.")
        elif self.map_group.visible:
            note = tr("在綠色開球區內拖曳母球", "Drag within the green break box")
        self.notice.text = note

    def _tick(self, event):
        if not self.window.visible:
            return
        try:
            sid = self.ctx.get_stage_id()
            if self.stage_id != sid:
                if self.table:
                    self.table.close()
                self.table = None
                self.stage_id = sid
                self.notice.text = self.tr("請開啟 NineBall.usd", "Open NineBall.usd")
                self._enabled(False)
                stage = self.ctx.get_stage()
                if compatible(stage):
                    if not self.tl.is_stopped():
                        self.stage_id = None
                        self.notice.text = self.tr("請先停止時間軸", "Stop the timeline first")
                        return
                    self.table = Table(stage)
                    self._sync()
                    self._enabled(True)
            if not self.table:
                return
            old = self.table.phase
            msg = self.table.update(min(0.05, event.payload.get("dt", 0.016)))
            if msg == "refined":
                self._legend()
            if self.table.phase == "ready" and old != "ready":
                self._map_visible(self.table.game.hand)
                self._sync()
            ready = bool(self._ready())
            if old != self.table.phase or ready != self.map_group.enabled:
                self._enabled(ready)
                if self.table.phase == "ready" and not ready:
                    self.notice.text = self.tr("請停止時間軸，再按出桿", "Stop timeline, then use SHOOT")
        except Exception:
            carb.log_error(traceback.format_exc())
            if self.table:
                self.table.close()
                self.table = None
            self._enabled(False)
            self.notice.text = self.tr("請重新開啟 NineBall.usd", "Reopen NineBall.usd")
