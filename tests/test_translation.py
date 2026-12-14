import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_translation as c


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.source = b'{"site":{"hello":"Hello {name}","count":"{{count}} posts"}}'
        self.pin = hashlib.sha256(self.source).hexdigest()

    def report(self, target, source=None, pin=None, rev="a" * 40, locale="ar"):
        src = source if source is not None else self.source
        digest = pin if pin is not None else hashlib.sha256(src).hexdigest()
        return c.check(src, json.dumps(target, ensure_ascii=False).encode("utf-8"), digest, locale, rev)

    def test_arabic(self):
        r = self.report({"site": {"hello": "مرحبًا {name}", "count": "{{count}} مقالات"}})
        self.assertTrue(r["valid"])
        self.assertFalse(r["approved"])
        self.assertEqual(r["direction"], "rtl")
        self.assertEqual(r["totalKeys"], 2)
        self.assertEqual(r["pluralIssues"], [])
        self.assertEqual(r["rtlIssues"], [])

    def test_missing_and_extra(self):
        r = self.report({"site": {"hello": "مرحبًا {name}", "new": "جديد"}})
        self.assertFalse(r["valid"])
        self.assertEqual(r["missing"], ["site.count"])
        self.assertEqual(r["extra"], ["site.new"])

    def test_variable_mismatch(self):
        r = self.report({"site": {"hello": "مرحبًا {other}", "count": "مقالات"}})
        self.assertFalse(r["valid"])
        self.assertEqual(r["variableMismatch"], ["site.count", "site.hello"])

    def test_placeholder_delimiter_and_count_integrity(self):
        # Changing {{count}} to {count} must fail placeholder integrity.
        r = self.report({"site": {"hello": "مرحبًا {name}", "count": "{count} مقالات"}})
        self.assertFalse(r["valid"])
        self.assertEqual(r["variableMismatch"], ["site.count"])

        # Repeated placeholder counts must match.
        src = json.dumps({"msg": "Compare {a} and {a}"}, ensure_ascii=False).encode("utf-8")
        r_dup = self.report({"msg": "قارن {a}"}, source=src)
        self.assertFalse(r_dup["valid"])
        self.assertEqual(r_dup["variableMismatch"], ["msg"])

        # Unbalanced braces must fail.
        r_unbal = self.report({"site": {"hello": "مرحبًا {name", "count": "{{count}} مقالات"}})
        self.assertFalse(r_unbal["valid"])
        self.assertEqual(r_unbal["variableMismatch"], ["site.hello"])

    def test_printf_placeholders(self):
        src = json.dumps(
            {
                "plain": "Loaded %s of %d items (100%%)",
                "named": "User %(user)s updated %1$s",
            },
            ensure_ascii=False,
        ).encode("utf-8")
        ok = self.report(
            {
                "plain": "تم تحميل %s من %d عنصر (100%%)",
                "named": "قام المستخدم %(user)s بتحديث %1$s",
            },
            source=src,
        )
        self.assertTrue(ok["valid"])

        bad = self.report(
            {
                "plain": "تم تحميل %d من %d عنصر (100%%)",
                "named": "قام المستخدم %(other)s بتحديث %1$s",
            },
            source=src,
        )
        self.assertFalse(bad["valid"])
        self.assertEqual(bad["variableMismatch"], ["named", "plain"])

    def test_arabic_icu_plural_validation(self):
        src = json.dumps(
            {"items": "{count, plural, one {# item} other {# items}}"},
            ensure_ascii=False,
        ).encode("utf-8")
        valid_ar = self.report(
            {
                "items": (
                    "{count, plural, zero {لا توجد عناصر} one {عنصر واحد} "
                    "two {عنصران} few {# عناصر} many {# عنصرًا} other {# عنصر}}"
                )
            },
            source=src,
            locale="ar",
        )
        self.assertTrue(valid_ar["valid"])
        self.assertEqual(valid_ar["pluralIssues"], [])

        incomplete_ar = self.report(
            {"items": "{count, plural, one {عنصر واحد} other {# عناصر}}"},
            source=src,
            locale="ar",
        )
        self.assertFalse(incomplete_ar["valid"])
        self.assertEqual(len(incomplete_ar["pluralIssues"]), 1)
        self.assertIn("zero, two, few, many", incomplete_ar["pluralIssues"][0])

    def test_arabic_suffixed_plural_groups(self):
        src = json.dumps(
            {"posts": {"one": "{count} post", "other": "{count} posts"}},
            ensure_ascii=False,
        ).encode("utf-8")
        valid_ar = self.report(
            {
                "posts": {
                    "zero": "لا توجد مقالات ({count})",
                    "one": "مقال واحد ({count})",
                    "two": "مقالان ({count})",
                    "few": "{count} مقالات",
                    "many": "{count} مقالًا",
                    "other": "{count} مقال",
                }
            },
            source=src,
            locale="ar",
        )
        self.assertTrue(valid_ar["valid"])
        self.assertEqual(valid_ar["extra"], [])
        self.assertEqual(valid_ar["pluralIssues"], [])

        incomplete_ar = self.report(
            {"posts": {"one": "مقال واحد ({count})", "other": "{count} مقالات"}},
            source=src,
            locale="ar",
        )
        self.assertFalse(incomplete_ar["valid"])
        self.assertEqual(len(incomplete_ar["pluralIssues"]), 1)
        self.assertIn("posts.*", incomplete_ar["pluralIssues"][0])

        bad_placeholder = self.report(
            {
                "posts": {
                    "zero": "لا توجد مقالات ({count})",
                    "one": "مقال واحد ({count})",
                    "two": "مقالان ({count})",
                    "few": "مقالات بدون متغير",
                    "many": "{count} مقالًا",
                    "other": "{count} مقال",
                }
            },
            source=src,
            locale="ar",
        )
        self.assertFalse(bad_placeholder["valid"])
        self.assertEqual(bad_placeholder["variableMismatch"], ["posts.few"])

    def test_rtl_directionality_and_bidi_controls(self):
        # Disallowed bidi override (RLO U+202E)
        r_override = self.report({"site": {"hello": "مرحبًا \u202e{name}", "count": "{{count}} مقالات"}})
        self.assertFalse(r_override["valid"])
        self.assertTrue(any("bidi override" in issue for issue in r_override["rtlIssues"]))

        # Unbalanced bidi isolate (RLI U+2067 without PDI U+2069)
        r_unbal = self.report({"site": {"hello": "\u2067مرحبًا {name}", "count": "{{count}} مقالات"}})
        self.assertFalse(r_unbal["valid"])
        self.assertTrue(any("unclosed bidi isolate" in issue for issue in r_unbal["rtlIssues"]))

        # Properly balanced bidi isolate (LRI ... PDI) is accepted
        r_bal = self.report({"site": {"hello": "مرحبًا \u2066{name}\u2069", "count": "{{count}} مقالات"}})
        self.assertTrue(r_bal["valid"])

        # Untranslated English copy in Arabic locale is flagged
        r_untranslated = self.report({"site": {"hello": "Hello {name}", "count": "{{count}} مقالات"}})
        self.assertFalse(r_untranslated["valid"])
        self.assertTrue(any("site.hello" in issue for issue in r_untranslated["rtlIssues"]))

        # Mixed Arabic + brand and email placeholders are allowed (matches Core ar.ts)
        src = json.dumps(
            {
                "ai.button_label": "Vibress AI Assistant",
                "modal.emailPlaceholder": "jamie@example.com",
            },
            ensure_ascii=False,
        ).encode("utf-8")
        r_core_style = self.report(
            {
                "ai.button_label": "المساعد الذكي Vibress",
                "modal.emailPlaceholder": "abdullah@example.com",
            },
            source=src,
            locale="ar",
        )
        self.assertTrue(r_core_style["valid"])

    def test_ltr_locale_direction(self):
        r = self.report({"site": {"hello": "Bonjour {name}", "count": "{{count}} articles"}}, locale="fr")
        self.assertTrue(r["valid"])
        self.assertEqual(r["direction"], "ltr")

    def test_baseline_digest(self):
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.report({}, pin="0" * 64)

    def test_revision(self):
        with self.assertRaisesRegex(ValueError, "revision"):
            self.report({}, rev="main")

    def test_invalid_locale(self):
        with self.assertRaisesRegex(ValueError, "locale"):
            self.report({}, locale="../ar")

    def test_empty_nonstring(self):
        for value in ("", " ", [], None, 1, {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                c.flatten({"key": value})

    def test_flatten_collision(self):
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            c.flatten({"site.hello": "a", "site": {"hello": "b"}})

    def test_duplicate_json(self):
        with self.assertRaises(ValueError):
            c.unique([("a", "x"), ("a", "y")])

    def test_flat_key_compatible(self):
        self.assertTrue(self.report({"site.hello": "{name}", "site.count": "{{count}}"})["valid"])


if __name__ == "__main__":
    unittest.main()
