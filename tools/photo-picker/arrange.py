#!/usr/bin/env python3
"""
Mission picture-page arranger — no server, same style as picker.py.

  python3 arrange.py menu                 # which letters are ready / arranged
  python3 arrange.py design --entry 7     # open the drag/crop/resize canvas editor
  python3 arrange.py apply                # save the most recent ~/Downloads/layout-*.json
  python3 arrange.py render --entry 7     # render the final print PDF from the saved layout
  python3 arrange.py render --all         # re-render every entry that has a saved layout
"""
import argparse, base64, glob, json, os, subprocess, sys, tempfile
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import picker

HERE = os.path.dirname(os.path.abspath(__file__))
LAYOUTS_ROOT = "/home/zach/lukes-mission-book/photos/layouts"
PICTURE_PAGES_ROOT = "/home/zach/lukes-mission-book/drafts/picture-pages"
DESIGN_PATH = os.path.join(HERE, "design.html")
DOWNLOADS = os.path.expanduser("~/Downloads")
os.makedirs(LAYOUTS_ROOT, exist_ok=True)
os.makedirs(PICTURE_PAGES_ROOT, exist_ok=True)

PAGE_IN = 8.75  # inches, matches the text-page bleed size (8.5in trim + 0.125in bleed/side)
MARGIN_IN = 0.625


def layout_path_for(entry):
    return os.path.join(LAYOUTS_ROOT, f"{picker.entry_dir_name(entry)}.json")


def load_layout(entry):
    p = layout_path_for(entry)
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return {"entry": entry, "pages": [{"photos": []}]}


def layout_has_content(data):
    return any(page.get("photos") for page in data.get("pages", []))


def selected_photos_dir(entry):
    return os.path.join(picker.SELECTED_ROOT, picker.entry_dir_name(entry))


def extracted_photos_dir(entry):
    return os.path.join(picker.EXTRACTED_ROOT, picker.entry_dir_name(entry))


def tray_files(entry):
    """Every photo available to arrange for this letter: picked photos (from
    photos/selected/) plus the original email's own inline photos (from
    drafts/extracted-photos/), preferring each inline photo's captioned
    ("_labeled") version over its plain copy when both exist."""
    files = []  # list of (filename, abspath)

    sel_dir = selected_photos_dir(entry)
    if os.path.isdir(sel_dir):
        for fname in sorted(os.listdir(sel_dir)):
            abspath = os.path.join(sel_dir, fname)
            if os.path.isfile(abspath):
                files.append((fname, abspath))

    ext_dir = extracted_photos_dir(entry)
    if os.path.isdir(ext_dir):
        names = sorted(os.listdir(ext_dir))
        labeled_bases = {n[:-len("_labeled.jpg")] for n in names if n.endswith("_labeled.jpg")}
        for fname in names:
            abspath = os.path.join(ext_dir, fname)
            if not os.path.isfile(abspath):
                continue
            base = fname[:-len(".jpg")] if fname.endswith(".jpg") else fname
            if fname.endswith("_labeled.jpg"):
                files.append((fname, abspath))
            elif base in labeled_bases:
                continue  # skip the uncaptioned original when a labeled version exists
            else:
                files.append((fname, abspath))

    return files


def resolve_photo_path(entry, filename):
    for fname, abspath in tray_files(entry):
        if fname == filename:
            return abspath
    return None


def load_arrange_letters():
    letters = picker.load_letters()
    for l in letters:
        sel_dir = selected_photos_dir(l["entry"])
        has_photos = picker.dir_has_files(sel_dir)
        data = load_layout(l["entry"])
        if layout_has_content(data):
            l["arrange_status"] = "green"
        elif has_photos:
            l["arrange_status"] = "yellow"
        else:
            l["arrange_status"] = "red"
    return letters


def cmd_menu(args):
    letters = load_arrange_letters()
    counts = {"red": 0, "yellow": 0, "green": 0}
    for l in letters:
        counts[l["arrange_status"]] += 1
        print(f"{picker.COLOR[l['arrange_status']]} #{l['entry']:>3}  {l['date']}  "
              f"({l['range_start']} → {l['range_end']})  {l['subject'][:62]}")
    print()
    print(f"{counts['red']} not ready to arrange (no photos selected yet), "
          f"{counts['yellow']} ready but not arranged, {counts['green']} arranged")


def make_preview_data_uri(abspath, max_size=1400):
    ext = os.path.splitext(abspath)[1].lower()
    src = abspath
    tmp_converted = None
    try:
        if ext in (".heic", ".heif"):
            tmp_converted = tempfile.mktemp(suffix=".jpg")
            r = subprocess.run(["heif-convert", abspath, tmp_converted], capture_output=True, timeout=30)
            if r.returncode != 0 or not os.path.exists(tmp_converted):
                return None, None
            src = tmp_converted
        im = Image.open(src)
        im = im.convert("RGB")
        natural_w, natural_h = im.size
        im.thumbnail((max_size, max_size), Image.LANCZOS)
        buf = tempfile.mktemp(suffix=".jpg")
        im.save(buf, "JPEG", quality=85)
        with open(buf, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        os.remove(buf)
        return f"data:image/jpeg;base64,{b64}", (natural_w, natural_h)
    except Exception as e:
        print(f"  (preview failed for {abspath}: {e})", file=sys.stderr)
        return None, None
    finally:
        if tmp_converted and os.path.exists(tmp_converted):
            os.remove(tmp_converted)


def build_design_html(letter, photos, layout):
    tray_items = []
    for fname, uri, (nw, nh) in photos:
        tray_items.append({"file": fname, "uri": uri, "nw": nw, "nh": nh})

    data = {
        "entry": letter["entry"],
        "subject": letter["subject"],
        "range_start": letter["range_start"],
        "range_end": letter["range_end"],
        "tray": tray_items,
        "layout": layout,
    }
    data_json = json.dumps(data)

    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Arrange #{letter['entry']}</title>
<style>
  :root {{ --bg:#1b1c1e; --surface:#242528; --border:#35363a; --text:#e8e7e3; --muted:#9a988f; --accent:#e8a33d;
    --canvas-accent:#35455C; --canvas-line:#DADAD4; }}
  * {{ box-sizing:border-box; }}
  html,body {{ margin:0; height:100%; background:var(--bg); color:var(--text); font-family:-apple-system,'Segoe UI',Roboto,sans-serif; overflow:hidden; }}
  #app {{ display:flex; flex-direction:column; height:100%; }}
  header {{ flex:none; background:var(--surface); border-bottom:1px solid var(--border);
    padding:10px 20px; display:flex; align-items:center; gap:14px; }}
  header h1 {{ font-size:15px; margin:0; font-weight:600; }}
  header .sub {{ font-size:12px; color:var(--muted); }}
  button {{ background:var(--accent); color:#1b1c1e; border:none; border-radius:6px; padding:7px 13px;
    font-size:12.5px; font-weight:600; cursor:pointer; }}
  button.secondary {{ background:var(--surface); color:var(--text); border:1px solid var(--border); }}
  button.danger {{ background:#d9534f; color:#fff; }}
  #pagesBar {{ flex:none; display:flex; align-items:center; gap:6px; padding:8px 20px; background:#1f2022;
    border-bottom:1px solid var(--border); }}
  .pagetab {{ padding:5px 12px; border-radius:5px; font-size:12px; cursor:pointer; background:var(--surface);
    border:1px solid var(--border); color:var(--muted); }}
  .pagetab.active {{ background:var(--accent); color:#1b1c1e; border-color:var(--accent); font-weight:600; }}

  #stage {{ flex:1; overflow:auto; display:flex; align-items:flex-start; justify-content:center; padding:24px; }}
  #canvas {{ position:relative; background:#fff; box-shadow:0 10px 40px rgba(0,0,0,.5); flex:none; }}

  .placed {{ position:absolute; cursor:move; outline:1px dashed transparent; }}
  .placed:hover, .placed.active {{ outline:1px dashed var(--accent); }}
  .cropwin {{ position:absolute; inset:0; overflow:hidden; }}
  .placed img {{ position:absolute; max-width:none; pointer-events:none; }}
  .handle {{ position:absolute; background:var(--accent); z-index:5; }}
  .handle.corner {{ width:11px; height:11px; border-radius:50%; border:2px solid #1b1c1e; cursor:nwse-resize; }}
  .handle.corner.tl {{ top:-5px; left:-5px; cursor:nwse-resize; }}
  .handle.corner.tr {{ top:-5px; right:-5px; cursor:nesw-resize; }}
  .handle.corner.bl {{ bottom:-5px; left:-5px; cursor:nesw-resize; }}
  .handle.corner.br {{ bottom:-5px; right:-5px; cursor:nwse-resize; }}
  .handle.edge {{ background:rgba(232,163,61,.55); }}
  .handle.edge.top {{ top:-3px; left:8px; right:8px; height:6px; cursor:ns-resize; }}
  .handle.edge.bottom {{ bottom:-3px; left:8px; right:8px; height:6px; cursor:ns-resize; }}
  .handle.edge.left {{ left:-3px; top:8px; bottom:8px; width:6px; cursor:ew-resize; }}
  .handle.edge.right {{ right:-3px; top:8px; bottom:8px; width:6px; cursor:ew-resize; }}
  .placed:not(:hover):not(.active) .handle {{ display:none; }}
  .delbtn {{ position:absolute; top:3px; right:3px; width:18px; height:18px; border-radius:50%;
    background:#d9534f; color:#fff; font-size:11px; line-height:18px; text-align:center; cursor:pointer; z-index:6; }}
  .placed:not(:hover):not(.active) .delbtn {{ display:none; }}

  .corner-label {{ position:absolute; font-family:'Courier New',monospace; font-size:9.5px; letter-spacing:.08em;
    color:var(--canvas-accent); pointer-events:none; }}
  .corner-rule {{ position:absolute; height:1px; background:var(--canvas-line); pointer-events:none; }}

  #tray {{ flex:none; height:148px; background:var(--surface); border-top:1px solid var(--border);
    display:flex; gap:8px; padding:10px 16px; overflow-x:auto; }}
  .trayitem {{ flex:none; width:110px; height:110px; border-radius:6px; overflow:hidden; cursor:grab;
    border:1px solid var(--border); position:relative; background:#111; }}
  .trayitem img {{ width:100%; height:100%; object-fit:cover; display:block; }}
  .trayitem.used {{ opacity:.35; }}
  .trayitem .fn {{ position:absolute; bottom:0; left:0; right:0; font-size:9px; padding:2px 4px;
    background:rgba(0,0,0,.6); color:#fff; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
</style></head>
<body>
<div id="app">
  <header>
    <h1>#{letter['entry']} &mdash; {letter['subject']}</h1>
    <span class="sub">{letter['range_start']} &rarr; {letter['range_end']}</span>
    <button id="saveBtn">Save layout (downloads .json)</button>
    <span class="sub" id="result"></span>
  </header>
  <div id="pagesBar"></div>
  <div id="stage"><div id="canvas"></div></div>
  <div id="tray"></div>
</div>
<script>
const DATA = {data_json};
const PAGE_PX = 700; // on-screen canvas size; stored layout is in fractions of this, resolution-independent
const MARGIN_FRAC = {MARGIN_IN} / {PAGE_IN};

let pages = (DATA.layout.pages && DATA.layout.pages.length) ? DATA.layout.pages : [{{photos: []}}];
let activePage = 0;
let zCounter = 1;

const canvas = document.getElementById('canvas');
const pagesBar = document.getElementById('pagesBar');
const tray = document.getElementById('tray');
const resultEl = document.getElementById('result');

canvas.style.width = PAGE_PX + 'px';
canvas.style.height = PAGE_PX + 'px';

function renderPagesBar() {{
  pagesBar.innerHTML = '';
  pages.forEach((p, i) => {{
    const tab = document.createElement('div');
    tab.className = 'pagetab' + (i === activePage ? ' active' : '');
    tab.textContent = 'Page ' + (i + 1);
    tab.addEventListener('click', () => {{ activePage = i; renderAll(); }});
    pagesBar.appendChild(tab);
  }});
  const add = document.createElement('div');
  add.className = 'pagetab';
  add.textContent = '+ Add page';
  add.addEventListener('click', () => {{ pages.push({{photos: []}}); activePage = pages.length - 1; renderAll(); }});
  pagesBar.appendChild(add);
  if (pages.length > 1) {{
    const del = document.createElement('div');
    del.className = 'pagetab';
    del.textContent = 'Delete this page';
    del.addEventListener('click', () => {{
      pages.splice(activePage, 1);
      activePage = Math.max(0, activePage - 1);
      renderAll();
    }});
    pagesBar.appendChild(del);
  }}
}}

function findTrayPhoto(file) {{
  return DATA.tray.find(t => t.file === file);
}}

function renderCornerLabel() {{
  const m = MARGIN_FRAC * PAGE_PX;
  const old = canvas.querySelectorAll('.corner-label, .corner-rule');
  old.forEach(e => e.remove());
  const label = document.createElement('div');
  label.className = 'corner-label';
  label.style.left = m + 'px';
  label.style.top = m + 'px';
  label.textContent = DATA.range_start + ' to ' + DATA.range_end;
  canvas.appendChild(label);
  const num = document.createElement('div');
  num.className = 'corner-label';
  num.style.left = m + 'px';
  num.style.top = (m + 14) + 'px';
  num.textContent = 'No. ' + String(DATA.entry).padStart(3, '0');
  canvas.appendChild(num);
  const rule = document.createElement('div');
  rule.className = 'corner-rule';
  rule.style.left = m + 'px';
  rule.style.top = (m + 30) + 'px';
  rule.style.width = '150px';
  canvas.appendChild(rule);
}}

function renderTray() {{
  tray.innerHTML = '';
  const usedFiles = new Set(pages[activePage].photos.map(p => p.file));
  DATA.tray.forEach(t => {{
    const el = document.createElement('div');
    el.className = 'trayitem' + (usedFiles.has(t.file) ? ' used' : '');
    el.draggable = true;
    el.innerHTML = `<img src="${{t.uri}}"><div class="fn">${{t.file}}</div>`;
    el.addEventListener('dragstart', e => {{
      e.dataTransfer.setData('text/plain', t.file);
    }});
    tray.appendChild(el);
  }});
}}

function makePlacedEl(photoState) {{
  const t = findTrayPhoto(photoState.file);
  const el = document.createElement('div');
  el.className = 'placed';
  el.dataset.file = photoState.file;
  el.style.zIndex = zCounter++;

  const cropwin = document.createElement('div');
  cropwin.className = 'cropwin';
  el.appendChild(cropwin);

  const img = document.createElement('img');
  img.src = t.uri;
  cropwin.appendChild(img);

  const del = document.createElement('div');
  del.className = 'delbtn';
  del.textContent = '\\u2715';
  del.addEventListener('mousedown', e => e.stopPropagation());
  del.addEventListener('click', () => {{
    pages[activePage].photos = pages[activePage].photos.filter(p => p !== photoState);
    renderAll();
  }});
  el.appendChild(del);

  ['tl','tr','bl','br'].forEach(pos => {{
    const h = document.createElement('div');
    h.className = 'handle corner ' + pos;
    h.addEventListener('mousedown', e => startCornerDrag(e, photoState, el, img, pos));
    el.appendChild(h);
  }});
  ['top','bottom','left','right'].forEach(pos => {{
    const h = document.createElement('div');
    h.className = 'handle edge ' + pos;
    h.addEventListener('mousedown', e => startEdgeDrag(e, photoState, el, img, pos));
    el.appendChild(h);
  }});

  el.addEventListener('mousedown', e => {{
    if (e.target !== el && e.target !== img && e.target !== cropwin) return;
    startMove(e, photoState, el, img);
  }});

  layoutPlacedEl(photoState, el, img);
  return el;
}}

function px(fraction) {{ return fraction * PAGE_PX; }}

function layoutPlacedEl(s, el, img) {{
  el.style.left = px(s.frame.x) + 'px';
  el.style.top = px(s.frame.y) + 'px';
  el.style.width = px(s.frame.w) + 'px';
  el.style.height = px(s.frame.h) + 'px';
  img.style.left = (px(s.image.x) - px(s.frame.x)) + 'px';
  img.style.top = (px(s.image.y) - px(s.frame.y)) + 'px';
  img.style.width = px(s.image.w) + 'px';
  img.style.height = px(s.image.h) + 'px';
}}

function setActive(el) {{
  canvas.querySelectorAll('.placed').forEach(p => p.classList.remove('active'));
  el.classList.add('active');
  el.style.zIndex = zCounter++;
}}

function startMove(e, s, el, img) {{
  e.preventDefault();
  setActive(el);
  const startX = e.clientX, startY = e.clientY;
  const orig = JSON.parse(JSON.stringify(s));
  function onMove(ev) {{
    const dx = (ev.clientX - startX) / PAGE_PX, dy = (ev.clientY - startY) / PAGE_PX;
    s.frame.x = orig.frame.x + dx; s.frame.y = orig.frame.y + dy;
    s.image.x = orig.image.x + dx; s.image.y = orig.image.y + dy;
    layoutPlacedEl(s, el, img);
  }}
  function onUp() {{ document.removeEventListener('mousemove', onMove); document.removeEventListener('mouseup', onUp); }}
  document.addEventListener('mousemove', onMove);
  document.addEventListener('mouseup', onUp);
}}

function startCornerDrag(e, s, el, img, pos) {{
  e.preventDefault(); e.stopPropagation();
  setActive(el);
  const startX = e.clientX, startY = e.clientY;
  const orig = JSON.parse(JSON.stringify(s));
  const MIN = 0.03;
  function onMove(ev) {{
    const dx = (ev.clientX - startX) / PAGE_PX;
    let factor;
    if (pos === 'br') factor = (orig.frame.w + dx) / orig.frame.w;
    else if (pos === 'tl') factor = (orig.frame.w - dx) / orig.frame.w;
    else if (pos === 'tr') factor = (orig.frame.w + dx) / orig.frame.w;
    else factor = (orig.frame.w - dx) / orig.frame.w;
    factor = Math.max(MIN / orig.frame.w, factor);

    const newW = orig.frame.w * factor, newH = orig.frame.h * factor;
    let anchorX, anchorY;
    if (pos === 'br') {{ anchorX = orig.frame.x; anchorY = orig.frame.y; }}
    else if (pos === 'tl') {{ anchorX = orig.frame.x + orig.frame.w; anchorY = orig.frame.y + orig.frame.h; }}
    else if (pos === 'tr') {{ anchorX = orig.frame.x; anchorY = orig.frame.y + orig.frame.h; }}
    else {{ anchorX = orig.frame.x + orig.frame.w; anchorY = orig.frame.y; }}

    const newFrameX = (pos === 'br' || pos === 'tr') ? anchorX : anchorX - newW;
    const newFrameY = (pos === 'br' || pos === 'bl') ? anchorY : anchorY - newH;

    // Scale the image around the fixed anchor corner (opposite the handle being dragged).
    const ax = (pos === 'br' || pos === 'tr') ? orig.frame.x : orig.frame.x + orig.frame.w;
    const ay = (pos === 'br' || pos === 'bl') ? orig.frame.y : orig.frame.y + orig.frame.h;
    s.image.x = ax + (orig.image.x - ax) * factor;
    s.image.y = ay + (orig.image.y - ay) * factor;
    s.image.w = orig.image.w * factor;
    s.image.h = orig.image.h * factor;
    s.frame.x = newFrameX; s.frame.y = newFrameY; s.frame.w = newW; s.frame.h = newH;
    layoutPlacedEl(s, el, img);
  }}
  function onUp() {{ document.removeEventListener('mousemove', onMove); document.removeEventListener('mouseup', onUp); }}
  document.addEventListener('mousemove', onMove);
  document.addEventListener('mouseup', onUp);
}}

function startEdgeDrag(e, s, el, img, pos) {{
  e.preventDefault(); e.stopPropagation();
  setActive(el);
  const startX = e.clientX, startY = e.clientY;
  const orig = JSON.parse(JSON.stringify(s));
  const MIN = 0.03;
  function onMove(ev) {{
    const dx = (ev.clientX - startX) / PAGE_PX, dy = (ev.clientY - startY) / PAGE_PX;
    if (pos === 'right') {{
      s.frame.w = Math.max(MIN, orig.frame.w + dx);
    }} else if (pos === 'left') {{
      const newW = Math.max(MIN, orig.frame.w - dx);
      s.frame.x = orig.frame.x + (orig.frame.w - newW);
      s.frame.w = newW;
    }} else if (pos === 'bottom') {{
      s.frame.h = Math.max(MIN, orig.frame.h + dy);
    }} else if (pos === 'top') {{
      const newH = Math.max(MIN, orig.frame.h - dy);
      s.frame.y = orig.frame.y + (orig.frame.h - newH);
      s.frame.h = newH;
    }}
    layoutPlacedEl(s, el, img);
  }}
  function onUp() {{ document.removeEventListener('mousemove', onMove); document.removeEventListener('mouseup', onUp); }}
  document.addEventListener('mousemove', onMove);
  document.addEventListener('mouseup', onUp);
}}

function renderCanvas() {{
  canvas.innerHTML = '';
  pages[activePage].photos.forEach(s => canvas.appendChild(makePlacedEl(s)));
  renderCornerLabel();
}}

function renderAll() {{
  renderPagesBar();
  renderCanvas();
  renderTray();
}}

canvas.addEventListener('dragover', e => e.preventDefault());
canvas.addEventListener('drop', e => {{
  e.preventDefault();
  const file = e.dataTransfer.getData('text/plain');
  const t = findTrayPhoto(file);
  if (!t) return;
  const rect = canvas.getBoundingClientRect();
  const dropX = (e.clientX - rect.left) / PAGE_PX, dropY = (e.clientY - rect.top) / PAGE_PX;
  const aspect = t.nw / t.nh;
  let w = 0.32, h = w / aspect;
  if (h > 0.32) {{ h = 0.32; w = h * aspect; }}
  const s = {{
    file: file,
    frame: {{ x: dropX - w/2, y: dropY - h/2, w: w, h: h }},
    image: {{ x: dropX - w/2, y: dropY - h/2, w: w, h: h }},
  }};
  pages[activePage].photos.push(s);
  renderAll();
}});

document.getElementById('saveBtn').addEventListener('click', () => {{
  const payload = {{ entry: DATA.entry, pages: pages }};
  const blob = new Blob([JSON.stringify(payload)], {{type: 'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'layout-entry-' + String(DATA.entry).padStart(3,'0') + '.json';
  document.body.appendChild(a); a.click(); a.remove();
  resultEl.textContent = 'Downloaded. Now run: python3 arrange.py apply';
}});

renderAll();
</script>
</body></html>"""


def cmd_design(args):
    letters = {l["entry"]: l for l in picker.load_letters()}
    letter = letters.get(args.entry)
    if not letter:
        print(f"No letter #{args.entry}")
        return
    sel_dir = selected_photos_dir(args.entry)
    if not picker.dir_has_files(sel_dir):
        print(f"No selected photos yet for #{args.entry} — run picker.py first "
              f"(photos/selected/{picker.entry_dir_name(args.entry)}/ is empty or missing).")
        return

    print("Building previews...")
    photos = []
    for fname in sorted(os.listdir(sel_dir)):
        abspath = os.path.join(sel_dir, fname)
        if not os.path.isfile(abspath):
            continue
        uri, natural = make_preview_data_uri(abspath)
        if uri:
            photos.append((fname, uri, natural))

    layout = load_layout(args.entry)
    html = build_design_html(letter, photos, layout)
    with open(DESIGN_PATH, "w") as f:
        f.write(html)
    print(f"{len(photos)} photo(s) in tray -> {DESIGN_PATH}")
    subprocess.run(["xdg-open", DESIGN_PATH], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def build_render_html(letter, pages):
    page_divs = []
    for page in pages:
        photo_divs = []
        for s in page.get("photos", []):
            src = resolve_photo_path(letter["entry"], s["file"])
            fr, im = s["frame"], s["image"]
            rotation = s.get("rotation", 0) or 0
            swapped = rotation in (90, 270)
            iw_in = (im['h'] if swapped else im['w']) * PAGE_IN
            ih_in = (im['w'] if swapped else im['h']) * PAGE_IN
            cx_in = ((im['x'] - fr['x']) + im['w'] / 2) * PAGE_IN
            cy_in = ((im['y'] - fr['y']) + im['h'] / 2) * PAGE_IN
            transform = f"transform:rotate({rotation}deg);" if rotation else ""
            photo_divs.append(f"""
      <div style="position:absolute; left:{fr['x']*PAGE_IN}in; top:{fr['y']*PAGE_IN}in;
                  width:{fr['w']*PAGE_IN}in; height:{fr['h']*PAGE_IN}in; overflow:hidden;">
        <img src="file://{src}" style="position:absolute;
             left:{cx_in - iw_in/2}in; top:{cy_in - ih_in/2}in;
             width:{iw_in}in; height:{ih_in}in; max-width:none; {transform}">
      </div>""")
        page_divs.append(f"""
  <div class="page">
    <div class="corner-label" style="left:{MARGIN_IN}in; top:{MARGIN_IN}in;">{letter['range_start']} to {letter['range_end']}</div>
    <div class="corner-label" style="left:{MARGIN_IN}in; top:{MARGIN_IN + 0.14}in;">No. {letter['entry']:03d}</div>
    <div class="corner-rule" style="left:{MARGIN_IN}in; top:{MARGIN_IN + 0.3}in; width:1.5in;"></div>
    {''.join(photo_divs)}
  </div>""")

    return f"""<!doctype html><html><head><meta charset="utf-8">
<style>
  @page {{ size: {PAGE_IN}in {PAGE_IN}in; margin: 0; }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin:0; padding:0; }}
  .page {{ position:relative; width:{PAGE_IN}in; height:{PAGE_IN}in; background:#fff; break-after:page; overflow:hidden; }}
  .page:last-child {{ break-after:auto; }}
  .corner-label {{ position:absolute; font-family:'Courier New',monospace; font-size:8.5pt; letter-spacing:.08em;
    color:#35455C; }}
  .corner-rule {{ position:absolute; height:1px; background:#DADAD4; }}
</style></head>
<body>{''.join(page_divs)}</body></html>"""


def is_stale(entry):
    """True if the layout has changed (or never rendered) since the last PDF output."""
    layout_mtime = os.path.getmtime(layout_path_for(entry))
    out_pdf = os.path.join(PICTURE_PAGES_ROOT, f"entry-{entry:03d}.pdf")
    if not os.path.exists(out_pdf):
        return True
    return layout_mtime > os.path.getmtime(out_pdf)


def cmd_render(args):
    letters = {l["entry"]: l for l in picker.load_letters()}
    if args.all:
        candidates = sorted(e for e in letters if layout_has_content(load_layout(e)))
        if not candidates:
            print("No entries have a saved layout yet.")
            return
        entries = candidates if args.force else [e for e in candidates if is_stale(e)]
        skipped = len(candidates) - len(entries)
        if skipped:
            print(f"{skipped} entry(ies) already up to date, skipping (use --force to redo them)")
        if not entries:
            print("Nothing to render.")
            return
    else:
        entry = args.entry
        if not layout_has_content(load_layout(entry)):
            print(f"#{entry}: no saved layout (run design + apply first)")
            return
        if not args.force and not is_stale(entry):
            print(f"#{entry}: already up to date (use --force to re-render anyway)")
            return
        entries = [entry]

    for entry in entries:
        letter = letters.get(entry)
        data = load_layout(entry)
        html = build_render_html(letter, data["pages"])
        html_path = os.path.join(HERE, f".render-entry-{entry:03d}.html")
        with open(html_path, "w") as f:
            f.write(html)
        out_pdf = os.path.join(PICTURE_PAGES_ROOT, f"entry-{entry:03d}.pdf")
        r = subprocess.run(["node", os.path.join(HERE, "render_pdf.js"), html_path, out_pdf],
                            capture_output=True, text=True)
        if r.returncode != 0:
            print(f"#{entry}: FAILED\n{r.stderr}")
        else:
            n_photos = sum(len(p.get("photos", [])) for p in data["pages"])
            print(f"#{entry}: {len(data['pages'])} page(s), {n_photos} photo(s) -> {out_pdf}")
        os.remove(html_path)


def cmd_apply(args):
    path = args.layout_file
    if not path:
        candidates = sorted(glob.glob(os.path.join(DOWNLOADS, "layout-entry-*.json")), key=os.path.getmtime)
        if not candidates:
            print(f"No layout-entry-*.json found in {DOWNLOADS}")
            return
        path = candidates[-1]
        print(f"Using most recent: {path}")

    with open(path) as f:
        data = json.load(f)
    entry = data["entry"]
    out_path = layout_path_for(entry)
    with open(out_path, "w") as f:
        json.dump(data, f, indent=1)
    n_photos = sum(len(p.get("photos", [])) for p in data.get("pages", []))
    print(f"Saved layout for #{entry}: {len(data.get('pages', []))} page(s), {n_photos} placed photo(s) -> {out_path}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("menu", help="which letters are ready / arranged")
    d = sub.add_parser("design", help="open the canvas editor for one letter")
    d.add_argument("--entry", type=int, required=True)
    a = sub.add_parser("apply", help="save a downloaded layout file")
    a.add_argument("layout_file", nargs="?", help="defaults to newest ~/Downloads/layout-entry-*.json")
    r = sub.add_parser("render", help="render the final print PDF from a saved layout")
    r.add_argument("--entry", type=int)
    r.add_argument("--all", action="store_true", help="re-render every entry with a saved layout")
    r.add_argument("--force", action="store_true", help="re-render even if already up to date")
    args = ap.parse_args()
    if args.cmd == "render" and not args.all and not args.entry:
        r.error("need --entry N or --all")
    {"menu": cmd_menu, "design": cmd_design, "apply": cmd_apply, "render": cmd_render}[args.cmd](args)


if __name__ == "__main__":
    main()
