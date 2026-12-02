"""Offline translation contribution lint; Core owns runtime dictionaries."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

MAX_BYTES = 2 * 1024 * 1024
VARIABLE = re.compile(r"\{([a-zA-Z0-9_]+)\}")
LOCALE = re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")

def require(condition, message):
    if not condition:
        raise ValueError(message)

def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result

def load(path):
    with path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    require(0 < len(data) <= MAX_BYTES, "Dictionary size limit")
    return data

def flatten(data):
    result = {}
    def visit(obj, prefix="", depth=0):
        require(isinstance(obj, dict) and obj and depth <= 32, "Expected nonempty dictionary object")
        for key, value in obj.items():
            require(isinstance(key, str) and key.strip() == key and key and
                    all(ord(x) >= 32 and ord(x) != 127 for x in key), "Invalid dictionary key")
            name = f"{prefix}.{key}" if prefix else key
            require(len(name) <= 512, "Dictionary key too long")
            if isinstance(value, dict):
                visit(value, name, depth + 1)
            else:
                require(isinstance(value, str) and value.strip(), "Expected nonempty translation string")
                require(name not in result, "Ambiguous flattened key")
                result[name] = value
    visit(data)
    return result

def check(source, target, pin, locale, revision):
    require(re.fullmatch(r"[0-9a-f]{64}", pin), "Expected baseline digest")
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Expected exact source revision")
    require(LOCALE.fullmatch(locale) and locale != "en", "Expected target locale")
    require(hashlib.sha256(source).hexdigest() == pin, "Baseline digest mismatch")
    original = flatten(json.loads(source.decode("utf-8"), object_pairs_hook=unique))
    translated = flatten(json.loads(target.decode("utf-8"), object_pairs_hook=unique))
    missing = sorted(original.keys() - translated.keys())
    extra = sorted(translated.keys() - original.keys())
    mismatch = sorted(key for key in original.keys() & translated.keys()
                      if set(VARIABLE.findall(original[key])) != set(VARIABLE.findall(translated[key])))
    return {"locale": locale, "sourceRevision": revision, "baselineSha256": pin,
            "candidateSha256": hashlib.sha256(target).hexdigest(), "totalKeys": len(original),
            "missing": missing, "extra": extra, "variableMismatch": mismatch,
            "valid": not (missing or extra or mismatch), "approved": False}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--baseline-sha256", required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--locale", required=True)
    args = parser.parse_args()
    try:
        report = check(load(args.baseline), load(args.candidate), args.baseline_sha256, args.locale, args.source_revision)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 0 if report["valid"] else 1
    except (ValueError, OSError, RecursionError) as error:
        print(f"Translation check failed: {error}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
