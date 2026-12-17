#!/usr/bin/env python3
"""
Mission photo picker — no server, just a script.

  python3 picker.py scan                 # rebuild photo index (run after adding photos)
  python3 picker.py menu                 # colored list of all 75 letters + status
  python3 picker.py gallery --entry 7    # build a static, self-contained gallery page for letter #7
  python3 picker.py gallery --start 2025-03-29 --end 2025-09-11   # ad-hoc range instead of a letter
  python3 picker.py apply                # apply the most recent ~/Downloads/selection-*.json
  python3 picker.py apply <file.json>    # apply a specific selection file
"""
import argparse, base64, glob, json, os, shutil, subprocess, sys, tempfile
from datetime import datetime, timedelta
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PHOTOS_ROOT = "/home/zach/lukes-mission-book/photos/unzipped"
SELECTED_ROOT = "/home/zach/lukes-mission-book/photos/selected"
EXTRACTED_ROOT = "/home/zach/lukes-mission-book/drafts/extracted-photos"
LETTERS_MANIFEST = "/home/zach/lukes-mission-book/drafts/text-pages/manifest.json"
INDEX_PATH = os.path.join(HERE, "index.json")
GALLERY_PATH = os.path.join(HERE, "gallery.html")
DOWNLOADS = os.path.expanduser("~/Downloads")

COLOR = {"red": "\033[31m●\033[0m", "yellow": "\033[33m●\033[0m", "green": "\033[32m●\033[0m"}


def load_index():
    with open(INDEX_PATH) as f:
        return json.load(f)


def entry_dir_name(entry):
    return f"entry-{int(entry):03d}"


def dir_has_files(path):
    return os.path.isdir(path) and any(os.path.isfile(os.path.join(path, n)) for n in os.listdir(path))


def load_letters():
    with open(LETTERS_MANIFEST) as f:
        raw = json.load(f)
    raw.sort(key=lambda m: m["entry"])
    letters = []
    prev_date = None
    for m in raw:
        date = m["date_iso"][:10]
        # Each day belongs to exactly one letter: start the day after the previous
        # letter was written, so adjacent ranges never overlap (and never share a photo).
        # If two letters were written on the same day, fall back to just that one day
        # rather than an inverted (start > end) range.
        start = date
        if prev_date:
            candidate = (datetime.fromisoformat(prev_date) + timedelta(days=1)).date().isoformat()
            start = candidate if candidate <= date else date
        letters.append({
            "entry": m["entry"], "subject": m["subject"], "date": date,
            "range_start": start, "range_end": date,
        })
        prev_date = date
    for l in letters:
        if dir_has_files(os.path.join(SELECTED_ROOT, entry_dir_name(l["entry"]))):
            l["status"] = "green"
        elif dir_has_files(os.path.join(EXTRACTED_ROOT, entry_dir_name(l["entry"]))):
            l["status"] = "yellow"
        else:
            l["status"] = "red"
    return letters


def make_thumb_data_uri(abspath, max_size=320):
    ext = os.path.splitext(abspath)[1].lower()
    src = abspath
    tmp_converted = None
    try:
        if ext in (".heic", ".heif"):
            tmp_converted = tempfile.mktemp(suffix=".jpg")
            r = subprocess.run(["heif-convert", abspath, tmp_converted], capture_output=True, timeout=30)
            if r.returncode != 0 or not os.path.exists(tmp_converted):
                return None
            src = tmp_converted
        im = Image.open(src).convert("RGB")
        im.thumbnail((max_size, max_size), Image.LANCZOS)
        buf = tempfile.mktemp(suffix=".jpg")
        im.save(buf, "JPEG", quality=78)
        with open(buf, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        os.remove(buf)
        return f"data:image/jpeg;base64,{b64}"
    except Exception as e:
        print(f"  (thumbnail failed for {abspath}: {e})", file=sys.stderr)
        return None
    finally:
        if tmp_converted and os.path.exists(tmp_converted):
            os.remove(tmp_converted)


def cmd_scan(args):
    import index_photos
    subprocess.run(
        ["exiftool", "-r", "-d", "%Y-%m-%dT%H:%M:%S", "-DateTimeOriginal", "-CreateDate",
         "-FileModifyDate", "-T", "-Directory", "-FileName",
         "-ext", "jpg", "-ext", "jpeg", "-ext", "heic", "-ext", "heif", "-ext", "png", "-ext", "webp", "-ext", "gif",
         "."],
        cwd=PHOTOS_ROOT,
        stdout=open(index_photos.DUMP_PATH, "w"),
        stderr=subprocess.DEVNULL,
    )
    index_photos.main()


def cmd_menu(args):
    letters = load_letters()
    counts = {"red": 0, "yellow": 0, "green": 0}
    for l in letters:
        counts[l["status"]] += 1
        print(f"{COLOR[l['status']]} #{l['entry']:>3}  {l['date']}  "
              f"({l['range_start']} → {l['range_end']})  {l['subject'][:62]}")
    print()
    print(f"{counts['red']} not started, {counts['yellow']} have inline-only photos, {counts['green']} submitted")


def build_gallery_html(title, entry, start, end, tiles):
    tile_html = []
    for p, data_uri in tiles:
        tile_html.append(f"""
        <div class="tile" data-id="{p['id']}">
          <div class="check"></div>
          <img src="{data_uri}">
          <div class="meta"><div class="fn">{p['filename']}</div><div>{p['date'][:16].replace('T',' ')} &middot; {p['area']}</div></div>
        </div>""")
    entry_json = json.dumps(entry)
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{title}</title>
<style>
  :root {{ --bg:#1b1c1e; --surface:#242528; --border:#35363a; --text:#e8e7e3; --muted:#9a988f; --accent:#e8a33d; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--text); font-family:-apple-system,'Segoe UI',Roboto,sans-serif; }}
  header {{ position:sticky; top:0; z-index:10; background:var(--surface); border-bottom:1px solid var(--border);
    padding:14px 20px; display:flex; align-items:center; gap:14px; flex-wrap:wrap; }}
  header h1 {{ font-size:16px; margin:0; font-weight:600; }}
  header .range {{ font-size:13px; color:var(--muted); }}
  button {{ background:var(--accent); color:#1b1c1e; border:none; border-radius:6px; padding:7px 14px;
    font-size:13px; font-weight:600; cursor:pointer; }}
  button.secondary {{ background:var(--surface); color:var(--text); border:1px solid var(--border); }}
  button:disabled {{ opacity:.4; cursor:default; }}
  #grid {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(160px,1fr)); gap:10px; padding:16px 20px 100px; }}
  .tile {{ position:relative; background:var(--surface); border:1px solid var(--border); border-radius:8px;
    overflow:hidden; cursor:pointer; user-select:none; }}
  .tile.selected {{ outline:3px solid var(--accent); outline-offset:-3px; }}
  .tile img {{ width:100%; height:140px; object-fit:cover; display:block; background:#111; }}
  .tile .meta {{ padding:6px 8px; font-size:11px; color:var(--muted); line-height:1.4; }}
  .tile .meta .fn {{ color:var(--text); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
  .tile .check {{ position:absolute; top:6px; left:6px; width:22px; height:22px; border-radius:5px;
    background:rgba(0,0,0,.55); border:1.5px solid #fff; display:flex; align-items:center; justify-content:center;
    font-size:14px; color:#fff; }}
  .tile.selected .check {{ background:var(--accent); border-color:var(--accent); color:#1b1c1e; }}
  #bar {{ position:sticky; bottom:0; z-index:10; background:var(--surface); border-top:1px solid var(--border);
    padding:12px 20px; display:flex; align-items:center; gap:12px; }}
  #result {{ font-size:13px; color:var(--accent); }}
</style></head>
<body>
<header>
  <h1>{title}</h1>
  <span class="range">{len(tiles)} photo(s) &middot; {start} &rarr; {end}</span>
  <button class="secondary" id="selectAllBtn">Select all</button>
  <button class="secondary" id="clearBtn">Clear</button>
</header>
<div id="grid">{''.join(tile_html)}</div>
<div id="bar">
  <span id="count"><strong id="n">0</strong> selected</span>
  <button id="submitBtn" disabled>Submit selected (downloads a .json — then run: python3 picker.py apply)</button>
  <span id="result"></span>
</div>
<script>
const ENTRY = {entry_json};
const START = "{start}", END = "{end}";
let selected = new Set();
const tiles = document.querySelectorAll('.tile');
const nEl = document.getElementById('n');
const submitBtn = document.getElementById('submitBtn');
function update() {{
  nEl.textContent = selected.size;
  submitBtn.disabled = selected.size === 0;
}}
tiles.forEach(t => {{
  t.addEventListener('click', () => {{
    const id = parseInt(t.dataset.id, 10);
    if (selected.has(id)) {{ selected.delete(id); t.classList.remove('selected'); }}
    else {{ selected.add(id); t.classList.add('selected'); }}
    update();
  }});
}});
document.getElementById('selectAllBtn').addEventListener('click', () => {{
  tiles.forEach(t => {{ selected.add(parseInt(t.dataset.id,10)); t.classList.add('selected'); }});
  update();
}});
document.getElementById('clearBtn').addEventListener('click', () => {{
  tiles.forEach(t => t.classList.remove('selected'));
  selected.clear(); update();
}});
submitBtn.addEventListener('click', () => {{
  const payload = {{ entry: ENTRY, start: START, end: END, ids: [...selected] }};
  const blob = new Blob([JSON.stringify(payload)], {{type: 'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  const label = ENTRY ? ('entry-' + String(ENTRY).padStart(3,'0')) : (START + '_to_' + END);
  a.download = 'selection-' + label + '.json';
  document.body.appendChild(a);
  a.click();
  a.remove();
  document.getElementById('result').textContent = 'Downloaded. Now run: python3 picker.py apply';
}});
</script>
</body></html>"""


def cmd_gallery(args):
    index = load_index()
    if args.entry:
        letters = load_letters()
        letter = next((l for l in letters if l["entry"] == args.entry), None)
        if not letter:
            print(f"No letter #{args.entry}"); return
        start, end, entry = letter["range_start"], letter["range_end"], letter["entry"]
        title = f"#{entry} — {letter['subject']}"
    elif args.start and args.end:
        start, end, entry = args.start, args.end, None
        title = f"{start} to {end}"
    else:
        print("Need --entry N, or --start/--end"); return

    start_dt = datetime.fromisoformat(start)
    end_dt = datetime.fromisoformat(end + "T23:59:59")
    matches = [p for p in index if start_dt <= datetime.fromisoformat(p["date"]) <= end_dt]
    print(f"{len(matches)} photo(s) in range, generating thumbnails...")

    tiles = []
    for p in matches:
        abspath = os.path.join(PHOTOS_ROOT, p["relpath"])
        uri = make_thumb_data_uri(abspath)
        if uri:
            tiles.append((p, uri))

    html = build_gallery_html(title, entry, start, end, tiles)
    with open(GALLERY_PATH, "w") as f:
        f.write(html)
    print(f"{len(tiles)} photo(s) -> {GALLERY_PATH}")
    subprocess.run(["xdg-open", GALLERY_PATH], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def cmd_apply(args):
    path = args.selection_file
    if not path:
        candidates = sorted(glob.glob(os.path.join(DOWNLOADS, "selection-*.json")), key=os.path.getmtime)
        if not candidates:
            print(f"No selection-*.json found in {DOWNLOADS}")
            return
        path = candidates[-1]
        print(f"Using most recent: {path}")

    with open(path) as f:
        data = json.load(f)
    ids = data.get("ids", [])
    entry = data.get("entry")
    index = load_index()
    by_id = {p["id"]: p for p in index}

    if entry:
        dest_dir = os.path.join(SELECTED_ROOT, entry_dir_name(entry))
    else:
        dest_dir = os.path.join(SELECTED_ROOT, f"{data.get('start')}_to_{data.get('end')}")
    os.makedirs(dest_dir, exist_ok=True)

    copied, errors = [], []
    for pid in ids:
        p = by_id.get(pid)
        if not p:
            errors.append(f"unknown id {pid}")
            continue
        src = os.path.join(PHOTOS_ROOT, p["relpath"])
        base = f"{p['area']}__{p['filename']}".replace("/", "_")
        dst = os.path.join(dest_dir, base)
        try:
            shutil.copy2(src, dst)
            copied.append(base)
        except OSError as e:
            errors.append(f"{base}: {e}")

    print(f"Copied {len(copied)} photo(s) -> {dest_dir}")
    for e in errors:
        print("  ERROR:", e)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("scan", help="rebuild the photo index from photos/unzipped")
    sub.add_parser("menu", help="list all letters with red/yellow/green status")

    g = sub.add_parser("gallery", help="build a static checkbox gallery page")
    g.add_argument("--entry", type=int, help="letter number (uses its computed date range)")
    g.add_argument("--start", help="YYYY-MM-DD (ad-hoc range instead of --entry)")
    g.add_argument("--end", help="YYYY-MM-DD")

    a = sub.add_parser("apply", help="copy the selected photos from a downloaded selection file")
    a.add_argument("selection_file", nargs="?", help="defaults to newest ~/Downloads/selection-*.json")

    args = ap.parse_args()
    {"scan": cmd_scan, "menu": cmd_menu, "gallery": cmd_gallery, "apply": cmd_apply}[args.cmd](args)


if __name__ == "__main__":
    main()
