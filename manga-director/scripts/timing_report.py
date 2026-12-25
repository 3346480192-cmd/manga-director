"""Director CLI timing. No polling, worker imports or inferred work durations."""
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time


def log_step(job, action, start, clock, *, lane=None, count=None, **details):
    end = time.time()
    item = dict(action=action, start=start, end=end,
                seconds=round(time.perf_counter() - clock, 4), **details)
    if lane:
        item["lane"] = lane
    if count is not None:
        item["pages"] = count
    path = job / "timing.jsonl"
    if path.resolve().parent != job or path.is_symlink():
        raise ValueError("Invalid timing log location")
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(item, ensure_ascii=False) + "\n")


def observations(path, lanes):
    """Optional director-entered measurements in seconds. Missing values stay unknown."""
    if path is None:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not data.keys() <= set(lanes) | {"director"}:
        raise ValueError("Unknown lane in reported durations")
    for key, row in data.items():
        fields = {"prepare", "review", "translate"} if key == "director" else {
            "extract", "translate", "letter", "self_check", "total"}
        if not isinstance(row, dict) or not row.keys() <= fields:
            raise ValueError(f"Unexpected timing fields for {key}")
        for value in row.values():
            if type(value) not in (int, float) or not 0 <= value < math.inf:
                raise ValueError(f"Invalid seconds for {key}")
    return data


def timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="milliseconds")


def report(job, pages, selected, supplied):
    events = [json.loads(line) for line in (job / "timing.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    started = next((e["start"] for e in events if e["action"] == "init"), None)
    planned = next((e["end"] for e in events if e["action"] == "plan"), None)
    release = events[-1]

    def elapsed(start, end):
        if start is not None and end is not None and end >= start:
            return round(end-start, 3)
        return None

    by_id = {row["page"]: row for row in selected}
    lanes = {}
    for page in pages:
        key = page["lane"]
        if key == "preserved":
            continue
        row = by_id[page["page"]]
        lane = lanes.setdefault(key, dict(pages=0, known_repairs=0, repair_unknown=0,
                                          needs_review=0, reported=supplied.get(key, {})))
        lane["pages"] += 1
        lane["needs_review"] += int(row["stage"] == "needs_review")
        if row.get("repaired") or row["rounds"]:
            lane["known_repairs"] += 1
        elif row["rounds"] is None and "repaired" not in row:
            lane["repair_unknown"] += 1
    for key, lane in lanes.items():
        last = next((e["end"] for e in reversed(events) if e.get("lane") == key), None)
        lane["plan_to_last_registration"] = elapsed(planned, last)
    tool = Counter()
    for e in events:
        if e["action"] != "publish":
            tool[e["action"]] += e["seconds"]
    tool["publish_with_verify"] = release["seconds"]
    return dict(unit="seconds", started_utc=timestamp(started) if started is not None else None,
                verified_utc=timestamp(release["end"]), wall_seconds=elapsed(started, release["end"]),
                init_to_plan=elapsed(started, planned), tool_seconds={k:round(v,4) for k,v in tool.items()},
                package_seconds=release["package_seconds"], verify_seconds=release["verify_seconds"],
                director_reported=supplied.get("director", {}), lanes=lanes,
                note="墙钟从盘点开始到发布回读完成，含等待，不含后续浏览器检查。各路登记间隔不代表执行耗时。"
                     "reported 为另行提供的实测值，空缺表示未知。重叠时间不相加。")
