"""Offline 2-Click Roche Combur 10 Pad Annotator for YOLOv8.

Runs a local web server at http://127.0.0.1:8765 (pure Python stdlib — zero extra deps).

Workflow:
  1. Click center of bottom-most pad (near plastic handle -> class 0: sg).
  2. Click center of top-most pad (tip -> class 10: compensation_pad when 11 pads,
     or class 9: ery when 10 pads).
  3. Drag either endpoint or adjust box width/height sliders if needed.
  4. Press Enter / Space (or click Save & Next) to write exact YOLO .txt labels into
     data/annotation/yolo_combur10/labels/raw/<stem>.txt.
"""

import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
YOLO_ROOT = PROJECT_ROOT / "data" / "annotation" / "yolo_combur10"
IMAGES_DIR = YOLO_ROOT / "images" / "raw"
LABELS_DIR = YOLO_ROOT / "labels" / "raw"

CLASS_NAMES = [
    "sg", "ph", "leu", "nit", "pro", "glu", "ket", "ubg", "bil", "ery", "compensation_pad"
]

HTML_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>NALAM THEDI — 2-Click Pad Annotator</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Segoe UI", system-ui, sans-serif; background: #0B1F33; color: #F1F5F9; display: flex; flex-direction: column; height: 100vh; overflow: hidden; }
  header { background: #081523; border-bottom: 1px solid #1E3A5F; padding: 10px 18px; display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  header h1 { margin: 0; font-size: 15px; font-weight: 600; color: #fff; }
  .badge { font-family: ui-monospace, monospace; font-size: 12px; padding: 3px 10px; border-radius: 999px; background: #0F2942; border: 1px solid #1E4976; color: #5EEAD4; }
  .main { flex: 1; display: flex; min-height: 0; }
  .canvas-wrap { flex: 1; position: relative; display: flex; align-items: center; justify-content: center; background: #060F1A; overflow: hidden; padding: 12px; }
  canvas { max-width: 100%; max-height: 100%; cursor: crosshair; box-shadow: 0 4px 24px rgba(0,0,0,0.5); background: #111; }
  .hint { position: absolute; top: 14px; left: 50%; transform: translateX(-50%); background: rgba(8,21,35,0.88); border: 1px solid #14B8A6; color: #CCFBF1; font-size: 12px; padding: 6px 14px; border-radius: 999px; pointer-events: none; white-space: nowrap; }
  .side { width: 320px; background: #0F2942; border-left: 1px solid #1E3A5F; display: flex; flex-direction: column; padding: 14px; gap: 12px; overflow-y: auto; }
  .card { background: #0B1F33; border: 1px solid #1E3A5F; border-radius: 8px; padding: 12px; display: flex; flex-direction: column; gap: 8px; }
  .label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: #94A3B8; font-weight: 600; }
  .row { display: flex; gap: 8px; align-items: center; }
  .row > * { flex: 1; }
  button { font-family: inherit; font-size: 12px; font-weight: 600; padding: 8px 10px; border-radius: 6px; border: 1px solid #2A4C73; background: #173A5B; color: #F8FAFC; cursor: pointer; }
  button:hover:not(:disabled) { background: #214E78; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  .btn-save { background: #0D9488; border-color: #14B8A6; color: #fff; font-size: 13px; padding: 10px; }
  .btn-save:hover:not(:disabled) { background: #0F766E; }
  .btn-danger { background: #7F1D1D; border-color: #B91C1C; }
  .btn-danger:hover:not(:disabled) { background: #991B1B; }
  input[type=range] { width: 100%; accent-color: #14B8A6; }
  select { background: #173A5B; color: #fff; border: 1px solid #2A4C73; border-radius: 6px; padding: 6px; font-size: 12px; }
  .progress { height: 6px; background: #173A5B; border-radius: 99px; overflow: hidden; }
  .progress > div { height: 100%; background: #14B8A6; transition: width 0.2s; }
  .img-list { max-height: 220px; overflow-y: auto; border: 1px solid #1E3A5F; border-radius: 6px; background: #081523; }
  .img-item { padding: 5px 8px; font-family: ui-monospace, monospace; font-size: 11px; display: flex; justify-content: space-between; cursor: pointer; border-bottom: 1px solid #0F2942; }
  .img-item:hover { background: #173A5B; }
  .img-item.active { background: #0D9488; color: #fff; }
  .dot-ok { color: #5EEAD4; }
  .dot-no { color: #FCD34D; }
  .kbd { font-family: ui-monospace, monospace; font-size: 10px; background: #173A5B; padding: 1px 5px; border-radius: 3px; color: #CBD5E1; }
  .toast { position: fixed; bottom: 16px; left: 16px; background: #0D9488; color: #fff; padding: 8px 14px; border-radius: 6px; font-size: 12px; font-weight: 600; opacity: 0; transition: opacity 0.2s; pointer-events: none; }
  .toast.show { opacity: 1; }
</style>
</head>
<body>
<header>
  <div style="display:flex;align-items:center;gap:12px;">
    <h1>NALAM THEDI · 2-Click Pad Annotator</h1>
    <span class="badge" id="fileBadge">—</span>
  </div>
  <div style="display:flex;align-items:center;gap:10px;">
    <span class="badge" id="progressBadge">0 / 0 labeled</span>
  </div>
</header>

<div class="main">
  <div class="canvas-wrap">
    <div class="hint" id="hint">Click 1: center of BOTTOM pad (near handle · sg)</div>
    <canvas id="cv"></canvas>
  </div>

  <aside class="side">
    <div class="card">
      <div class="label">Progress</div>
      <div class="progress"><div id="progBar" style="width:0%"></div></div>
      <div class="row">
        <button id="prevBtn">← Prev</button>
        <button id="nextBtn">Next →</button>
      </div>
      <label style="font-size:11px;color:#CBD5E1;display:flex;align-items:center;gap:6px;">
        <input type="checkbox" id="unlabeledOnly" /> Jump unlabeled only
      </label>
    </div>

    <div class="card">
      <div class="label">Pad Grid Settings</div>
      <div class="row">
        <span style="font-size:12px;">Pads:</span>
        <select id="padCount">
          <option value="11" selected>11 (sg→ery + tip pad)</option>
          <option value="10">10 (sg→ery only)</option>
        </select>
      </div>
      <div>
        <div class="row"><span style="font-size:11px;color:#CBD5E1;">Box Width</span><span id="bwVal" style="font-size:11px;font-family:monospace;text-align:right;">0.65</span></div>
        <input type="range" id="bwSlider" min="0.25" max="1.20" step="0.02" value="0.65" />
      </div>
      <div>
        <div class="row"><span style="font-size:11px;color:#CBD5E1;">Box Height</span><span id="bhVal" style="font-size:11px;font-family:monospace;text-align:right;">0.60</span></div>
        <input type="range" id="bhSlider" min="0.25" max="0.98" step="0.02" value="0.60" />
      </div>
      <div style="font-size:11px;color:#94A3B8;line-height:1.4;">
        After placing 2 clicks, <b>drag either dot</b> to fine-tune alignment!
      </div>
    </div>

    <div class="card">
      <button class="btn-save" id="saveBtn" disabled>Save &amp; Next (Enter / Space)</button>
      <div class="row">
        <button id="resetBtn">Reset (R)</button>
        <button class="btn-danger" id="delBtn" disabled>Delete Label</button>
      </div>
      <div style="font-size:11px;color:#94A3B8;">
        Shortcuts: <span class="kbd">Enter</span>/<span class="kbd">Space</span> save · <span class="kbd">R</span> reset · <span class="kbd">←</span>/<span class="kbd">→</span> nav
      </div>
    </div>

    <div class="card" style="flex:1;min-height:140px;">
      <div class="label">Images (<span id="listCount">0</span>)</div>
      <div class="img-list" id="imgList"></div>
    </div>
  </aside>
</div>
<div class="toast" id="toast"></div>

<script>
const CLASS_NAMES = ["sg","ph","leu","nit","pro","glu","ket","ubg","bil","ery","compensation_pad"];
const cv = document.getElementById("cv");
const ctx = cv.getContext("2d");
const hintEl = document.getElementById("hint");
const toastEl = document.getElementById("toast");

let items = [];
let idx = 0;
let img = new Image();
let imgW = 1, imgH = 1;
let p1 = null; // bottom pad (sg) in natural image coords
let p2 = null; // top pad (tip) in natural image coords
let dragging = null;

const bwSlider = document.getElementById("bwSlider");
const bhSlider = document.getElementById("bhSlider");
const padCountSel = document.getElementById("padCount");

function toast(msg) {
  toastEl.textContent = msg;
  toastEl.classList.add("show");
  setTimeout(() => toastEl.classList.remove("show"), 1600);
}

function computeBoxes() {
  if (!p1 || !p2) return [];
  const n = parseInt(padCountSel.value, 10);
  const dx = p2.x - p1.x;
  const dy = p2.y - p1.y;
  const totalLen = Math.hypot(dx, dy);
  const spacing = totalLen / Math.max(1, n - 1);
  const bw = spacing * parseFloat(bwSlider.value);
  const bh = spacing * parseFloat(bhSlider.value);
  // Swap box axes if strip is roughly horizontal
  const isHoriz = Math.abs(dx) > Math.abs(dy);
  const w = isHoriz ? bh : bw;
  const h = isHoriz ? bw : bh;

  const boxes = [];
  for (let i = 0; i < n; i++) {
    const t = n === 1 ? 0 : i / (n - 1);
    const cx = p1.x + dx * t;
    const cy = p1.y + dy * t;
    boxes.push({ cls: i, name: CLASS_NAMES[i], cx, cy, w, h });
  }
  return boxes;
}

function render() {
  if (!img.complete || !img.naturalWidth) return;
  cv.width = img.naturalWidth;
  cv.height = img.naturalHeight;
  ctx.drawImage(img, 0, 0);

  if (p1 && p2) {
    // Guide line
    ctx.strokeStyle = "rgba(20, 184, 166, 0.7)";
    ctx.lineWidth = Math.max(2, imgW * 0.0025);
    ctx.beginPath(); ctx.moveTo(p1.x, p1.y); ctx.lineTo(p2.x, p2.y); ctx.stroke();

    const boxes = computeBoxes();
    boxes.forEach((b, i) => {
      const x = b.cx - b.w / 2;
      const y = b.cy - b.h / 2;
      const isTip = i === boxes.length - 1;
      ctx.strokeStyle = i === 0 ? "#A855F7" : isTip ? "#22D3EE" : "#14B8A6";
      ctx.lineWidth = Math.max(2.5, imgW * 0.003);
      ctx.strokeRect(x, y, b.w, b.h);
      ctx.fillStyle = "rgba(11, 31, 51, 0.78)";
      const fontSize = Math.max(14, Math.round(imgW * 0.018));
      ctx.font = `bold ${fontSize}px monospace`;
      const lbl = `${i}:${b.name}`;
      const tx = b.cx + b.w / 2 + 6;
      const ty = b.cy + fontSize * 0.35;
      ctx.fillText(lbl, tx + 1, ty + 1);
      ctx.fillStyle = i === 0 ? "#E9D5FF" : isTip ? "#A5F3FC" : "#99F6E4";
      ctx.fillText(lbl, tx, ty);
    });
  }

  // Draw endpoint handles
  [[p1, "#A855F7"], [p2, "#22D3EE"]].forEach(([pt, col]) => {
    if (!pt) return;
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.arc(pt.x, pt.y, Math.max(8, imgW * 0.012), 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 2;
    ctx.stroke();
  });

  if (!p1) hintEl.textContent = "Click 1: center of BOTTOM pad (near handle · 0:sg)";
  else if (!p2) hintEl.textContent = "Click 2: center of TOP pad (tip · compensation_pad / ery)";
  else hintEl.textContent = "Drag dots to fine-tune · Press Enter / Space to Save & Next";

  document.getElementById("saveBtn").disabled = !(p1 && p2);
}

function getCanvasCoords(e) {
  const rect = cv.getBoundingClientRect();
  return {
    x: (e.clientX - rect.left) * (cv.width / rect.width),
    y: (e.clientY - rect.top) * (cv.height / rect.height),
  };
}

cv.addEventListener("mousedown", (e) => {
  const pt = getCanvasCoords(e);
  const hitR = Math.max(22, imgW * 0.032);
  if (p1 && Math.hypot(pt.x - p1.x, pt.y - p1.y) <= hitR) { dragging = "p1"; return; }
  if (p2 && Math.hypot(pt.x - p2.x, pt.y - p2.y) <= hitR) { dragging = "p2"; return; }
  if (!p1) p1 = pt;
  else if (!p2) p2 = pt;
  else p2 = pt;
  render();
});
window.addEventListener("mousemove", (e) => {
  if (!dragging) return;
  const pt = getCanvasCoords(e);
  if (dragging === "p1") p1 = pt;
  else if (dragging === "p2") p2 = pt;
  render();
});
window.addEventListener("mouseup", () => { dragging = null; });

bwSlider.addEventListener("input", () => { document.getElementById("bwVal").textContent = parseFloat(bwSlider.value).toFixed(2); render(); });
bhSlider.addEventListener("input", () => { document.getElementById("bhVal").textContent = parseFloat(bhSlider.value).toFixed(2); render(); });
padCountSel.addEventListener("change", render);

function updateSidebar() {
  const labeled = items.filter((it) => it.labeled).length;
  document.getElementById("progressBadge").textContent = `${labeled} / ${items.length} labeled`;
  document.getElementById("progBar").style.width = items.length ? `${(labeled / items.length) * 100}%` : "0%";
  document.getElementById("listCount").textContent = String(items.length);

  const listEl = document.getElementById("imgList");
  listEl.innerHTML = "";
  items.forEach((it, i) => {
    const div = document.createElement("div");
    div.className = "img-item" + (i === idx ? " active" : "");
    div.innerHTML = `<span>${it.filename}</span><span class="${it.labeled ? "dot-ok" : "dot-no"}">${it.labeled ? "✓" : "○"}</span>`;
    div.onclick = () => loadIndex(i);
    listEl.appendChild(div);
  });
}

async function loadIndex(newIdx) {
  if (!items.length) return;
  idx = Math.max(0, Math.min(items.length - 1, newIdx));
  const item = items[idx];
  document.getElementById("fileBadge").textContent = `${idx + 1}/${items.length} · ${item.filename}`;
  document.getElementById("delBtn").disabled = !item.labeled;
  p1 = null; p2 = null;

  const res = await fetch(`/api/label?file=${encodeURIComponent(item.filename)}`);
  const lblData = await res.json();

  img = new Image();
  img.onload = () => {
    imgW = img.naturalWidth;
    imgH = img.naturalHeight;
    if (lblData.boxes && lblData.boxes.length >= 2) {
      const first = lblData.boxes[0];
      const last = lblData.boxes[lblData.boxes.length - 1];
      padCountSel.value = lblData.boxes.length === 10 ? "10" : "11";
      p1 = { x: first.xc * imgW, y: first.yc * imgH };
      p2 = { x: last.xc * imgW, y: last.yc * imgH };
    }
    render();
  };
  img.src = `/image/${encodeURIComponent(item.filename)}`;
  updateSidebar();
}

function goNext() {
  const onlyUn = document.getElementById("unlabeledOnly").checked;
  if (!onlyUn) { loadIndex((idx + 1) % items.length); return; }
  for (let step = 1; step <= items.length; step++) {
    const ni = (idx + step) % items.length;
    if (!items[ni].labeled) { loadIndex(ni); return; }
  }
  toast("All images labeled!");
}

async function saveCurrent() {
  if (!p1 || !p2) return;
  const item = items[idx];
  const boxes = computeBoxes().map((b) => ({
    cls: b.cls,
    xc: Math.max(0, Math.min(1, b.cx / imgW)),
    yc: Math.max(0, Math.min(1, b.cy / imgH)),
    w: Math.max(0.001, Math.min(1, b.w / imgW)),
    h: Math.max(0.001, Math.min(1, b.h / imgH)),
  }));
  const res = await fetch("/api/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filename: item.filename, boxes }),
  });
  if (res.ok) {
    items[idx].labeled = true;
    toast(`Saved ${boxes.length} boxes → ${item.filename}`);
    goNext();
  } else {
    toast("Save failed!");
  }
}

async function deleteCurrentLabel() {
  const item = items[idx];
  const res = await fetch(`/api/label?file=${encodeURIComponent(item.filename)}`, { method: "DELETE" });
  if (res.ok) {
    items[idx].labeled = false;
    p1 = null; p2 = null;
    document.getElementById("delBtn").disabled = true;
    render();
    updateSidebar();
    toast("Label deleted");
  }
}

document.getElementById("saveBtn").onclick = saveCurrent;
document.getElementById("resetBtn").onclick = () => { p1 = null; p2 = null; render(); };
document.getElementById("delBtn").onclick = deleteCurrentLabel;
document.getElementById("prevBtn").onclick = () => loadIndex((idx - 1 + items.length) % items.length);
document.getElementById("nextBtn").onclick = goNext;

window.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); saveCurrent(); }
  else if (e.key === "r" || e.key === "R") { p1 = null; p2 = null; render(); }
  else if (e.key === "ArrowRight") goNext();
  else if (e.key === "ArrowLeft") loadIndex((idx - 1 + items.length) % items.length);
});

async function init() {
  const res = await fetch("/api/images");
  items = await res.json();
  const firstUn = items.findIndex((it) => !it.labeled);
  loadIndex(firstUn >= 0 ? firstUn : 0);
}
init();
</script>
</body>
</html>
"""


class AnnotatorHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, data, status=200):
        raw = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if parsed.path == "/api/images":
            LABELS_DIR.mkdir(parents=True, exist_ok=True)
            imgs = sorted(
                p for p in IMAGES_DIR.iterdir()
                if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
            )
            payload = [
                {"filename": p.name, "labeled": (LABELS_DIR / f"{p.stem}.txt").exists()}
                for p in imgs
            ]
            self._send_json(payload)
            return

        if parsed.path == "/api/label":
            qs = parse_qs(parsed.query)
            fname = Path(unquote(qs.get("file", [""])[0])).name
            lbl_path = LABELS_DIR / f"{Path(fname).stem}.txt"
            boxes = []
            if lbl_path.exists():
                for line in lbl_path.read_text(encoding="utf-8").splitlines():
                    parts = line.strip().split()
                    if len(parts) == 5:
                        boxes.append({
                            "cls": int(parts[0]),
                            "xc": float(parts[1]),
                            "yc": float(parts[2]),
                            "w": float(parts[3]),
                            "h": float(parts[4]),
                        })
            self._send_json({"filename": fname, "boxes": boxes})
            return

        if parsed.path.startswith("/image/"):
            fname = Path(unquote(parsed.path[len("/image/"):])).name
            img_path = (IMAGES_DIR / fname).resolve()
            if not img_path.is_relative_to(IMAGES_DIR.resolve()) or not img_path.exists():
                self.send_error(404)
                return
            mime = mimetypes.guess_type(img_path.name)[0] or "image/jpeg"
            raw = img_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        self.send_error(404)

    def do_POST(self):
        if self.path != "/api/save":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        fname = Path(body["filename"]).name
        boxes = body.get("boxes", [])
        if not boxes:
            self._send_json({"error": "No boxes"}, status=400)
            return
        LABELS_DIR.mkdir(parents=True, exist_ok=True)
        lbl_path = (LABELS_DIR / f"{Path(fname).stem}.txt").resolve()
        if not lbl_path.is_relative_to(LABELS_DIR.resolve()):
            self._send_json({"error": "Invalid path"}, status=400)
            return
        lines = [
            f"{int(b['cls'])} {float(b['xc']):.6f} {float(b['yc']):.6f} {float(b['w']):.6f} {float(b['h']):.6f}"
            for b in boxes
        ]
        lbl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self._send_json({"saved": True, "file": lbl_path.name, "count": len(lines)})

    def do_DELETE(self):
        parsed = urlparse(self.path)
        if parsed.path != "/api/label":
            self.send_error(404)
            return
        qs = parse_qs(parsed.query)
        fname = Path(unquote(qs.get("file", [""])[0])).name
        lbl_path = (LABELS_DIR / f"{Path(fname).stem}.txt").resolve()
        if lbl_path.is_relative_to(LABELS_DIR.resolve()) and lbl_path.exists():
            lbl_path.unlink()
        self._send_json({"deleted": True})


if __name__ == "__main__":
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    LABELS_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 8765), AnnotatorHandler)
    print("NALAM THEDI 2-Click Pad Annotator running at http://127.0.0.1:8765")
    print(f"Images: {IMAGES_DIR}")
    print(f"Labels: {LABELS_DIR}")
    server.serve_forever()
