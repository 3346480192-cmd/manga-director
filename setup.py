"""Install the bundled Manga Director under a user-selected skills root."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parent
NAME = "manga-director"
MANIFEST = "a381506d39f12cb48befdb00db74ae5c048ff3187fccdf3e7d98feb3afde7cb1"
RUNTIME = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest():
    file = BASE / "SHA256SUMS.txt"
    if sha(file) != MANIFEST.lower():
        raise ValueError("文件清单已改变，请重新解压原始 ZIP。")
    return dict((line[66:], line[:64].lower()) for line in file.read_text("ascii").splitlines())


def verify(root, table):
    for name, digest in table.items():
        path = root / name
        if not path.is_file() or sha(path) != digest:
            raise ValueError("文件缺失或与迁移包不同 " + str(path))


def install(skills, check):
    table = manifest()
    payload = BASE / NAME
    verify(payload, table)
    target = skills / NAME
    print(f"Manga Director v1.0.0 / {MANIFEST[:8]}")
    print("目标目录", target, flush=True)
    if os.path.lexists(target):
        try:
            verify(target, table)
        except (OSError, ValueError) as exc:
            raise ValueError("已存在其他版本或同名文件，未覆盖。\n" + str(exc)) from exc
        print(f"[通过] {len(table)} 个文件均一致，无需重复安装。")
    elif check:
        raise ValueError("目标目录中未发现总监，请先安装或检查 skills 目录。")
    else:
        skills.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".md-staging-", dir=skills))
        try:
            for name in table:
                path = stage / name
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(payload / name, path)
            verify(stage, table)
            # On Windows rename refuses to replace a destination created concurrently.
            if os.path.lexists(target):
                raise ValueError("目标已出现，停止安装。")
            stage.rename(target)
        finally:
            if stage.exists():
                print("本次安装未完成，临时副本保留在", stage)
        verify(target, table)
        print(f"[完成] 总监已安装，{len(table)} 个文件均已核验。")
    return target


def python_for_tests():
    attempts = [sys.executable, shutil.which("python.exe"), RUNTIME / "python/python.exe"]
    probe = ("import sys,PIL; from PIL import features; "
             "print(sys.version.split()[0], PIL.__version__); "
             "sys.exit(0 if sys.version_info >= (3,10) and features.check('webp') else 1)")
    for path in dict.fromkeys(str(p) for p in attempts if p):
        if not Path(path).is_file() or "microsoft\\windowsapps" in path.lower():
            continue
        try:
            result = subprocess.run([path, "-B", "-X", "utf8", "-c", probe],
                                    capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            print("[通过] Python / Pillow / WebP", result.stdout.decode("utf-8").strip())
            print("运行总监工具时可用的 Python 路径", path)
            return path
    raise ValueError("安装文件已核验。未找到 Python 3.10+ 和支持 WebP 的 Pillow，详见 README.txt。")


def check_environment(target, browser):
    member = target.parent / "manga-scanlation/SKILL.md"
    if member.is_file():
        print("[提示] 同目录发现组员入口，未运行组员或汉化引擎。")
    else:
        print("[提示] 同目录未发现 manga-scanlation。完整汉化需要另行配置组员和本地引擎。")
    exe = python_for_tests()
    env = os.environ.copy()
    env.pop("DIRECTOR_BROWSER", None)
    node = shutil.which("node.exe") or RUNTIME / "node/bin/node.exe"
    js = ("try {require.resolve('playwright',{paths:[process.argv[1],process.argv[2]]})}"
          "catch(e){process.exit(1)}")
    tooling = Path(node).is_file() and subprocess.run(
        [node, "-e", js, target / "scripts", RUNTIME / "node"], timeout=20
    ).returncode == 0
    if tooling:
        print("[可用] Node.js 与 Playwright。")
    else:
        print("[提示] 未找到 Node.js 或 Playwright，阅读版仍可用本机浏览器核验。")
    if browser:
        if not tooling:
            raise ValueError("所选的浏览器自动检查还缺少依赖。")
        env["DIRECTOR_BROWSER"] = "1"
        env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
    else:
        print("[提示] 常规自检不启动 Edge。")
    print("[自检] 正在用临时合成页测试总监工具。", flush=True)
    with tempfile.TemporaryDirectory(prefix="director-check-") as tmp:
        # Run a clean copy so existing files in the installation cannot shadow imports.
        copy = Path(tmp) / "skills" / NAME
        table = manifest()
        for name in table:
            file = copy / name
            file.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(target / name, file)
        verify(copy, table)
        subprocess.run([exe, "-B", "-X", "utf8", copy / "tests/test_director.py"],
                       cwd=tmp, env=env, check=True)
    print("[通过] 总监工具自检完成。真实汉化及多代理权限请按说明另行确认。")


def main():
    parser = argparse.ArgumentParser(description="Manga Director / Windows")
    parser.add_argument("action", choices=("install", "check"))
    parser.add_argument("--skills-root", type=Path)
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    if args.browser and args.action != "check":
        parser.error("--browser 仅用于 check")
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    skills = args.skills_root or home / "skills"
    if not skills.is_absolute() or str(skills).startswith("\\\\"):
        raise ValueError("请使用本机绝对路径指定 skills 目录。")
    check = args.action == "check"
    target = install(skills, check)
    if check:
        check_environment(target, args.browser)
    else:
        print("请运行 02-Check.cmd，并在 Codex 新会话中确认技能。")
        print("完整汉化另需组员、本地引擎和多代理权限。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print("[未完成]", exc)
        sys.exit(1)
