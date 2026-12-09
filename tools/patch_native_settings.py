"""Shared guarded Metro patch and atomic file replacement helpers."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parent.parent
MODULE_ID = 90000


def sha(data):
    return hashlib.sha256(data).hexdigest()


def patch_module(source, ident, old, new, *, also=(), module_id=MODULE_ID):
    end_match, = list(re.finditer(r"\}," + str(ident) + r",(\[[\d,]+\])\);", source))
    start = source.rfind("__d(", 0, end_match.start())
    end = end_match.end()
    module = source[start:end]
    deps = json.loads(end_match[1])
    module = module.replace('"use strict";', f'"use strict";var robotsSettings=r(d[{len(deps)}]);', 1)
    for original, replacement in [(old, new), *also]:
        if module.count(original) != 1:
            raise ValueError(f"Unknown Paseo UI module {ident}; refusing to patch")
        module = module.replace(original, replacement)
    module = module[:module.rfind("}," + str(ident) + ",")] + "}," + str(ident) + "," + json.dumps(deps + [module_id], separators=(",", ":")) + ");"
    return source[:start] + module + source[end:]


def replace(path, data):
    original = path.stat()
    mode = original.st_mode & 0o777
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".robots-settings-", delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            temp.chmod(mode)
            os.chown(temp, original.st_uid, original.st_gid)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
