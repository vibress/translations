"""Offline translation contribution lint; Core owns runtime dictionaries."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

MAX_BYTES = 2 * 1024 * 1024
LOCALE = re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")

# Match escaped %%, double-brace {{var}}, single-brace {var}, or printf placeholders (%s, %(name)s, %1$s).
PLACEHOLDER_RE = re.compile(
    r"%%"
    r"|(?P<double>\{\{[a-zA-Z0-9_.]+\}\})"
    r"|(?<!\{)(?P<single>\{[a-zA-Z0-9_.]+\})(?!\})"
    r"|(?P<printf>%(?:\([a-zA-Z0-9_]+\)|[1-9]\d*\$)?[sdifuxX])"
)

ICU_PLURAL_HEADER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\s*,\s*plural\s*,")
ICU_PLURAL_CATEGORY_RE = re.compile(r"(?:^|[\s}])(zero|one|two|few|many|other|=\d+)\s*\{")
PLURAL_SUFFIX_RE = re.compile(r"^(.+?)([._])(zero|one|two|few|many|other)$")

ARABIC_PLURAL_CATEGORIES = ("zero", "one", "two", "few", "many", "other")
RTL_BASE_LOCALES = frozenset({"ar", "fa", "he", "ur"})

ARABIC_SCRIPT_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
LATIN_LETTER_RE = re.compile(r"[A-Za-z]")
EMAIL_OR_URL_RE = re.compile(r"https?://\S+|\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

BIDI_OVERRIDES = frozenset({"\u202d", "\u202e"})  # LRO, RLO
BIDI_EMBED_OPEN = frozenset({"\u202a", "\u202b"})  # LRE, RLE
BIDI_EMBED_CLOSE = "\u202c"  # PDF
BIDI_ISOLATE_OPEN = frozenset({"\u2066", "\u2067", "\u2068"})  # LRI, RLI, FSI
BIDI_ISOLATE_CLOSE = "\u2069"  # PDI


def require(condition, message):
    if not condition:
        raise ValueError(message)


def is_rtl_locale(locale):
    return locale.split("-", 1)[0] in RTL_BASE_LOCALES


def is_arabic_locale(locale):
    return locale == "ar" or locale.startswith("ar-")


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
            require(
                isinstance(key, str)
                and key.strip() == key
                and key
                and all(ord(x) >= 32 and ord(x) != 127 for x in key),
                "Invalid dictionary key",
            )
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


def has_balanced_braces(text):
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def extract_placeholders(text):
    tokens = []
    for match in PLACEHOLDER_RE.finditer(text):
        token = match.group("double") or match.group("single") or match.group("printf")
        if token is not None:
            tokens.append(token)
    return Counter(tokens)


def extract_icu_plural_info(text):
    match = ICU_PLURAL_HEADER_RE.search(text)
    if not match:
        return None
    var_name = match.group(1)
    categories = set(ICU_PLURAL_CATEGORY_RE.findall(text[match.end():]))
    return var_name, categories


def check_bidi_controls(text):
    issues = []
    if any(ch in BIDI_OVERRIDES for ch in text):
        issues.append("disallowed bidi override control character (LRO/RLO)")
    embed_depth = 0
    isolate_depth = 0
    for ch in text:
        if ch in BIDI_EMBED_OPEN:
            embed_depth += 1
        elif ch == BIDI_EMBED_CLOSE:
            embed_depth -= 1
            if embed_depth < 0:
                issues.append("unbalanced bidi embedding control (PDF)")
                break
        elif ch in BIDI_ISOLATE_OPEN:
            isolate_depth += 1
        elif ch == BIDI_ISOLATE_CLOSE:
            isolate_depth -= 1
            if isolate_depth < 0:
                issues.append("unbalanced bidi isolate control (PDI)")
                break
    if embed_depth > 0:
        issues.append("unclosed bidi embedding control (LRE/RLE)")
    if isolate_depth > 0:
        issues.append("unclosed bidi isolate control (LRI/RLI/FSI)")
    return issues


def check_rtl_sanity(key, source_val, target_val, locale):
    issues = []
    for bidi_issue in check_bidi_controls(target_val):
        issues.append(f"{key}: {bidi_issue}")
    if is_arabic_locale(locale):
        stripped = PLACEHOLDER_RE.sub("", target_val)
        stripped = EMAIL_OR_URL_RE.sub("", stripped)
        # Flag strings that contain Latin text but zero Arabic script characters
        # when the source itself has translatable prose.
        source_stripped = EMAIL_OR_URL_RE.sub("", PLACEHOLDER_RE.sub("", source_val))
        if LATIN_LETTER_RE.search(source_stripped) and LATIN_LETTER_RE.search(stripped) and not ARABIC_SCRIPT_RE.search(stripped):
            issues.append(f"{key}: expected Arabic script text for RTL locale '{locale}' (found untranslated Latin text)")
    return issues


def detect_plural_groups(keys):
    groups = {}
    for key in keys:
        match = PLURAL_SUFFIX_RE.match(key)
        if match:
            base, sep, category = match.groups()
            groups.setdefault((base, sep), set()).add(category)
    return {group_id: cats for group_id, cats in groups.items() if "other" in cats and len(cats) >= 2}


def check(source, target, pin, locale, revision):
    require(re.fullmatch(r"[0-9a-f]{64}", pin), "Expected baseline digest")
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Expected exact source revision")
    require(LOCALE.fullmatch(locale) and locale != "en", "Expected target locale")
    require(hashlib.sha256(source).hexdigest() == pin, "Baseline digest mismatch")

    original = flatten(json.loads(source.decode("utf-8"), object_pairs_hook=unique))
    translated = flatten(json.loads(target.decode("utf-8"), object_pairs_hook=unique))

    source_plural_groups = detect_plural_groups(original.keys())
    allowed_arabic_plural_keys = set()
    if is_arabic_locale(locale):
        for base, sep in source_plural_groups:
            for category in ARABIC_PLURAL_CATEGORIES:
                allowed_arabic_plural_keys.add(f"{base}{sep}{category}")

    missing = sorted(original.keys() - translated.keys())
    extra = sorted(translated.keys() - original.keys() - allowed_arabic_plural_keys)

    mismatch = []
    plural_issues = []
    rtl_issues = []

    for key in sorted(original.keys() & translated.keys()):
        src_val = original[key]
        tgt_val = translated[key]

        if not has_balanced_braces(tgt_val):
            mismatch.append(key)
            continue

        src_icu = extract_icu_plural_info(src_val)
        tgt_icu = extract_icu_plural_info(tgt_val)

        if src_icu or tgt_icu:
            if not (src_icu and tgt_icu) or src_icu[0] != tgt_icu[0]:
                plural_issues.append(f"{key}: ICU plural variable mismatch")
            elif is_arabic_locale(locale):
                missing_forms = [c for c in ARABIC_PLURAL_CATEGORIES if c not in tgt_icu[1]]
                if missing_forms:
                    plural_issues.append(
                        f"{key}: missing Arabic CLDR plural forms ({', '.join(missing_forms)})"
                    )
        else:
            if extract_placeholders(src_val) != extract_placeholders(tgt_val):
                mismatch.append(key)

        rtl_issues.extend(check_rtl_sanity(key, src_val, tgt_val, locale))

    if is_arabic_locale(locale):
        for (base, sep) in sorted(source_plural_groups):
            missing_forms = [
                cat for cat in ARABIC_PLURAL_CATEGORIES if f"{base}{sep}{cat}" not in translated
            ]
            if missing_forms:
                plural_issues.append(
                    f"{base}{sep}*: missing Arabic CLDR plural keys ({', '.join(missing_forms)})"
                )
            # Validate placeholders & RTL sanity on Arabic-only plural forms (zero, two, few, many)
            reference_key = f"{base}{sep}other"
            if reference_key in original:
                ref_placeholders = extract_placeholders(original[reference_key])
                for cat in ARABIC_PLURAL_CATEGORIES:
                    cat_key = f"{base}{sep}{cat}"
                    if cat_key in translated and cat_key not in original:
                        if not has_balanced_braces(translated[cat_key]) or extract_placeholders(translated[cat_key]) != ref_placeholders:
                            mismatch.append(cat_key)
                        rtl_issues.extend(check_rtl_sanity(cat_key, original[reference_key], translated[cat_key], locale))

    mismatch = sorted(set(mismatch))
    plural_issues = sorted(set(plural_issues))
    rtl_issues = sorted(set(rtl_issues))

    return {
        "locale": locale,
        "direction": "rtl" if is_rtl_locale(locale) else "ltr",
        "sourceRevision": revision,
        "baselineSha256": pin,
        "candidateSha256": hashlib.sha256(target).hexdigest(),
        "totalKeys": len(original),
        "missing": missing,
        "extra": extra,
        "variableMismatch": mismatch,
        "pluralIssues": plural_issues,
        "rtlIssues": rtl_issues,
        "valid": not (missing or extra or mismatch or plural_issues or rtl_issues),
        "approved": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--baseline-sha256", required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--locale", required=True)
    args = parser.parse_args()
    try:
        report = check(
            load(args.baseline),
            load(args.candidate),
            args.baseline_sha256,
            args.locale,
            args.source_revision,
        )
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 0 if report["valid"] else 1
    except (ValueError, OSError, RecursionError) as error:
        print(f"Translation check failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
