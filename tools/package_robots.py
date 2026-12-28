"""Build and audit a reproducible, allowlisted Robots runtime for distribution."""
import gzip
import hashlib
import json
import os
import re
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

from configure import FILES, ROOT

# Only reviewed public media may bypass the UTF-8 content checks. Inspect
# image text and metadata before pinning a new screenshot or cover.
MEDIA = {
    "assets/robots-cover.png": "9c8cdfd6258576bdb039ae74a99cc5803a37a686fe55e59fa584dd89206e4c30",
    "assets/robots.png": "b250aafd66c9d79b59eb446fe75f2ac58fd5c7c551a09ef4879fc13107e816c7",
    "assets/robots.zh-CN.png": "102a592fad9ead868fa12d68ea1badd747149e4cacb15cdbf78d2db71b643628",
    "assets/role-management.zh-CN.png": "c336a454e9b35b4403a41f4bc2e18d08cec35338752189d44c49a6d7158bcb70",
    "assets/task-board.zh-CN.png": "f40b37bd5837cc83b0a0164eec8e6bb81ec1ba6a6bb4fcbcdd7dbf8de6607c96",
    "assets/team-setup.zh-CN.png": "6e1f3c135f52dea924aed030f83180a226ffd0527cae87fc415721c321d4ffdb",
}

EXTRAS = (
    "OVERVIEW.md", "OVERVIEW.zh-CN.md", "README.md", "README.zh-CN.md", "docs/acceptance.md",
    "package.json", "package-lock.json", "tsconfig.json",
    "tools/patch_composer_picker.py", "tools/patch_native_settings.py", "tools/settings_visibility.cjs",
    "skills/robots-manager/SKILL.md", "skills/robots-manager/scripts/robots.py",
    *(name for name in MEDIA if name not in FILES),
)
FORBIDDEN = re.compile(r"paseo\s+plugin\s+add|npm\s+i", re.I)
# Do not print matching text. The contents could be a local credential.
PRIVATE = re.compile(
    r"/Users/|/home/[^/\s]+/|/private/(?:tmp|var)/|/var/folders/|[A-Z]:[\\/]+Users[\\/]"
    r"|\b(?:(?:10|127)\.\d{1,3}|169\.254|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"
    r"|(?<!\w)(?:f[cd][0-9a-f]{2}|fe[89ab][0-9a-f]):[0-9a-f:]*:[0-9a-f:]+"
    r"|-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"
    r"|(?:github_pat_|gh[pousr]_|sk-(?:proj-)?|xox[baprs]-)[A-Za-z0-9_-]{20,}"
    r"|\bAKIA[A-Z0-9]{16}\b|https?://[^/\s:@]+:[^/\s@]+@"
    r"|(?:authorization|api[_-]?key|access[_-]?token|password)[\"']?\s*[:=]\s*[\"'](?:Bearer )?[\w.+/=-]{16,}[\"']"
    r"|\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I)


def portable_text(name, raw):
    text = raw.decode("utf-8")
    if "\0" in text or PRIVATE.search(text) or str(Path.home()) + "/" in text:
        raise ValueError(f"private path, identifier, credential or binary data in {name}")
    if name.startswith("OVERVIEW") and (not re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()
                                         or FORBIDDEN.search(text)):
        raise ValueError(f"empty listing or installation command in {name}")
    return text


def check_content(name, raw):
    if name in MEDIA:
        if not raw.startswith(b"\x89PNG\r\n\x1a\n") or hashlib.sha256(raw).hexdigest() != MEDIA[name]:
            raise ValueError(f"unreviewed image in {name}")
        return
    portable_text(name, raw)


def inputs(root):
    files = {}
    for name in sorted({*FILES, *EXTRAS}):
        path = root / name
        if Path(name).is_absolute() or ".." in Path(name).parts or path.resolve() != path or not path.is_file():
            raise ValueError(f"missing file or non-canonical path in package: {name}")
        raw = path.read_bytes()
        check_content(name, raw)
        files[name] = raw
    package, lock = [json.loads(files[k]) for k in ("package.json", "package-lock.json")]
    version = package["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or any(
            meta[k] != package[k] for meta in (lock, lock["packages"][""]) for k in ("name", "version")):
        raise ValueError("invalid version or mismatching package metadata")
    manifest = json.loads(files["paseo-plugin.json"])
    if manifest["id"] != "codex-role-allowlist" or not all(
            x["description"].strip() for x in (manifest, manifest["translations"]["zh-CN"])):
        raise ValueError("incomplete manifest metadata")
    for item in (manifest, manifest["translations"]["zh-CN"]):
        if not item.get("media") or not set(item["media"]).issubset(MEDIA.keys() & set(FILES)):
            raise ValueError("missing reviewed runtime media")
    return f"paseo-robots-{version}", files


def build(name, files):
    stream = BytesIO()
    with gzip.GzipFile(fileobj=stream, mode="wb", mtime=0, filename="") as gz:
        with tarfile.open(fileobj=gz, mode="w|", format=tarfile.USTAR_FORMAT) as out:
            for filename, content in sorted(files.items()):
                item = tarfile.TarInfo(name + "/" + filename)
                item.size = len(content)
                item.mode = 0o644
                out.addfile(item, BytesIO(content))
    return stream.getvalue()


def verify(data, name, files):
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        if archive.getnames() != [name + "/" + path for path in sorted(files)]:
            raise ValueError("unexpected archive layout")
        for item in archive:
            if (not item.isfile() or item.mode != 0o644 or item.uid or item.gid or item.uname or item.gname
                    or item.mtime or item.pax_headers or item.linkname):
                raise ValueError(f"nonportable archive metadata in {item.name}")
            filename = item.name[len(name) + 1:]
            raw = archive.extractfile(item).read()
            if raw != files[filename]:
                raise ValueError(f"archive content mismatch in {filename}")
            check_content(filename, raw)


def publish_local(path, data):
    if path.is_symlink():
        raise ValueError(f"refusing to replace a symlink: {path.name}")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        stage = Path(output.name)
        try:
            output.write(data)
            output.flush()
            os.fchmod(output.fileno(), 0o644)
            os.fsync(output.fileno())
            os.replace(stage, path)
        finally:
            stage.unlink(missing_ok=True)


def main():
    name, files = inputs(ROOT)
    data = build(name, files)
    verify(data, name, files)
    if data != build(name, files):
        raise ValueError("archive is not reproducible")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    if dist.resolve() != dist:
        raise ValueError("invalid archive directory")
    archive = dist / (name + ".tar.gz")
    release = {archive.name: data, "README.md": files["README.md"], "README.zh-CN.md": files["README.zh-CN.md"],
               "robots-cover.png": files["assets/robots-cover.png"]}
    sums = [f"{hashlib.sha256(content).hexdigest()}  {filename}\n" for filename, content in release.items()]
    # Stage the same four public assets named in SHA256SUMS so the manifest
    # is directly verifiable both in dist/ and after a release download.
    for filename, content in release.items():
        publish_local(dist / filename, content)
    publish_local(dist / (archive.name + ".sha256"), sums[0].encode())
    publish_local(dist / "SHA256SUMS", "".join(sums).encode())
    print(archive)
    print(f"Verified {len(files)} files, {len(data)} bytes, identical rebuild and bilingual listings")
    print("".join(sums).rstrip())


if __name__ == "__main__":
    main()
