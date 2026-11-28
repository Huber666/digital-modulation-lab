"""从 Git 文件清单与指定本地视频生成课程提交包。"""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "通信原理大作业_光电2401_贺博_提交材料"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    target = ROOT / "dist" / NAME
    target.mkdir(parents=True, exist_ok=True)
    inputs = {
        "实验报告.pdf": ROOT / "docs/数字调制通信系统仿真与分析报告.pdf",
        "实验报告.docx": ROOT / "docs/数字调制通信系统仿真与分析报告.docx",
        "通讯原理大作业视频.mp4": ROOT / "docs/video/成片/通讯原理大作业视频.mp4",
        "提交说明.md": ROOT / "docs/提交说明.md",
    }
    for dest, source in inputs.items():
        if not source.is_file():
            raise FileNotFoundError(source)
        shutil.copy2(source, target / dest)
    names = subprocess.check_output(
        ["git", "ls-files", "-z"], cwd=ROOT
    ).decode("utf-8").split("\0")
    reports = {str(p.relative_to(ROOT)).replace("\\", "/") for p in inputs.values()}
    with zipfile.ZipFile(target / "源代码.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(set(filter(None, names))):
            p = ROOT / name
            if name in reports and name != "docs/提交说明.md":
                continue
            if p.suffix.lower() in {".mp4", ".wav"} or name == "仿真作业.docx":
                raise ValueError(f"不应进入源码清单：{name}")
            if p.is_file():
                archive.write(p, "通信原理仿真实验平台/" + name)
    deliverables = [*inputs, "源代码.zip"]
    manifest = {name: {"bytes": (target/name).stat().st_size,
                        "sha256": sha256(target/name)} for name in deliverables}
    (target / "文件校验.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    outer = target.with_suffix(".zip")
    with zipfile.ZipFile(outer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in [*deliverables, "文件校验.json"]:
            archive.write(target/name, NAME + "/" + name)
    print(json.dumps({"archive": str(outer), "bytes": outer.stat().st_size,
                      "sha256": sha256(outer)}, ensure_ascii=True))


if __name__ == "__main__":
    main()
