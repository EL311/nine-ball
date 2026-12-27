// Shared close-ups in both the overhead and WebGL views.
const ritualControls = (() => {
  const card = document.querySelector("#moment"),
    g = card.querySelector("canvas").getContext("2d");
  const buttons = document.querySelectorAll("#rituals button"),
    meter = document.querySelector("#stickLeft");
  const labels = { light: "點菸", smoke: "抽菸", drink: "喝飲料", chalk: "擦巧克" };
  let seen = null,
    playing = false,
    allowed = false,
    puffs = 0;
  function refresh() {
    for (const b of buttons) {
      const k = b.dataset.kind;
      b.disabled = !allowed || playing || (k === "light" && puffs > 0) || (k === "smoke" && !puffs);
      if (k === "smoke") b.title = puffs ? "剩 " + puffs + " 口" : "請先點菸";
    }
  }
  const clamp = (x) => Math.min(1, Math.max(0, x));
  function paint(x, y, w, h, r, color) {
    g.fillStyle = color;
    g.beginPath();
    g.roundRect(x, y, w, h, r);
    g.fill();
  }
  function shade(y, h, ...colors) {
    const gradient = g.createLinearGradient(0, y, 0, y + h);
    colors.forEach((c, i) => gradient.addColorStop(i / (colors.length - 1), c));
    return gradient;
  }
  function finger(x, y, length) {
    paint(x, y, length, 23, 12, shade(y, 23, "#ffd3a8", "#ce835d", "#884837"));
    paint(x + length - 22, y + 4, 17, 11, 6, "#ffc8ad");
  }
  function chalk(t, lift) {
    g.save();
    g.translate(174, 93);
    g.rotate(-0.16);
    paint(-200, -10, 191, 20, 3, shade(-10, 20, "#ae6839", "#ffe0a6", "#804526"));
    paint(-44, -10, 41, 20, 1, shade(-10, 20, "#c2beb2", "#fffef4", "#8d887b"));
    paint(-6, -10, 7, 20, 3, t > 0.28 ? "#45baff" : "#424455");
    const rub = Math.sin(t * 30);
    g.translate(4 + 66 * (1 - lift), rub * 9);
    g.rotate(0.16 * rub);
    finger(32, 0, 162);
    paint(-5, -26, 52, 52, 5, "#1c6b99");
    paint(-5, -26, 10, 52, 4, "#59c8ff");
    paint(6, -22, 38, 44, 3, "#123351");
    paint(9, -19, 32, 38, 2, "#226498");
    g.fillStyle = "#dbff63";
    g.font = "bold 23px Arial";
    g.fillText("9", 18, 9);
    g.save();
    g.translate(245, -25);
    g.scale(-1, 1);
    finger(0, 0, 228);
    g.restore();
    g.restore();
    if (t > 0.19 && t < 0.88)
      for (let i = 0; i < 32; i++) {
        const u = (t * 3 + i * 0.319) % 1;
        paint(174 + Math.sin(i * 73) * 38 * u, 95 + u * 71 - 20 * Math.sin(4 * u), 2, 2, 1, "#5ebdff");
      }
  }
  function drink(t, lift, count) {
    g.save();
    g.translate(178, 109 - 25 * lift);
    g.rotate(-0.78 * lift);
    paint(-228, -11, 181, 71, 25, shade(-11, 71, "#de966b", "#914331"));
    finger(-220, -8, 245);
    paint(-41, -57, 82, 119, 13, "#c5e9ff44");
    g.save();
    g.beginPath();
    g.roundRect(-36, -52, 72, 107, 8);
    g.clip();
    g.rotate(0.78 * lift);
    const surface = 53 - 18 * (count - clamp((t - 0.35) * 3)) - 15 * lift;
    paint(-92, surface, 184, 140, 0, shade(surface, 90, "#ffd76c", "#df6813", "#883619"));
    for (let i = 0; i < 3; i++) {
      g.save();
      g.translate((i - 1) * 19, surface + 8 + Math.sin(i + 9 * t) * 4);
      g.rotate(i + t);
      paint(-10, -10, 21, 21, 4, "#fff9");
      paint(-7, -7, 15, 15, 3, "#d6eaff66");
      g.restore();
    }
    g.restore();
    paint(-39, -58, 78, 5, 2, "#edfaff");
    paint(26, -48, 5, 90, 2, "#fff7");
    for (let i = 0; i < 3; i++) finger(-106, -7 + i * 22, 95 - i * 6);
    g.restore();
  }
  function cigarette(t, lift, start, lighting) {
    const burn = lighting ? 0 : clamp((t - 0.25) * 2);
    const x = 103 + (lighting ? 8 : start - burn) * 18;
    g.save();
    g.translate(0, 10 - 14 * lift);
    finger(-39, 83, 125);
    paint(45, 79, 60, 13, 2, shade(79, 13, "#d3903e", "#ffce87", "#a95626"));
    paint(103, 79, x - 101, 13, 1, shade(79, 13, "#fff", "#eee9d7", "#95999d"));
    paint(98, 79, 2, 13, 0, "#fff8");
    finger(-25, 91, 118);
    if (lighting) {
      g.save();
      g.translate(254, 93 + (1 - lift) * 96);
      paint(-18, 15, 39, 82, 8, shade(15, 82, "#fc5b48", "#932434"));
      paint(-18, 5, 39, 20, 3, "#afbfcb");
      paint(-14, 8, 7, 11, 2, "#52616d");
      finger(2, 29, 122);
      if (t > 0.2 && t < 0.78) {
        g.fillStyle = shade(-44, 52, "#ff5211", "#ffcf3f", "#8adfff");
        g.beginPath();
        g.moveTo(-4, 7);
        g.bezierCurveTo(-36, -7, -8, -24, -10 + 4 * Math.sin(83 * t), -43);
        g.quadraticCurveTo(13, -6, -4, 7);
        g.fill();
        paint(-10, -12, 8, 18, 4, "#fff9c0");
      }
      g.restore();
    }
    if ((!lighting || t > 0.35) && start > burn) {
      g.shadowColor = "#ff5e16";
      g.shadowBlur = 12 + 27 * lift;
      paint(x - 3, 79, 5, 13, 2, "#ff8235");
      g.shadowBlur = 0;
      for (let i = 0; i < 3; i++) {
        g.beginPath();
        g.moveTo(x, 81);
        const wave = 24 * Math.sin(i + 9 * t);
        g.bezierCurveTo(x + wave, 55, x - wave, 41, x + wave, 6);
        g.strokeStyle = shade(6, 75, "#ffffff00", "#eef8ff55");
        g.lineWidth = 2 + i;
        g.stroke();
      }
    }
    g.restore();
    if (!lighting && t > 0.53) {
      const f = (t - 0.53) / 0.47;
      for (let i = 0; i < 15; i++) {
        g.fillStyle = "rgba(224,239,255," + 0.13 * (1 - f) + ")";
        g.beginPath();
        g.arc(24 + f * (115 + 7 * i), 70 - 52 * f + Math.sin(i * 4) * 24 * f, 7 + f * 36, 0, 7);
        g.fill();
      }
    }
  }
  function show(event) {
    playing = true;
    card.hidden = false;
    const { kind, before } = event;
    card.querySelector("span").textContent = "P" + event.player + " · " + labels[kind];
    const end = performance.now() + event.remaining * 1000;
    function frame(now) {
      const t = clamp(1 - (end - now) / 1800);
      if (t >= 1) {
        playing = false;
        card.hidden = true;
        refresh();
        return;
      }
      const lift = Math.sin(Math.PI * 0.5 * clamp(Math.min(t, 1 - t) * 4));
      card.style.opacity = String(Math.min(1, lift * 2));
      g.setTransform(2, 0, 0, 2, 0, 0);
      g.clearRect(0, 0, 360, 165);
      if (kind === "chalk") chalk(t, lift);
      else if (kind === "drink") drink(t, lift, before.drinks || 5);
      else cigarette(t, lift, kind === "light" ? 8 : before.puffs, kind === "light");
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }
  return (s, can) => {
    allowed = can;
    const props = s.props[(s.seat || s.player) - 1];
    puffs = props.puffs;
    meter.style.setProperty("--left", 7 + 3 * puffs + "px");
    meter.classList.toggle("empty", !puffs);
    document.querySelector("#cupLeft").textContent = props.drinks ? props.drinks + "/5" : "續杯";
    if (s.gesture && seen !== s.gesture.id && s.gesture.remaining > 0) {
      seen = s.gesture.id;
      show(s.gesture);
    }
    refresh();
  };
})();
