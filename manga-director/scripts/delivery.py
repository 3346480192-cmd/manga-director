"""Offline release and verification against the director's selected files."""
import base64
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path
import zipfile

from PIL import Image

HEAD = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>整话阅读版</title><style>body{background:#202124;margin:0 0 52px}
img{margin:0 auto 8px;display:block;max-width:100%;height:auto}
nav{position:fixed;bottom:0;width:100%;text-align:center;background:#202124ee;padding:10px 0}
a{color:white;margin:0 1em;font:16px sans-serif}</style><body>
"""
TAIL = '<nav><a href="#p1">首页</a><a href="#p{}">末页</a></nav></body></html>\n'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(path, raw):
    if path.suffix.lower() == ".webp":
        return raw
    with Image.open(io.BytesIO(raw)) as src:
        target = io.BytesIO()
        src.convert("RGBA").save(target, "WEBP", lossless=True, method=3, exact=True)
        return target.getvalue()


def tag(index, data, size):
    w, h = size
    return (f'<img id="p{index}" alt="第 {index} 页" width="{w}" height="{h}" '
            'src="data:image/webp;base64,').encode() + base64.b64encode(data) + b'">\n'


def record(row, webp):
    result = dict(page=row["page"], file=row["name"], original=row["original"],
                handoff=row["handoff"], stage=row["stage"],
                references=[k for k in ("work", "clean") if k in row],
                attachment_count=len(row.get("attachments", [])),
                rounds=row["rounds"], issue=row["issue"], sha256=row["sha256"],
                webp_sha256=sha(webp), size=row["size"])
    if "repaired" in row:
        result["repaired"] = row["repaired"]
    return result


def report(rows):
    groups = defaultdict(list)
    for r in rows:
        group = r["stage"]
        if group == "accepted" and (r["rounds"] is not None or "repaired" in r):
            group = "repaired" if r.get("repaired") or r["rounds"] else "first_pass"
        groups[group].append(r["page"])
    return dict(total=len(rows), counts={k: len(v) for k, v in groups.items()},
                groups=dict(groups), pages=rows)


def publish(selected, out):
    out.mkdir(parents=True)
    rows = []
    with (out / "阅读版.html").open("xb") as html, zipfile.ZipFile(out / "完整.zip", "x") as z:
        html.write(HEAD.encode())
        for i, row in enumerate(selected, 1):
            path = Path(row["path"])
            raw = path.read_bytes()
            require(sha(raw) == row["sha256"], f"{path}: file changed")
            z.writestr(row["name"], raw)
            webp = encoded(path, raw)
            html.write(tag(i, webp, row["size"]))
            rows.append(record(row, webp))
        html.write(TAIL.format(len(rows)).encode())
    with (out / "发布记录.json").open("x", encoding="utf-8") as f:
        json.dump(report(rows), f, ensure_ascii=False, indent=2)


def verify(selected, out):
    rows = []
    names = [r["name"] for r in selected]
    require(len(set(n.casefold() for n in names)) == len(names), "Duplicate entry")
    with (out / "阅读版.html").open("rb") as html, zipfile.ZipFile(out / "完整.zip") as z:
        require(z.namelist() == names, "Wrong ZIP order, missing or extra file")
        require(html.read(len(HEAD.encode())) == HEAD.encode(), "Bad reader header")
        for i, row in enumerate(selected, 1):
            path = Path(row["path"])
            raw = path.read_bytes()
            require(sha(raw) == row["sha256"] and z.read(row["name"]) == raw, f"{path}: ZIP mismatch")
            line = html.readline()
            data = base64.b64decode(line.partition(b"base64,")[2][:-3], validate=True)
            require(line == tag(i, data, row["size"]), f"{path}: invalid image tag")
            with Image.open(io.BytesIO(data)) as webp, Image.open(io.BytesIO(raw)) as src:
                webp.load()
                require(webp.format == "WEBP" and list(webp.size) == row["size"], f"{path}: WebP size")
                if path.suffix.lower() == ".webp":
                    require(raw == data, f"{path}: WebP was re-encoded")
                else:
                    require(src.convert("RGBA").tobytes() == webp.convert("RGBA").tobytes(),
                            f"{path}: reader differs from selected page")
            rows.append(record(row, data))
        require(html.read() == TAIL.format(len(selected)).encode(), "Unexpected reader ending")
    expected = report(rows)
    require(json.loads((out / "发布记录.json").read_text(encoding="utf-8")) == expected, "Report mismatch")
    return dict(files_verified=len(rows), counts=expected["counts"], folder=str(out),
                director_reviewed=sum(r["stage"] in ("accepted", "needs_review") for r in rows),
                worker_checked=expected["counts"].get("worker_checked", 0))
