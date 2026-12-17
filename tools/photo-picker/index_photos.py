import csv, json, re, os, sys
from datetime import datetime

PHOTOS_ROOT = "/home/zach/lukes-mission-book/photos/unzipped"
DUMP_PATH = "/tmp/photo_exif_dump.tsv"
INDEX_PATH = os.path.join(os.path.dirname(__file__), "index.json")

FNAME_PATTERNS = [
    re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})[_-](\d{2})(\d{2})(\d{2})"),  # 20250329_113733
    re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)"),                     # 20250329
]

def parse_filename_date(fname):
    for pat in FNAME_PATTERNS:
        m = pat.search(fname)
        if not m:
            continue
        g = m.groups()
        try:
            if len(g) == 6:
                y, mo, d, h, mi, s = (int(x) for x in g)
                return datetime(y, mo, d, h, mi, s)
            else:
                y, mo, d = (int(x) for x in g)
                return datetime(y, mo, d)
        except ValueError:
            continue
    return None

def parse_exif(s):
    if not s or s == "-" or s.startswith("0000"):
        return None
    try:
        return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None

def main():
    rows = []
    with open(DUMP_PATH, newline="") as f:
        reader = csv.reader(f, delimiter="\t")
        for row in reader:
            if len(row) != 5:
                continue
            rows.append(row)

    entries = []
    for i, (dto, cd, fmod, directory, fname) in enumerate(rows):
        relpath = os.path.normpath(os.path.join(directory, fname)).lstrip("./")
        abspath = os.path.join(PHOTOS_ROOT, relpath)
        area = relpath.split(os.sep)[0] if os.sep in relpath else relpath

        date = parse_exif(dto) or parse_exif(cd) or parse_filename_date(fname) or parse_exif(fmod)
        if date is None:
            try:
                date = datetime.fromtimestamp(os.path.getmtime(abspath))
            except OSError:
                continue

        try:
            size = os.path.getsize(abspath)
        except OSError:
            size = 0

        entries.append({
            "id": i,
            "relpath": relpath,
            "area": area,
            "filename": fname,
            "date": date.isoformat(),
            "size": size,
        })

    entries.sort(key=lambda e: e["date"])
    with open(INDEX_PATH, "w") as f:
        json.dump(entries, f, indent=1)
    print(f"Indexed {len(entries)} photos -> {INDEX_PATH}")
    if entries:
        print("Date range:", entries[0]["date"], "to", entries[-1]["date"])

if __name__ == "__main__":
    main()
