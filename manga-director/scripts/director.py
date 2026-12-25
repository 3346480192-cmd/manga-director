"""Coordinate chapters using source images and explicit handoffs only."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
import time

import timing_report

from PIL import Image
from delivery import publish, verify

SKILLS = Path(__file__).resolve().parents[2]
HANDOFF = {
    "parallel": "分段后立即读本段原图、起草并润色。统一提取期间可并行译写，材料就绪后核对漏字和对应关系，直接完成嵌字和自检。跨段疑点单独报回。",
    "editorial": "使用总监提供的定稿台本，对图核实、嵌字并自检。影响译意的疑点报回。",
}
FORMATS = {".webp": "WEBP", ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG",
           ".bmp": "BMP", ".tif": "TIFF", ".tiff": "TIFF", ".avif": "AVIF"}


def unique_object(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"Duplicate JSON key: {key}")
        values[key] = value
    return values


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def write(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def local(root, path):
    path = (root / path).resolve()
    check(path.is_relative_to(root), f"Outside job: {path}")
    return path


def job_path(path):
    job = path.resolve()
    check(not job.is_relative_to(SKILLS), "Keep the job outside installed skills")
    return job


def dimensions(path, *, decode=True):
    with Image.open(path) as img:
        check(FORMATS.get(path.suffix.lower()) == img.format and getattr(img, "n_frames", 1) == 1,
              f"Expected a single image with matching extension: {path}")
        if decode:
            img.load()
        return list(img.size)


def inventory(source, *, decode=True):
    def order(path):
        return [int(s) if s.isdigit() else s.casefold()
                for s in re.split(r"([0-9]+)", str(path.relative_to(source)))]
    files = sorted((p for p in source.rglob("*") if p.is_file() and
                    p.suffix.lower() in FORMATS), key=order)
    check(files, "No source images")
    check(len({p.stem.casefold() for p in files}) == len(files), "Duplicate page IDs")
    check(all(p.resolve().is_relative_to(source) for p in files), "Source link escapes input")
    return [dict(page=p.stem, source=str(p), original=digest(p), size=dimensions(p, decode=decode)) for p in files]


def init(job, source):
    source = source.resolve(strict=True)
    check(source.is_dir() and not job.is_relative_to(source), "Use a separate new job outside source")
    pages = inventory(source)
    job.mkdir(parents=True)
    write(job / "inventory.json", dict(source=str(source), pages=pages))
    return pages


def segments_for(body, spec):
    """One contiguous assignment per executor. A segment may span many story scenes."""
    check(not ("segments" in spec and "scenes" in spec), "Supply one set of assignments")
    segments = spec.get("segments", spec.get("scenes"))
    check(isinstance(segments, list), "Expected segments")
    offsets = {k: i for i, k in enumerate(body, 1)}
    assignments = []
    start = 0
    for segment in segments:
        check(("through" in segment) != ("pages" in segment), "Specify through or pages")
        if "through" in segment:
            end = offsets.get(segment["through"], -1)
            check(end > start, "Segment must end on a later body page")
            keys = body[start:end]
        else:
            keys = segment["pages"]
            check(isinstance(keys, list) and keys and keys == body[start:start+len(keys)],
                  "Include each body page exactly once in reading order")
        context = segment.get("context", "")
        check(isinstance(context, str), "Expected text for segment context")
        assignments.append((keys, context))
        start += len(keys)
    check(start == len(body), "Assignments must cover the entire chapter")
    return assignments


def plan(job, spec):
    inv = read(job / "inventory.json")
    check(inv["pages"] == inventory(Path(inv["source"]), decode=False), "Source changed since inventory")
    pages = {p["page"]: p for p in inv["pages"]}
    order = spec.get("order", list(pages))
    keep = spec.get("preserve", [])
    mode = spec.get("mode", "parallel")
    check(mode in HANDOFF, "Unknown mode")
    check(isinstance(order, list) and isinstance(keep, list), "Use arrays of page IDs")
    check(sorted(order) == sorted(pages), "Order must cover the original pages exactly once")
    check(len(set(keep)) == len(keep) and set(keep) <= pages.keys(), "Invalid preserved list")
    body = [k for k in order if k not in keep]
    assignments = segments_for(body, spec)
    lead = spec.get("lead", "scene-01") if body else None
    check(not body or lead in {f"scene-{i:02}" for i in range(1, len(assignments)+1)},
          "Unknown extraction lead")
    common = dict(mode=mode, handoff=HANDOFF[mode], context=spec.get("context", ""),
                  lead=lead,
                  materials=spec.get("materials", ""))
    for key in keep:
        pages[key]["lane"] = "preserved"
    dispatch = local(job, "dispatch")
    dispatch.mkdir()
    (job / "submissions").mkdir()
    for i, (keys, context) in enumerate(assignments, 1):
        lane = f"scene-{i:02}"
        root = dispatch / lane
        root.mkdir()
        for k in keys:
            pages[k]["lane"] = lane
        preparation = ("负责本话共享提取，启动后同步处理本段，准备好即通知其余各路。"
                       if lane == lead else "复用主组员的提取材料，勿重复提取。先做不依赖它的工作。")
        write(root / "task.json", dict(**common, segment=context, preparation=preparation, output=str(root),
                                       pages=[pages[k] for k in keys]))
    write(dispatch / "plan.json", dict(**common, inventory=digest(job / "inventory.json"),
                                      pages=[pages[k] for k in order]))
    write(dispatch / "binding.json", {"plan": digest(dispatch / "plan.json"),
                                      "tasks": {p.parent.name: digest(p)
                                                for p in dispatch.glob("scene-*/task.json")}})
    return {k: pages[k]["lane"] for k in order}


def load_plan(job):
    root = local(job, "dispatch")
    binding = read(root / "binding.json")
    check("tasks" in binding and (job / "submissions").is_dir(),
          "Use a fresh job and submit the chosen images again")
    check(binding["plan"] == digest(root / "plan.json"), "Dispatch plan changed")
    for lane, expected in binding["tasks"].items():
        check(digest(local(root, lane) / "task.json") == expected, f"{lane}: task changed")
    data = read(root / "plan.json")
    check(data["inventory"] == digest(job / "inventory.json"), "Inventory changed")
    return data["pages"]


def source_check(p):
    check(digest(p["source"]) == p["original"], f'{p["page"]}: source changed')


def describe(job, p, row, *, decode=True):
    """Freeze only the selected artifacts. Never infer files from private work directories."""
    k = p["page"]
    source_check(p)
    if p["lane"] == "preserved":
        return dict(page=k, stage="preserved", path=p["source"], size=p["size"],
                    sha256=p["original"], name=Path(p["source"]).name, rounds=0, note="")
    root = local(job, "dispatch/" + p["lane"])
    check(row["page"] == k, f"{k}: wrong page")
    stage = row["stage"]
    check(stage in ("ready", "needs_review", "failed"), f"{k}: invalid handoff status")
    note = row.get("note", "")
    check(isinstance(note, str) and (stage == "ready" or note.strip()), f"{k}: describe the issue")
    rounds = row.get("rounds")
    check(rounds is None or (type(rounds) is int and rounds >= 0), f"{k}: invalid repair count")
    info = dict(page=k, stage=stage, note=note, rounds=rounds)
    if "risk" in row:
        check(isinstance(row["risk"], str) and row["risk"].strip(), f"{k}: describe the risk")
        info["risk"] = row["risk"].strip()
    if "repaired" in row:
        flag = row["repaired"]
        check(type(flag) is bool and (rounds is None or flag == (rounds > 0)),
              f"{k}: conflicting or invalid repair status")
        info["repaired"] = flag
    if stage == "failed":
        return info

    path = local(root, row["file"])
    size = dimensions(path, decode=decode)
    sha256 = digest(path)
    check(sha256 != p["original"], f"{k}: unchanged original submitted as translated")
    info.update(path=str(path), size=size, sha256=sha256, name=k + path.suffix.lower())
    for field in ("work", "clean"):
        if field in row:
            # May be shared across scenes. No assumptions about scale or storage layout.
            image = local(job, root / row[field])
            dimensions(image, decode=decode)
            info[field] = str(image)
            info[field + "_hash"] = digest(image)
    attachments = row.get("attachments", [])
    check(isinstance(attachments, list), f"{k}: expected list of evidence files")
    info["attachments"] = []
    for item in attachments:
        file = local(job, root / item)
        info["attachments"].append(dict(path=str(file), sha256=digest(file)))
    return info


def submit(job, pages, lane, rows):
    """Append a batch. Revisions supersede earlier submissions for those pages only."""
    assigned = {p["page"]: p for p in pages if p["lane"] == lane}
    check(assigned and lane != "preserved", "Unknown assignment")
    check(isinstance(rows, list) and rows, "Expected nonempty list of results")
    batch = {}
    for row in rows:
        k = row["page"]
        check(k in assigned and k not in batch, f"{k}: unassigned or repeated page")
        check(set(row) <= {"page", "stage", "file", "note", "rounds", "repaired", "risk", "work", "clean", "attachments"},
              f"{k}: unknown handoff field")
        info = describe(job, assigned[k], row)
        batch[k] = dict(input=row, snapshot=info)
    folder = local(local(job, "submissions"), lane)
    folder.mkdir(exist_ok=True)
    serial = 1 + max((int(f.stem) for f in folder.glob("*.json")), default=0)
    write(folder / f"{serial:08d}.json", batch)
    return dict(lane=lane, revision=serial, pages=list(batch))


def submit_directory(job, pages, lane, folder, *, checked=False, only=None,
                     exceptions=None, repaired=None):
    """Use a single explicitly selected final directory. Never pick a version by age."""
    check(checked, "Confirm worker self-check and final selection first (--checked)")
    assigned = [p for p in pages if p["lane"] == lane]
    check(assigned and lane != "preserved", "Unknown assignment")
    ids = [p["page"] for p in assigned]
    keys = ids if only is None else only
    check(keys and len(keys) == len(set(keys)) and set(keys) <= set(ids),
          "Empty, duplicate or unassigned batch selection")
    names = {k.casefold(): k for k in ids}
    root = local(local(job, "dispatch"), lane)
    check(root == job / "dispatch" / lane, "Redirected assignment folder")
    final = local(root, folder)
    check(final != root and final.is_dir(), "Specify a dedicated final subdirectory")
    found = {}
    conflicts = []
    for path in sorted(final.iterdir()):
        if path.is_dir():
            conflicts.append(f"nested folder {path.name}")
            continue
        if path.suffix.lower() not in FORMATS:
            continue
        if not path.is_file() or path.is_symlink() or path.resolve().parent != final:
            conflicts.append(f"not a local image {path.name}")
            continue
        key = names.get(path.stem.casefold())
        if key is None:
            conflicts.append(f"unassigned {path.name}")
        elif key in found:
            conflicts.append(f"multiple versions {found[key].name}, {path.name}")
        else:
            found[key] = path
    conflicts.extend(f"missing {k}" for k in keys if k not in found)
    check(not conflicts, "Batch rejected: " + "; ".join(conflicts[:12]) +
          (f" (+{len(conflicts)-12})" if len(conflicts) > 12 else ""))
    if only is None:
        check(not latest(job, assigned), "Previous handoff exists. Use --pages for changed or new pages")
    extras = {} if exceptions is None else exceptions
    check(isinstance(extras, dict) and extras.keys() <= set(keys),
          "Exceptions must be keyed by selected page")
    repairs = set(repaired or [])
    check(len(repairs) == len(repaired or []) and repairs <= set(keys), "Duplicate or unassigned repair")
    rows = []
    for k in ids:
        if k not in keys:
            continue
        extra = extras.get(k, {})
        check(isinstance(extra, dict) and not (extra.keys() & {"page", "file"})
              and extra.get("stage", "ready") in ("ready", "needs_review"),
              f"{k}: invalid exception, use submit for manual selection")
        row = dict(page=k, file=str(found[k].relative_to(root)), stage="ready")
        row.update(extra)
        if k in repairs:
            check(row.get("repaired", True) is True, f"{k}: conflicting repair declarations")
            row["repaired"] = True
        rows.append(row)
    return submit(job, pages, lane, rows)


def latest(job, pages):
    records = {}
    for lane in {p["lane"] for p in pages} - {"preserved"}:
        folder = local(job, "submissions/" + lane)
        for file in sorted(folder.glob("*.json")):
            for k, entry in read(file).items():
                records[lane, k] = (file.stem, entry, (lane, k) in records)
    return records


def snapshot(job, p, records):
    lane, k = p["lane"], p["page"]
    if lane == "preserved":
        return describe(job, p, None)
    check((lane, k) in records, f"{k}: waiting for {lane}")
    revision, entry, resubmitted = records[lane, k]
    # The initial handoff fully decoded each file. Recheck its bytes before reuse.
    info = describe(job, p, entry["input"], decode=False)
    check(info == entry["snapshot"], f"{k}: submitted files changed, submit again")
    if resubmitted:
        info["resubmitted"] = True
    return dict(**info, revision=revision)


def preview(p, info, out):
    files = [p["source"]] + [info[key] for key in ("work", "clean", "path") if key in info]
    w, h = p["size"]
    ratio = min(1, 1000 / w, 2400 / h)
    width, height = max(1, round(w*ratio)), max(1, round(h*ratio))
    result = Image.new("RGB", ((width + 6)*len(files)-6, height), "#999999")
    for i, path in enumerate(files):
        with Image.open(path) as img:
            scale = min(width / img.width, height / img.height)
            size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
            result.paste(img.convert("RGB").resize(size, Image.Resampling.LANCZOS),
                         ((width + 6)*i + (width-size[0])//2, (height-size[1])//2))
    result.save(out)


def edges(pages):
    """Find both sides of every handoff even when reviewing just one batch."""
    first, last = {}, {}
    for p in pages:
        if p["lane"] != "preserved":
            first.setdefault(p["lane"], p["page"])
            last[p["lane"]] = p["page"]
    return set(first.values()) | set(last.values())


def requires_attention(info):
    # Notes are informational. Keep a conservative fallback for older unstructured records.
    note = re.sub(r"无需返修|未返修|无返修|无疑点|复核通过|无需复核", "", info.get("note", ""))
    return bool(info.get("risk") or info.get("repaired") or info.get("rounds")
                or info.get("resubmitted")
                or re.search(r"疑点|待核|复核|回看|返修|换版|漏译|错泡|残笔|残字|误擦|出框|压线|repair|recheck",
                             note, re.I))


def can_use_self_check(info, required):
    return (info["stage"] == "ready" and info["page"] not in required
            and not requires_attention(info))


def collect(job, pages, out=None, *, only=None, focus=None):
    required = edges(pages)
    if only is not None:
        pages = [p for p in pages if p["page"] in only]
        check(pages and len(pages) == len(only), "Unknown or repeated page")
    if focus is not None:
        check(set(focus) <= {p["page"] for p in pages}, "Focus page outside review batch")
        required.update(focus)
    rows = []
    records = latest(job, pages)
    if out:
        out.mkdir(parents=True)
    for p in pages:
        try:
            info = snapshot(job, p, records)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            if out:
                raise
            rows.append(dict(page=p["page"], pending=str(exc),
                             waiting=p["lane"] != "preserved" and (p["lane"], p["page"]) not in records))
            continue
        if out:
            check(info["stage"] != "failed", f'{p["page"]}: {info["note"]}')
            verdict = ""
            if focus is not None and can_use_self_check(info, required):
                verdict = "worker_checked"
            elif focus is not None and info["stage"] == "preserved" and p["page"] not in required:
                verdict = "preserved"
            else:
                preview(p, info, out / (p["page"] + ".png"))
            rows.append(dict(snapshot=info, verdict=verdict, issue="",
                             self_check_only=verdict == "worker_checked"))
        else:
            rows.append(dict(page=p["page"], stage=info["stage"], rounds=info["rounds"],
                             note=info["note"], risk=info.get("risk"),
                             attention=requires_attention(info),
                             repair_unknown=info["rounds"] is None and "repaired" not in info))
    if out:
        write(out / "decisions.json", rows)
        write(out / "inspect.json", [r["snapshot"]["page"] for r in rows if not r["verdict"]])
    return rows


def selection(job, pages, reviews):
    decisions = {}
    for folder in reviews:
        for row in read(local(job, folder) / "decisions.json"):
            if not row["verdict"]:
                continue
            key = row["snapshot"]["page"]
            check(key not in decisions, f"{key}: conflicting decisions")
            decisions[key] = row
    check(set(decisions) == {p["page"] for p in pages}, "Final review must cover every page")
    records = latest(job, pages)
    selected = []
    required = edges(pages)
    allowed = {"preserved": {"preserved"}, "ready": {"accepted", "needs_review"},
               "needs_review": {"needs_review"}, "failed": set()}
    for p in pages:
        k = p["page"]
        row = decisions[k]
        info = snapshot(job, p, records)
        check(info == row["snapshot"], f"{k}: changed after review")
        verdict = row["verdict"]
        if verdict == "worker_checked":
            check(row.get("self_check_only") is True and can_use_self_check(info, required),
                  f"{k}: director review required")
        else:
            check(not row.get("self_check_only"), f"{k}: review this page before changing its verdict")
            check(verdict in allowed[info["stage"]], f"{k}: incompatible verdict")
        issue = row["issue"].strip()
        check(bool(issue) == (verdict == "needs_review"), f"{k}: issue and verdict disagree")
        selected.append({**info, "handoff": info["stage"], "stage": verdict,
                         "issue": issue, "original": p["original"]})
    check(len({Path(r["path"]) for r in selected}) == len(pages), "Repeated output file")
    return selected


def brief(keys, limit=8):
    return keys if len(keys) <= limit else dict(count=len(keys), first=keys[:limit])


def plan_summary(mapping):
    groups = {}
    for key, lane in mapping.items():
        groups.setdefault(lane, []).append(key)
    keep = groups.pop("preserved", [])
    return dict(total=len(mapping), preserved=len(keep),
                lanes={lane: [keys[0], keys[-1], len(keys)] for lane, keys in groups.items()},
                details="dispatch/plan.json")


def status_summary(pages, rows):
    lanes = {}
    problems = []
    unknown = 0
    for p, row in zip(pages, rows):
        lane = p["lane"]
        counts = lanes.setdefault(lane, Counter())
        counts["total"] += 1
        state = row.get("stage", "waiting" if row.get("waiting") else "invalid")
        counts[state] += 1
        if state in ("invalid", "failed", "needs_review") or row.get("attention"):
            problems.append(p["page"])
        if row.get("repair_unknown"):
            unknown += 1
    return dict(total=len(pages), lanes=lanes, attention=brief(problems),
                repair_unknown=unknown)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for action in ("init", "plan", "submit", "submit-dir", "status", "review", "publish", "verify"):
        sub = subs.add_parser(action)
        sub.add_argument("job", type=Path)
        if action not in ("publish", "verify"):
            sub.add_argument("--full", action="store_true", help="Include detailed per-page output")
        if action == "init":
            sub.add_argument("source", type=Path)
        if action == "plan":
            sub.add_argument("spec", type=Path)
        if action in ("submit", "submit-dir"):
            sub.add_argument("lane")
        if action == "submit":
            sub.add_argument("results", type=Path)
        if action == "submit-dir":
            sub.add_argument("folder", help="Dedicated, flat final subdirectory of this lane")
            sub.add_argument("--checked", action="store_true", required=True,
                             help="The worker explicitly selected and checked this batch")
            sub.add_argument("--exceptions", type=Path, help="Optional JSON keyed by page ID")
            sub.add_argument("--repaired", nargs="+", help="Known repairs, count not required")
        if action in ("review", "status", "submit-dir"):
            sub.add_argument("--pages", nargs="+")
        if action == "review":
            sub.add_argument("folder")
            sub.add_argument("--focus", nargs="*", metavar="PAGE",
                             help="Review boundaries, issues, revisions and optional extra pages. "
                                  "Credit other ready pages to worker self-check only.")
        if action in ("publish", "verify"):
            sub.add_argument("folder")
            sub.add_argument("--reviews", required=True, nargs="+")
        if action == "publish":
            sub.add_argument("--durations", type=Path, help="Optional measured phase times in seconds")
    args = parser.parse_args()
    job, action = job_path(args.job), args.action
    start, clock = time.time(), time.perf_counter()

    def log(**details):
        timing_report.log_step(job, action, start, clock, **details)

    if action == "init":
        pages = init(job, args.source)
        log(count=len(pages))
        if args.full:
            return pages
        return dict(total=len(pages), first=pages[0]["page"], last=pages[-1]["page"],
                    details="inventory.json")
    if action == "plan":
        spec = read(args.spec)
        mapping = plan(job, spec)
        log(count=len(mapping))
        if args.full:
            return mapping
        summary = plan_summary(mapping)
        return dict(summary, lead=spec.get("lead", "scene-01") if summary["lanes"] else None)
    pages = load_plan(job)
    if action in ("submit", "submit-dir"):
        if action == "submit-dir":
            result = submit_directory(job, pages, args.lane, args.folder, checked=args.checked,
                                      only=args.pages, repaired=args.repaired,
                                      exceptions=read(args.exceptions) if args.exceptions else None)
        else:
            result = submit(job, pages, args.lane, read(args.results))
        log(lane=args.lane, count=len(result["pages"]))
        if not args.full:
            result["pages"] = len(result["pages"])
        return result
    if action == "status":
        rows = collect(job, pages, only=args.pages)
        return rows if args.full or args.pages else status_summary(pages, rows)
    out = local(job, args.folder)
    if action != "verify":
        protected = {job / "dispatch", job / "submissions"}
        check(not any(out.is_relative_to(root) for root in protected), "Use a separate output folder")
    if action == "review":
        rows = collect(job, pages, out, only=args.pages, focus=args.focus)
        log(count=len(rows))
        inspect = [r["snapshot"]["page"] for r in rows if not r["verdict"]]
        return dict(review=str(out), pages=len(rows), details="inspect.json",
                    inspect=inspect if args.full else brief(inspect, 16),
                    worker_checked=sum(r["verdict"] == "worker_checked" for r in rows))
    selected = selection(job, pages, args.reviews)
    if action == "verify":
        return verify(selected, out)
    measured = timing_report.observations(args.durations, {p["lane"] for p in pages} - {"preserved"})
    packing = time.perf_counter()
    publish(selected, out)
    checking = time.perf_counter()
    result = verify(selected, out)
    log(count=len(selected), package_seconds=round(checking-packing, 4),
        verify_seconds=round(time.perf_counter()-checking, 4))
    times = timing_report.report(job, pages, selected, measured)
    write(out / "耗时统计.json", times)
    return dict(**result, wall_seconds=times["wall_seconds"], timing="耗时统计.json")


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2 if "--full" in sys.argv else None))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, AttributeError) as exc:
        sys.exit(f"director: {exc}")
