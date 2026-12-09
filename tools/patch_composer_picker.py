#!/usr/bin/env python3
"""Install or restore the Robots model picker filter in Paseo Desktop 0.20.3."""
import argparse
import gzip
import json
from pathlib import Path
import plistlib
import re
import subprocess

from patch_native_settings import ROOT, patch_module, replace, sha

VERSION = "0.20.3"
ASSET = "index-55bdf0fbe23edbbdc0dc8b51b9e949b1.js"
BASE_HASH = "f2adff62517a01566f344bf7d87ee633b6ac7d1f6d24a2142f55710ba55eaf0f"
FORMATS = (".js", ".js.gz", ".js.br")
MODULE = 90001


def patch(data):
    if sha(data) != BASE_HASH:
        raise ValueError("Unrecognized Paseo renderer; verify this build before patching")
    source = data.decode()
    if f"}},{MODULE},[" in source:
        raise ValueError("Metro module ID already used")
    source = patch_module(source, 3385, "q=void 0===x?null:x", "robotsProfiles=void 0===x?null:x",
                          also=[("const He=A??Ge;", 'const {providers:He,profiles:q}=robotsSettings.useComposerCatalog(J,A??Ge,robotsProfiles,c,"Codex · Robot");')],
                          module_id=MODULE)
    hooks = (ROOT / "tools/settings_visibility.cjs").read_text()
    module = ('__d(function(g,r,i,a,m,e,d){"use strict";var exports=e;\n' + hooks +
              '\nObject.assign(e,e.createHooks({React:r(d[0]),Query:r(d[1]),Host:r(d[2]),Config:r(d[3])}));'
              '\n},90001,[46,708,448,2953]);\n')
    entry = re.search(r"(?m)^__r\(\d+\);", source)
    if entry is None:
        raise ValueError("Missing Metro entry")
    return (source[:entry.start()] + module + source[entry.start():]).encode()


def brotli(data, compress):
    fn = ("brotliCompressSync(input,{params:{[z.constants.BROTLI_PARAM_QUALITY]:5}})"
          if compress else "brotliDecompressSync(input)")
    code = 'const z=require("node:zlib"),input=require("node:fs").readFileSync(0);process.stdout.write(z.' + fn + ')'
    return subprocess.run(["node", "-e", code], input=data, stdout=subprocess.PIPE, check=True).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "install", "restore", "status"])
    parser.add_argument("--app", type=Path, default=Path("/Applications/Paseo.app"))
    parser.add_argument("--output", type=Path, default=ROOT / "dist/composer-picker-0.20.3")
    args = parser.parse_args()
    contents = args.app.resolve() / "Contents"
    with (contents / "Info.plist").open("rb") as fp:
        if plistlib.load(fp)["CFBundleShortVersionString"] != VERSION:
            raise ValueError("Paseo version changed; revalidate the picker patch")
    assets = contents / "Resources/app-dist"
    if ASSET not in (assets / "index.html").read_text():
        raise ValueError("Paseo is using a different renderer")
    bundle = assets / "_expo/static/js/web" / ASSET
    files = {suffix:bundle.with_suffix(suffix) for suffix in FORMATS}
    output = args.output
    manifest = output / "manifest.json"
    if args.action == "prepare":
        if output.exists():
            raise ValueError("Backup directory already exists; use status or a fresh output path")
        original = {suffix:path.read_bytes() for suffix,path in files.items()}
        patched = patch(original[".js"])
        if gzip.decompress(original[".js.gz"]) != original[".js"] or brotli(original[".js.br"], False) != original[".js"]:
            raise ValueError("Compressed renderer differs from original")
        subprocess.run(["node", "--check"], input=patched, check=True)
        updated = {".js":patched, ".js.gz":gzip.compress(patched, compresslevel=6, mtime=0),
                   ".js.br":brotli(patched, True)}
        output.mkdir(parents=True)
        hashes = {}
        for label, variants in [("original",original),("patched",updated)]:
            for suffix,data in variants.items():
                filename = label + suffix
                (output / filename).write_bytes(data)
                hashes[filename] = sha(data)
        manifest.write_text(json.dumps({"bundle":str(bundle),"hashes":hashes}, indent=2))
        print("prepared", output)
        return
    saved = json.loads(manifest.read_text())
    if saved["bundle"] != str(bundle):
        raise ValueError("Backup belongs to another Paseo installation")
    hashes = saved["hashes"]
    if hashes["original.js"] != BASE_HASH:
        raise ValueError("Original renderer hash differs")
    before = {s:p.read_bytes() for s,p in files.items()}
    pending = {}
    state = {}
    target = "patched" if args.action == "install" else "original"
    for suffix,data in before.items():
        digest = sha(data)
        state[suffix] = next((label for label in ("original","patched") if hashes[label+suffix] == digest), "unknown")
        if args.action != "status" and state[suffix] != target:
            if state[suffix] == "unknown":
                raise ValueError("Paseo renderer changed: " + str(files[suffix]))
            content = (output / (target+suffix)).read_bytes()
            if sha(content) != hashes[target+suffix]:
                raise ValueError("Backup failed integrity check: " + target+suffix)
            pending[suffix] = content
    if args.action == "status":
        print(json.dumps(state))
        return
    written = []
    try:
        for suffix,content in pending.items():
            replace(files[suffix], content)
            written.append(suffix)
    except BaseException:
        for suffix in reversed(written):
            replace(files[suffix], before[suffix])
        raise
    print(target, bundle)


if __name__ == "__main__":
    main()
