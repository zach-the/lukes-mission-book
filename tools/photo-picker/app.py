#!/usr/bin/env python3
"""
Mission book photo app — one command, one unified UI, pure mouse navigation.

  python3 app.py

Opens in your browser automatically. Leave this running in a terminal while
you work; Ctrl+C to stop it whenever you're done. (It's a normal local dev
server, same idea as `npm start` — nothing to manage, just leave the terminal
open.)
"""
import json, os, shutil, subprocess, sys, tempfile, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote
from datetime import datetime
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import picker
import arrange
import text_render

PORT = 8833
TEXT_PAGES_ROOT = "/home/zach/lukes-mission-book/drafts/text-pages"
THUMB_CACHE = os.path.join(HERE, ".thumbcache")
PREVIEW_CACHE = os.path.join(HERE, ".previewcache")
os.makedirs(THUMB_CACHE, exist_ok=True)
os.makedirs(PREVIEW_CACHE, exist_ok=True)

INDEX = picker.load_index()
BY_ID = {p["id"]: p for p in INDEX}


# ---------- shared status / data helpers ----------

def unified_letters():
    letters = picker.load_letters()  # entry, subject, date, range_start, range_end, status(unused here)
    for l in letters:
        sel_dir = arrange.selected_photos_dir(l["entry"])
        picked = [f for f in os.listdir(sel_dir)] if os.path.isdir(sel_dir) else []
        layout = arrange.load_layout(l["entry"])
        arranged_count = sum(len(p.get("photos", [])) for p in layout.get("pages", []))
        extracted_dir = os.path.join(picker.EXTRACTED_ROOT, picker.entry_dir_name(l["entry"]))
        l["extracted_count"] = len(os.listdir(extracted_dir)) if os.path.isdir(extracted_dir) else 0
        l["picked_count"] = len(picked)
        l["arranged_count"] = arranged_count
        l["rendered"] = os.path.exists(os.path.join(arrange.PICTURE_PAGES_ROOT, f"entry-{l['entry']:03d}.pdf"))
    return letters


def make_image_bytes(abspath, max_size):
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
        im.save(buf, "JPEG", quality=84)
        with open(buf, "rb") as f:
            data = f.read()
        os.remove(buf)
        return data
    except Exception as e:
        print(f"  (image failed for {abspath}: {e})", file=sys.stderr)
        return None
    finally:
        if tmp_converted and os.path.exists(tmp_converted):
            os.remove(tmp_converted)


def natural_size(abspath):
    try:
        with Image.open(abspath) as im:
            return im.size
    except Exception:
        return (1, 1)


APP_HTML = open(os.path.join(HERE, "app.html")).read()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, data, content_type, cache=False):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if cache:
            self.send_header("Cache-Control", "public, max-age=31536000")
        self.end_headers()
        self.wfile.write(data)

    def _body_json(self):
        length = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(length) or b"{}")

    # ---------------- GET ----------------
    def do_GET(self):
        parsed = urlparse(self.path)
        path, qs = parsed.path, parse_qs(parsed.query)

        if path == "/":
            body = APP_HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/letters":
            self._json({"letters": unified_letters()})
            return

        if path == "/api/photos":
            entry = int(qs["entry"][0])
            letters = {l["entry"]: l for l in picker.load_letters()}
            l = letters.get(entry)
            if not l:
                self._json({"error": "no such entry"}, 404)
                return
            start_dt = datetime.fromisoformat(l["range_start"])
            end_dt = datetime.fromisoformat(l["range_end"] + "T23:59:59")
            results = [p for p in INDEX if start_dt <= datetime.fromisoformat(p["date"]) <= end_dt]
            self._json({"letter": l, "photos": results})
            return

        if path == "/api/selected":
            entry = int(qs["entry"][0])
            out = []
            for fname, abspath in arrange.tray_files(entry):
                nw, nh = natural_size(abspath)
                out.append({"file": fname, "nw": nw, "nh": nh})
            self._json({"photos": out})
            return

        if path == "/api/layout":
            entry = int(qs["entry"][0])
            self._json(arrange.load_layout(entry))
            return

        if path.startswith("/thumb/"):
            pid = int(path.rsplit("/", 1)[-1])
            p = BY_ID.get(pid)
            if not p:
                self.send_response(404); self.end_headers(); return
            cache_path = os.path.join(THUMB_CACHE, f"{pid}.jpg")
            if not os.path.exists(cache_path):
                data = make_image_bytes(os.path.join(picker.PHOTOS_ROOT, p["relpath"]), 320)
                if not data:
                    self.send_response(404); self.end_headers(); return
                with open(cache_path, "wb") as f:
                    f.write(data)
            with open(cache_path, "rb") as f:
                self._file(f.read(), "image/jpeg", cache=True)
            return

        if path == "/api/text-exists":
            entry = int(qs["entry"][0])
            pdf_path = os.path.join(TEXT_PAGES_ROOT, f"email-{entry:03d}.pdf")
            self._json({"exists": os.path.exists(pdf_path)})
            return

        if path == "/api/text-content":
            entry = int(qs["entry"][0])
            self._json({"html": text_render.get_body_html(entry)})
            return

        if path.startswith("/textpdf/"):
            entry = int(path.rsplit("/", 1)[-1])
            pdf_path = os.path.join(TEXT_PAGES_ROOT, f"email-{entry:03d}.pdf")
            if not os.path.exists(pdf_path):
                self.send_response(404); self.end_headers(); return
            with open(pdf_path, "rb") as f:
                self._file(f.read(), "application/pdf")
            return

        if path.startswith("/selected-preview/"):
            # /selected-preview/<entry>/<filename>
            _, _, entry_str, fname = path.split("/", 3)
            fname = unquote(fname)
            abspath = arrange.resolve_photo_path(int(entry_str), fname)
            cache_key = f"{entry_str}_{fname}".replace("/", "_")
            cache_path = os.path.join(PREVIEW_CACHE, cache_key + ".jpg")
            if not os.path.exists(cache_path):
                data = make_image_bytes(abspath, 1400) if abspath else None
                if not data:
                    self.send_response(404); self.end_headers(); return
                with open(cache_path, "wb") as f:
                    f.write(data)
            with open(cache_path, "rb") as f:
                self._file(f.read(), "image/jpeg", cache=True)
            return

        self.send_response(404)
        self.end_headers()

    # ---------------- POST ----------------
    def do_POST(self):
        path = urlparse(self.path).path
        data = self._body_json()

        if path == "/api/pick":
            entry = data["entry"]
            ids = data.get("ids", [])
            dest_dir = arrange.selected_photos_dir(entry)
            os.makedirs(dest_dir, exist_ok=True)
            copied, errors = [], []
            for pid in ids:
                p = BY_ID.get(pid)
                if not p:
                    errors.append(f"unknown id {pid}"); continue
                src = os.path.join(picker.PHOTOS_ROOT, p["relpath"])
                base = f"{p['area']}__{p['filename']}".replace("/", "_")
                dst = os.path.join(dest_dir, base)
                try:
                    shutil.copy2(src, dst)
                    copied.append(base)
                except OSError as e:
                    errors.append(f"{base}: {e}")
            self._json({"copied": len(copied), "errors": errors})
            return

        if path == "/api/layout":
            entry = data["entry"]
            out_path = arrange.layout_path_for(entry)
            with open(out_path, "w") as f:
                json.dump(data, f, indent=1)
            n_photos = sum(len(p.get("photos", [])) for p in data.get("pages", []))
            self._json({"saved": True, "pages": len(data.get("pages", [])), "photos": n_photos})
            return

        if path == "/api/text-content":
            entry = data["entry"]
            text_render.save_body_html(entry, data["html"])
            manifest = picker.load_letters()
            # load_letters() returns range/status info, not the raw manifest entries
            # text_render.render_entry needs; read the manifest file directly.
            with open(picker.LETTERS_MANIFEST) as f:
                raw_manifest = json.load(f)
            result = text_render.render_entry(entry, raw_manifest)
            self._json(result if "error" not in result else result, 500 if "error" in result else 200)
            return

        if path == "/api/render":
            entry = data["entry"]
            letters = {l["entry"]: l for l in picker.load_letters()}
            letter = letters.get(entry)
            layout = arrange.load_layout(entry)
            if not arrange.layout_has_content(layout):
                self._json({"error": "no saved layout for this letter"}, 400)
                return
            html = arrange.build_render_html(letter, layout["pages"])
            html_path = os.path.join(HERE, f".render-entry-{entry:03d}.html")
            with open(html_path, "w") as f:
                f.write(html)
            out_pdf = os.path.join(arrange.PICTURE_PAGES_ROOT, f"entry-{entry:03d}.pdf")
            r = subprocess.run(["node", os.path.join(HERE, "render_pdf.js"), html_path, out_pdf],
                                capture_output=True, text=True)
            os.remove(html_path)
            if r.returncode != 0:
                self._json({"error": r.stderr}, 500)
                return
            self._json({"dest": out_pdf})
            return

        self.send_response(404)
        self.end_headers()


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"Mission book app running at {url}  ({len(INDEX)} photos indexed)")
    print("Leave this terminal open while you work. Ctrl+C to stop.")

    def open_browser():
        time.sleep(0.4)
        try:
            subprocess.run(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    threading.Thread(target=open_browser, daemon=True).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
