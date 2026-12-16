"""Assemble independent wheel sets, prebuilt frontend and application source."""

import hashlib
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
out = root / "release"
out.mkdir(exist_ok=True)
for platform in ("win_amd64", "manylinux"):
    dest = out / ("kolbar-" + platform + "-cp314.zip")
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        assets = root / "frontend/dist/assets"
        guide = (assets / "setup.html").read_text(encoding="utf-8")
        css = (assets / "setup.css").read_text(encoding="utf-8")
        archive.writestr(
            "START-HERE.html",
            guide.replace('<link rel="stylesheet" href="setup.css">', f"<style>{css}</style>"),
        )
        for folder in [
            "backend",
            "contracts",
            "frontend/dist",
            "packaging/wheels",
            "tests",
            "licenses",
            "docs",
        ]:
            for path in sorted((root / folder).rglob("*")):
                if (
                    not path.is_file()
                    or "__pycache__" in path.parts
                ):
                    continue
                if (
                    path.suffix == ".whl"
                    and "none-any" not in path.name
                    and platform not in path.name
                ):
                    continue
                archive.write(path, path.relative_to(root))
        for name in [
            "README.md",
            "requirements.txt",
            "install.py",
            "demo.py",
            "start.cmd" if platform == "win_amd64" else "start.sh",
        ]:
            archive.write(root / name, name)
    with zipfile.ZipFile(dest) as archive:
        assert archive.testzip() is None
        assert len([name for name in archive.namelist() if "rpds_py-" in name]) == 1
    print(hashlib.sha256(dest.read_bytes()).hexdigest(), dest.name)
