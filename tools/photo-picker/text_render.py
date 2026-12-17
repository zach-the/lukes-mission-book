"""
Durable text-page pipeline — lives in the real project (not a temp scratchpad),
and is fully self-contained (all CSS inlined, no external stylesheet link) so
Paged.js never needs to XHR-fetch anything and there's no local-server dependency.
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEXT_PAGES_ROOT = "/home/zach/lukes-mission-book/drafts/text-pages"
SEED_PATH = os.path.join(HERE, "text_content_seed.json")
OVERRIDES_DIR = os.path.join(HERE, "text_overrides")
os.makedirs(OVERRIDES_DIR, exist_ok=True)

PAGE_IN = 8.75
MARGIN_IN = 0.625

PAGE_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Newsreader:ital,wght@0,400;0,500;0,600;1,400&family=IBM+Plex+Mono:wght@400;500&display=swap');
:root{ --paper:#FAFAF8; --ink:#1A1A1A; --soft:#3A3A38; --muted:#8D8B84; --accent:#35455C; --line:#DADAD4; --tint:#F2F4F2; }
*{ box-sizing:border-box; }
html, body{ margin:0; padding:0; background:var(--paper); }
body{ color:var(--ink); font-family:'Newsreader', Georgia, 'Times New Roman', serif; }
@page { size: %(page_in)sin %(page_in)sin; margin: %(margin_in)sin; }
.meta-row{ display:flex; justify-content:space-between; align-items:baseline; font-family:'IBM Plex Mono',Consolas,monospace; font-size:9pt; letter-spacing:.08em; color:var(--accent); padding-bottom:9pt; border-bottom:1px solid var(--line); margin-bottom:16pt; }
.title{ font-family:'Newsreader', Georgia, serif; font-weight:500; font-style:normal; font-size:23pt; line-height:1.32; margin:0 0 16pt; text-wrap:balance; }
.lede{ font-size:11.5pt; font-style:italic; line-height:1.42; color:var(--soft); margin:0 0 13pt; break-inside:avoid; break-before:avoid; }
.label{ display:block; font-family:'IBM Plex Mono', Consolas, monospace; font-size:8.5pt; letter-spacing:.14em; text-transform:uppercase; color:var(--muted); margin:13pt 0 5pt; break-after:avoid; }
ul.items{ list-style:none; margin:0 0 11pt; padding:0; break-before:avoid; }
ul.items li{ position:relative; padding-left:1.1em; font-size:10.8pt; line-height:1.4; margin-bottom:2pt; break-inside:avoid; }
ul.items li::before{ content:"\\2013"; position:absolute; left:0; color:var(--accent); }
p.block{ font-size:10.8pt; line-height:1.44; margin:0 0 11pt; orphans:3; widows:3; break-before:avoid; }
p.quiet{ font-size:9pt; line-height:1.4; color:var(--muted); margin:0 0 11pt; break-before:avoid; }
em{ font-style:italic; }
h1, .title, .meta-row { break-after:avoid; }
font[size="1"]{ font-size:7pt; } font[size="2"]{ font-size:9pt; } font[size="3"]{ font-size:10.8pt; }
font[size="4"]{ font-size:13pt; } font[size="5"]{ font-size:16pt; } font[size="6"]{ font-size:20pt; }
font[size="7"]{ font-size:26pt; }
""" % {"page_in": PAGE_IN, "margin_in": MARGIN_IN}


def load_seed():
    with open(SEED_PATH) as f:
        return json.load(f)


def override_path(entry):
    return os.path.join(OVERRIDES_DIR, f"entry-{entry:03d}.html")


def get_body_html(entry):
    """The editable content for this letter: a saved edit if one exists, else the
    original seeded content."""
    p = override_path(entry)
    if os.path.exists(p):
        with open(p) as f:
            return f.read()
    seed = load_seed()
    return seed.get(str(entry), "<p class=\"block\"></p>")


def save_body_html(entry, html):
    with open(override_path(entry), "w") as f:
        f.write(html)


def build_full_page_html(date_long, entry, body_html):
    return f"""<!doctype html><html><head><meta charset="utf-8">
<style>{PAGE_CSS}</style></head><body><div class="letter">
<div class="meta-row"><span>{date_long}</span><span>No. {entry:03d}</span></div>
{body_html}
</div></body></html>"""


def render_entry(entry, manifest):
    from datetime import datetime
    letter = next((m for m in manifest if m["entry"] == entry), None)
    if not letter:
        return {"error": f"no such entry {entry}"}
    dt = datetime.fromisoformat(letter["date_iso"])
    date_long = dt.strftime("%B ") + str(dt.day) + dt.strftime(", %Y")
    body = get_body_html(entry)
    html = build_full_page_html(date_long, entry, body)
    html_path = os.path.join(HERE, f".render-text-{entry:03d}.html")
    with open(html_path, "w") as f:
        f.write(html)
    out_pdf = os.path.join(TEXT_PAGES_ROOT, f"email-{entry:03d}.pdf")
    r = subprocess.run(["node", os.path.join(HERE, "render_text_pdf.js"), html_path, out_pdf],
                        capture_output=True, text=True, timeout=60)
    os.remove(html_path)
    if r.returncode != 0:
        return {"error": r.stderr}
    return {"dest": out_pdf}
