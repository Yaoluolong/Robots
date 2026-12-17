"""Build the portable plugin from its runtime allowlist, without local user data."""
import gzip
import json
import tarfile
from io import BytesIO

from configure import FILES, ROOT


def main():
    version = json.loads((ROOT / "package.json").read_bytes())["version"]
    name = f"paseo-robots-{version}"
    archive = ROOT / "dist" / (name + ".tar.gz")
    archive.parent.mkdir(exist_ok=True)
    files = {*FILES, "assets/robots-cover.png", "assets/role-management.zh-CN.png", "assets/team-setup.zh-CN.png", "assets/task-board.zh-CN.png", "OVERVIEW.md", "OVERVIEW.zh-CN.md", "README.md", "README.zh-CN.md", "docs/acceptance.md",
             "tools/patch_composer_picker.py", "tools/patch_native_settings.py", "tools/settings_visibility.cjs", "package.json", "package-lock.json", "tsconfig.json",
             "skills/robots-manager/SKILL.md", "skills/robots-manager/scripts/robots.py"}
    with archive.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as gz:
        with tarfile.open(fileobj=gz, mode="w|") as out:
            for filename in sorted(files):
                content = (ROOT / filename).read_bytes()
                item = tarfile.TarInfo(name + "/" + filename)
                item.size = len(content)
                item.mode = 0o644
                out.addfile(item, BytesIO(content))
    print(archive)


if __name__ == "__main__":
    main()
