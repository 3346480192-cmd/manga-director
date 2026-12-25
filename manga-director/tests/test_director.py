"""Synthetic chapter tests using only the director's public handoff files."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import director as d


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def image(path, shade, scale=1):
    path.parent.mkdir(exist_ok=True, parents=True)
    Image.new("RGB", (120*scale, 180*scale), (shade, 30, 60)).save(path)
    return path


class Chapter(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src, self.job = self.root / "原图", self.root / "job"
        self.out = self.job / "交付"
        for name, i in [("10.png", 10), ("1.webp", 1), ("2.jpg", 2)]:
            image(self.src / name, i)
        self.spec = dict(mode="parallel", preserve=["1"],
                         segments=[dict(through=k, context="承接") for k in ("2", "10")])

    def start(self, mode="parallel"):
        d.init(self.job, self.src)
        self.spec.update(mode=mode)
        self.lanes = d.plan(self.job, self.spec)
        self.pages = d.load_plan(self.job)

    def folder(self, k):
        return self.job / "dispatch" / self.lanes[k]

    def hand(self, k, **extra):
        row = dict(page=k, stage="ready", file="新目录/" + k + "最终.png")
        row.update(extra)
        if row["stage"] != "failed":
            image(self.folder(k) / row["file"], 60 + int(k), 4)
        d.submit(self.job, self.pages, self.lanes[k], [row])

    def review(self, name="验收", keys=None):
        pages = [p for p in self.pages if not keys or p["page"] in keys]
        rows = d.collect(self.job, pages, self.job / name)
        for row in rows:
            info = row["snapshot"]
            row["verdict"] = "accepted" if info["stage"] == "ready" else info["stage"]
            row["issue"] = info["note"] if info["stage"] == "needs_review" else ""
        save(self.job / name / "decisions.json", rows)
        return rows

    def ready(self, mode="parallel"):
        self.start(mode)
        self.hand("2", rounds=0)
        self.hand("10", file="另一个目录/whatever.webp", rounds=5)
        self.rows = self.review()
        self.decisions = self.job / "验收/decisions.json"

    def choose(self, *reviews):
        return d.selection(self.job, self.pages, reviews or ["验收"])

    def release(self):
        d.publish(self.choose(), self.out)
        return d.verify(self.choose(), self.out)

    def test_independent_cli(self):
        # Mount only the director scripts. Neither the agent nor any helper is installed here.
        tool = self.root / "isolated" / "skills" / "director" / "scripts"
        tool.mkdir(parents=True)
        for file in ("director.py", "delivery.py", "timing_report.py", "browser-check.cjs"):
            shutil.copyfile(SCRIPTS / file, tool / file)
        def run(verb, *args):
            p = subprocess.run([sys.executable, "-B", "-E", "-X", "utf8", tool / "director.py",
                                verb, self.job, *args], capture_output=True, cwd=self.root)
            self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8"))
            return json.loads(p.stdout.decode("utf-8"))
        self.assertEqual(run("init", self.src)["total"], 3)
        save(self.job / "spec.json", self.spec)
        lanes = run("plan", self.job / "spec.json", "--full")
        for k in ("2", "10"):
            folder = self.job / "dispatch" / lanes[k]
            image(folder / "成品.jpg", 99, 3)
            save(self.job / "result.json", [dict(page=k, stage="ready", file="成品.jpg")])
            run("submit", lanes[k], self.job / "result.json")
        self.assertEqual(run("status")["lanes"][lanes["2"]]["ready"], 1)
        self.assertEqual(run("status", "--full")[1]["stage"], "ready")
        self.assertEqual(run("status", "--pages", "10")[0]["page"], "10")
        run("review", "check")
        path = self.job / "check/decisions.json"
        rows = d.read(path)
        for row in rows:
            row.update(verdict="preserved" if row["snapshot"]["page"] == "1" else "accepted")
        save(path, rows)
        self.assertEqual(run("publish", "交付", "--reviews", "check")["files_verified"], 3)
        self.assertEqual(run("verify", "交付", "--reviews", "check")["counts"]["accepted"], 2)
        timing = d.read(self.out / "耗时统计.json")
        self.assertGreaterEqual(timing["wall_seconds"], timing["init_to_plan"])
        self.assertEqual(timing["lanes"][lanes["2"]]["repair_unknown"], 1)
        self.assertEqual(timing["lanes"][lanes["2"]]["reported"], {})
        self.assertNotIn("verify", timing["tool_seconds"])
        if os.getenv("DIRECTOR_BROWSER"):
            subprocess.run(["node", tool / "browser-check.cjs", self.out], timeout=150, check=True)

    def test_arbitrary_names_scale_and_rounds(self):
        self.ready()
        counts = self.release()["counts"]
        self.assertEqual(counts, dict(preserved=1, first_pass=1, repaired=1))
        with zipfile.ZipFile(self.out / "完整.zip") as z:
            self.assertEqual(z.namelist(), ["1.webp", "2.png", "10.webp"])
            self.assertEqual(z.read("1.webp"), (self.src / "1.webp").read_bytes())
            self.assertEqual(z.read("10.webp"), (self.folder("10") / "另一个目录/whatever.webp").read_bytes())
        with self.assertRaises(FileExistsError):
            self.release()

    def test_unknown_internal_files_ignored(self):
        self.spec["segments"] = [dict(through="10")]
        self.ready()
        for name in ("private.new", "old.json", "ignore.png"):
            (self.folder("2") / name).write_bytes(b"unsupported")
        self.release()

    def test_unresolved_issue(self):
        self.start("editorial")
        self.hand("2", stage="needs_review", note="右上残笔")
        self.hand("10")
        rows = self.review()
        self.assertEqual(self.release()["counts"]["needs_review"], 1)
        rows[1].update(verdict="accepted", issue="")
        save(self.job / "验收/decisions.json", rows)
        with self.assertRaises(ValueError):
            self.choose()

    def test_director_can_flag_ready(self):
        self.ready()
        self.rows[1].update(verdict="needs_review")
        save(self.decisions, self.rows)
        with self.assertRaises(ValueError):
            self.choose()
        self.rows[1].update(issue="下方画线变细")
        save(self.decisions, self.rows)
        self.assertEqual(self.release()["counts"]["needs_review"], 1)
        page = d.read(self.out / "发布记录.json")["pages"][1]
        self.assertEqual((page["handoff"], page["stage"]), ("ready", "needs_review"))
        self.assertEqual(page["references"], [])

    def test_failure_and_recovery(self):
        self.start()
        self.hand("2", stage="failed", note="未出图")
        self.hand("10")
        self.assertEqual(d.collect(self.job, self.pages)[1]["stage"], "failed")
        with self.assertRaises(ValueError):
            self.review("failed")
        self.hand("2")
        self.review()
        self.release()

    def test_only_preserved_custom_order(self):
        self.spec.update(preserve=["1", "2", "10"], segments=[], order=["10", "1", "2"])
        self.start()
        self.review()
        self.assertEqual(self.release()["counts"]["preserved"], 3)
        with zipfile.ZipFile(self.out / "完整.zip") as z:
            self.assertEqual(z.namelist(), ["10.png", "1.webp", "2.jpg"])

    def test_bad_plan(self):
        d.init(self.job, self.src)
        for keys in (["2"], ["2", "2", "10"], ["10", "2"], ["1", "2", "10"]):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                d.plan(self.job, dict(self.spec, segments=[dict(pages=keys, context="x")]))
        for ends in (["2"], ["1", "10"], ["2", "2", "10"], ["10", "2"], ["404"]):
            with self.subTest(ends=ends), self.assertRaises(ValueError):
                d.plan(self.job, dict(self.spec, segments=[dict(through=k) for k in ends]))

    def test_only_two_modes_and_direct_handoff(self):
        self.assertEqual(set(d.HANDOFF), {"parallel", "editorial"})
        d.init(self.job, self.src)
        with self.assertRaises(ValueError):
            d.plan(self.job, dict(self.spec, mode="unknown"))
        self.spec.pop("mode")
        self.lanes = d.plan(self.job, self.spec)
        task = d.read(self.folder("2") / "task.json")
        self.assertEqual(task["mode"], "parallel")
        self.assertIn("直接完成", task["handoff"])
        self.pages = d.load_plan(self.job)
        self.hand("2")
        self.assertEqual(d.collect(self.job, self.pages)[1]["stage"], "ready")

    def test_workload_segments(self):
        source = self.root / "100p"
        for i in range(1, 101):
            image(source / f"{i:03}.png", i)
        d.init(self.job, source)
        segments = [dict(through="034", context="前三场"), dict(through="067", context="接下来两场"),
                    dict(through="100", context="最后三场")]
        self.lanes = d.plan(self.job, dict(preserve=["001"], segments=segments))
        pages = d.load_plan(self.job)
        tasks = [d.read(self.folder(k) / "task.json") for k in ("002", "035", "068")]
        self.assertEqual(len(set(self.lanes.values()) - {"preserved"}), 3)
        self.assertEqual([len(t["pages"]) for t in tasks], [33]*3)
        self.assertEqual([p["page"] for t in tasks for p in t["pages"]],
                         [f"{i:03}" for i in range(2, 101)])
        self.assertEqual(d.edges(pages), {"002", "034", "035", "067", "068", "100"})

    def test_editorial_accepts_one_assignment(self):
        self.spec["segments"] = [dict(through="10", context="多个场景")]
        self.start("editorial")
        self.assertEqual(self.lanes["2"], self.lanes["10"])
        self.assertIn("定稿台本", d.read(self.folder("2") / "task.json")["handoff"])

    def test_focus_and_full_review_in_one_release(self):
        for n in range(3, 10):
            image(self.src / f"{n}.png", n)
        self.spec["segments"] = [dict(through="8"), dict(through="10")]
        self.start()
        self.hand("2")
        self.hand("3")
        early = d.collect(self.job, self.pages, self.job / "早", only=["2", "3"])
        self.assertTrue(all(not r["verdict"] for r in early))
        for row in early:
            row.update(verdict="accepted")
        save(self.job / "早/decisions.json", early)
        self.hand("4")
        self.hand("5", rounds=1)
        self.hand("6", note="回看上文")
        self.hand("7")
        self.hand("8")
        self.hand("9")
        self.hand("10", stage="needs_review", note="疑点")
        rest = [p["page"] for p in self.pages if p["page"] not in ("2", "3")]
        out = self.job / "晚"
        rows = d.collect(self.job, self.pages, out, only=rest, focus=["7"])
        self.assertEqual([r["snapshot"]["page"] for r in rows if not r["verdict"]],
                         ["5", "6", "7", "8", "9", "10"])
        self.assertFalse((out / "4.png").exists())
        for row in rows:
            if not row["verdict"]:
                item = row["snapshot"]
                if item["stage"] == "needs_review":
                    row.update(verdict="needs_review", issue=item["note"])
                else:
                    row.update(verdict="accepted")
        save(out / "decisions.json", rows)
        chosen = self.choose("早", "晚")
        d.publish(chosen, self.out)
        stats = d.verify(chosen, self.out)
        self.assertEqual((stats["director_reviewed"], stats["worker_checked"]), (8, 1))
        self.assertEqual(d.read(self.out / "发布记录.json")["groups"]["worker_checked"], ["4"])
        for row in rows:
            if row["snapshot"]["page"] in {"5", "6", "7", "8", "9", "10"}:
                previous = row["verdict"]
                row["verdict"] = "worker_checked"
                save(out / "decisions.json", rows)
                with self.assertRaisesRegex(ValueError, "director review required"):
                    self.choose("早", "晚")
                row["verdict"] = previous
        rows[1]["verdict"] = "accepted"
        save(out / "decisions.json", rows)
        with self.assertRaisesRegex(ValueError, "review this page"):
            self.choose("早", "晚")

    def test_focus_cannot_skip_replacement(self):
        image(self.src / "3.png", 3)
        self.spec["segments"] = [dict(through="10")]
        self.start()
        self.hand("2")
        self.hand("3")
        self.hand("10")
        rows = d.collect(self.job, self.pages, self.job / "首", focus=[])
        self.assertEqual(rows[2]["verdict"], "worker_checked")
        self.hand("3", file="换版.jpg")
        only = d.collect(self.job, self.pages, self.job / "修", focus=[], only=["3"])
        self.assertEqual(only[0]["verdict"], "")
        self.assertTrue((self.job / "修/3.png").is_file())

    def test_focus_validates_scope(self):
        self.ready()
        with self.assertRaises(ValueError):
            d.collect(self.job, self.pages, self.job / "越界", only=["2"], focus=["10"])
        with self.assertRaises(ValueError):
            d.collect(self.job, self.pages, self.job / "错误", only=["2", "2"])

    def test_scope_and_duplicate_submission(self):
        self.start()
        root = self.folder("2")
        image(root / "test.png", 20)
        good = dict(page="2", stage="ready", file="test.png")
        for bad in (dict(good, page="10"), dict(good, file="../scene-02/test.png"),
                    dict(good, rounds=-1), dict(good, stage="needs_review"), good):
            with self.assertRaises(ValueError):
                d.submit(self.job, self.pages, self.lanes["2"], [good, bad])
        self.assertIn("pending", d.collect(self.job, self.pages)[1])

    def test_revisions(self):
        self.ready()
        self.hand("2", file="修订.webp", rounds=7)
        with self.assertRaisesRegex(ValueError, "changed after review"):
            self.choose()
        self.review("新版", ["2"])
        with self.assertRaises(ValueError):
            self.choose("验收", "新版")
        self.rows[1]["verdict"] = ""
        save(self.decisions, self.rows)
        with self.assertRaises(ValueError):
            self.choose()
        selection = self.choose("验收", "新版")
        d.publish(selection, self.out)
        self.assertEqual(d.verify(selection, self.out)["counts"]["repaired"], 2)

    def test_opaque_attachments_and_previews(self):
        self.start()
        files = [image(self.job / "底图.png", 80), image(self.job / "准备.jpg", 77, 3),
                 self.job / "证明.any"]
        files[-1].write_bytes(b"\x00new format")
        self.hand("2", clean=str(files[0]), work=str(files[1]), attachments=[str(files[-1])])
        self.hand("10")
        self.review()
        with Image.open(self.job / "验收/2.png") as preview:
            self.assertEqual(preview.width, 4*120+18)
        self.release()
        page = d.read(self.out / "发布记录.json")["pages"][1]
        self.assertEqual(page["references"], ["work", "clean"])
        self.assertEqual(page["attachment_count"], 1)
        for file in files:
            raw = file.read_bytes()
            if file.suffix == ".any":
                file.write_bytes(b"different")
            else:
                image(file, 11)
            with self.assertRaises(ValueError):
                self.choose()
            file.write_bytes(raw)

    def test_stale_output(self):
        self.ready()
        image(Path(self.rows[1]["snapshot"]["path"]), 123)
        with self.assertRaises(ValueError):
            self.choose()
        self.assertIn("pending", d.collect(self.job, self.pages)[1])

    def test_changed_source(self):
        self.ready()
        image(self.src / "2.jpg", 236)
        with self.assertRaises(ValueError):
            self.choose()

    def test_no_original_as_translated(self):
        self.start()
        path = self.folder("2") / "raw.jpg"
        shutil.copyfile(self.src / "2.jpg", path)
        with self.assertRaises(ValueError):
            d.submit(self.job, self.pages, self.lanes["2"],
                     [dict(page="2", stage="ready", file="raw.jpg")])

    def test_tampered_release(self):
        self.ready()
        self.release()
        for name in ("发布记录.json", "阅读版.html", "完整.zip"):
            path = self.out / name
            raw = path.read_bytes()
            if name.endswith(".zip"):
                with zipfile.ZipFile(path, "a") as z:
                    z.writestr("extra.png", b"x")
            else:
                path.write_bytes(raw.replace(b"base64,", b"base64,Y", 1) if name.endswith(".html") else b"{}")
            with self.assertRaises(ValueError):
                d.verify(self.choose(), self.out)
            path.write_bytes(raw)

    def test_boundaries(self):
        with self.assertRaises(ValueError):
            d.init(self.src / "nested", self.src)
        with self.assertRaises(ValueError):
            d.local(self.job, "../outside")
        with self.assertRaises(ValueError):
            d.job_path(d.SKILLS / "some-skill" / "job")

    def test_collision(self):
        for name in ("A.jpg", "a.png"):
            image(self.src / name, 44)
        with self.assertRaises(ValueError):
            d.init(self.job, self.src)

    def test_changed_task(self):
        self.ready()
        save(self.folder("2") / "task.json", {})
        with self.assertRaises(ValueError):
            d.load_plan(self.job)


    def final_directory(self, *keys):
        self.spec["segments"] = [dict(through="10")]
        self.start()
        folder = self.folder("2") / "最终 成品"
        for k in keys:
            image(folder / (k + ".png"), 157)
        return folder

    def batch(self, **kwargs):
        return d.submit_directory(self.job, self.pages, self.lanes["2"], "最终 成品",
                                  checked=True, **kwargs)

    def test_batch_and_risk_flags(self):
        for n in range(3, 10):
            image(self.src / f"{n}.png", n)
        self.final_directory(*[str(i) for i in range(2, 11)])
        extra = {"3": {"note": "自检通过"}, "4": {"note": "普通对白，沿用原尺寸"},
                 "5": {"stage": "needs_review", "note": "人物轮廓旁有残字"},
                 "6": {"risk": "称谓变化"}, "7": {"rounds": 0, "note": "无需返修"},
                 "8": {"rounds": 2}}
        result = self.batch(exceptions=extra, repaired=["9"])
        self.assertEqual(result["pages"], [str(i) for i in range(2,11)])
        rows = d.collect(self.job, self.pages, self.job / "重点", focus=[])
        self.assertEqual(d.read(self.job / "重点/inspect.json"), ["2","5","6","8","9","10"])
        self.assertEqual([r["snapshot"]["page"] for r in rows if r["verdict"] == "worker_checked"],
                         ["3", "4", "7"])
        self.assertIsNone(rows[8]["snapshot"]["rounds"])
        self.assertTrue(rows[8]["snapshot"]["repaired"])
        self.review()
        self.assertEqual(self.release()["counts"]["repaired"], 2)

    def test_batch_conflict_no_partial_write(self):
        folder = self.final_directory("2", "10")
        image(folder / "10.webp", 99)
        with self.assertRaisesRegex(ValueError, "multiple versions"):
            self.batch()
        self.assertEqual(d.latest(self.job, self.pages), {})

    def test_batch_missing_no_partial_write(self):
        self.final_directory("2")
        with self.assertRaisesRegex(ValueError, "missing 10"):
            self.batch()
        self.assertEqual(d.latest(self.job, self.pages), {})

    def test_batch_unassigned_rejected(self):
        self.final_directory("1", "2", "10")
        with self.assertRaisesRegex(ValueError, "unassigned"):
            self.batch()

    def test_batch_requires_checked_and_rejects_unverified_folder(self):
        self.final_directory("2", "10")
        with self.assertRaisesRegex(ValueError, "self-check"):
            d.submit_directory(self.job, self.pages, self.lanes["2"], "最终 成品")
        for folder in (".", "..", "../scene-02", self.src):
            with self.assertRaises(ValueError):
                d.submit_directory(self.job, self.pages, self.lanes["2"], folder, checked=True)
        for extra in ({"2":{"file":"hidden.png"}}, {"10":{"stage":"needs_review"}},
                      {"2":{"risk":""}}, {"2":{"rounds":0,"repaired":True}},
                      {"2":{"rounds":1,"repaired":False}}, {"1":{}}):
            with self.assertRaises(ValueError):
                self.batch(exceptions=extra)
        with self.assertRaises(ValueError):
            self.batch(repaired=["2"], exceptions={"2":{"rounds":0}})
        with self.assertRaises(ValueError):
            self.batch(repaired=["10"], only=["2"])
        self.assertEqual(d.latest(self.job, self.pages), {})

    def test_batch_resubmits_selected_pages_only(self):
        folder = self.final_directory("2", "10")
        self.batch()
        with self.assertRaisesRegex(ValueError, "Previous handoff"):
            self.batch()
        self.review()
        image(folder / "2.png", 155)
        self.batch(only=["2"])
        index = d.latest(self.job, self.pages)
        self.assertTrue(d.snapshot(self.job, self.pages[1], index)["resubmitted"])
        self.assertNotIn("resubmitted", d.snapshot(self.job, self.pages[2], index))
        with self.assertRaisesRegex(ValueError,"changed after review"):
            self.choose()

    def test_batch_invalid_image(self):
        folder = self.final_directory("2", "10")
        (folder / "10.png").write_bytes(b"corrupt")
        with self.assertRaises(OSError):
            self.batch()
        self.assertFalse(d.latest(self.job, self.pages))

    def test_parallel_handoffs(self):
        self.spec.update(lead="scene-02")
        self.start()
        lead = d.read(self.folder("10") / "task.json")
        other = d.read(self.folder("2") / "task.json")
        self.assertIn("负责本话共享提取", lead["preparation"])
        self.assertIn("勿重复提取", other["preparation"])
        self.assertEqual(other["lead"], self.lanes["10"])
        self.assertIn("并行译写", other["handoff"])
        self.assertEqual(len(other["pages"]), 1)

    def test_timing_does_not_sum_concurrent_work(self):
        import timing_report as tr
        self.ready()
        events = [dict(action="init",start=50,end=51,seconds=1),
                  dict(action="plan",start=54,end=55,seconds=1),
                  dict(action="submit",lane="scene-01",start=65,end=66,seconds=1),
                  dict(action="submit-dir",lane="scene-02",start=70,end=71,seconds=1),
                  dict(action="publish",start=75,end=80,seconds=5,package_seconds=2,verify_seconds=1)]
        (self.job / "timing.jsonl").write_text("".join(json.dumps(e)+"\n" for e in events))
        supplied = {"scene-01":{"translate":11,"total":19}, "scene-02":{"total":20}}
        summary = tr.report(self.job, self.pages, self.choose(), supplied)
        self.assertEqual(summary["wall_seconds"], 30)
        self.assertEqual(summary["lanes"]["scene-01"]["plan_to_last_registration"], 11)
        self.assertEqual(summary["lanes"]["scene-02"]["reported"], {"total":20})
        self.assertEqual(summary["lanes"]["scene-02"]["known_repairs"], 1)
        self.assertEqual(summary["director_reported"], {})
        self.assertEqual(summary["tool_seconds"]["publish_with_verify"], 5)

    def test_invalid_durations(self):
        import timing_report as tr
        path = self.root/"durations.json"
        for data in ({"scene-03":{}}, {"director":{"prepare":-1}},
                     {"scene-01":{"extract":float("nan")}}, {"director":{"review":True}},
                     {"scene-01":{"typo":1}}):
            save(path, data)
            with self.assertRaises(ValueError):
                tr.observations(path, {"scene-01"})


    def test_duplicate_exception_key(self):
        path = self.root / "exceptions.json"
        path.write_text('{"2":{"stage":"needs_review"},"2":{}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            d.read(path)

    def test_status_distinguishes_waiting_from_changed_files(self):
        self.start()
        self.hand("2")
        image(self.folder("2") / "新目录/2最终.png", 240)
        summary = d.status_summary(self.pages, d.collect(self.job, self.pages))
        self.assertEqual(summary["lanes"]["scene-01"]["invalid"], 1)
        self.assertEqual(summary["lanes"]["scene-02"]["waiting"], 1)
        self.assertEqual(summary["attention"], ["2"])

    def test_cli_batch_and_summary(self):
        def run(verb, *args):
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPTS / "director.py",
                                     verb, self.job, *args], check=True, capture_output=True)
            return json.loads(result.stdout.decode("utf-8"))
        for n in range(11, 31):
            image(self.src / f"{n}.png", n)
        spec = self.root / "spec.json"
        save(spec, {"segments": [{"through":"30"}]})
        inventory = run("init", self.src)
        self.assertEqual(inventory["total"], 23)
        self.assertNotIn("original", json.dumps(inventory))
        self.assertEqual(run("plan", spec)["lanes"], {"scene-01":["1","30",23]})
        folder = self.job / "dispatch/scene-01/成品"
        for source in self.src.iterdir():
            image(folder / (source.stem + ".png"), 215)
        exception_file = self.root / "issues.json"
        save(exception_file, {"2":{"risk":"回扣"}})
        result = run("submit-dir", "scene-01", "成品", "--checked", "--exceptions",
                     exception_file, "--repaired", "10")
        self.assertEqual(result["pages"], 23)
        self.assertEqual(run("status")["attention"], ["2", "10"])
        compact = run("review", "view")
        self.assertEqual(compact["inspect"]["count"], 23)
        self.assertEqual(len(d.read(self.job / "view" / "inspect.json")), 23)
        self.assertEqual(run("review", "focused", "--focus")["inspect"], ["1","2","10","30"])

    def test_unknown_repair_count_is_not_zero(self):
        self.final_directory("2", "10")
        self.batch(repaired=["10"])
        self.review()
        results = self.release()
        self.assertEqual(results["counts"], {"preserved":1,"accepted":1,"repaired":1})
        report = d.read(self.out / "发布记录.json")
        self.assertIsNone(report["pages"][1]["rounds"])
        self.assertNotIn("first_pass", report["groups"])

if __name__ == "__main__":
    unittest.main()
