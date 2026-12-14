# Translation contributions — offline review & Core sync workflow

Core (`vibress/vibress`, `packages/i18n`) is the single authoritative owner of runtime dictionaries, locale registries, and governance checks. Vibress Core never fetches translations remotely at runtime, and `vibress/translations` does not distribute runtime language packs.

Reference Core sources:
- [English dictionary](https://github.com/vibress/vibress/blob/main/packages/i18n/src/dictionaries/en.ts)
- [Arabic dictionary](https://github.com/vibress/vibress/blob/main/packages/i18n/src/dictionaries/ar.ts)
- [Locale registry](https://github.com/vibress/vibress/blob/main/packages/i18n/src/registry.ts)
- [Translation governance](https://github.com/vibress/vibress/blob/main/packages/i18n/src/translation-governance.ts)

## 1. Export the canonical English baseline

From a trusted, isolated checkout of the supported Core revision, export the canonical English dictionary (`packages/i18n/src/dictionaries/en.ts`) as JSON using Core's approved tooling, and record:
- the exact 40-character Core Git commit SHA (`CORE_REVISION`)
- the SHA-256 digest of the exported JSON (`APPROVED_BASELINE_SHA256`)

This repository does not parse or execute TypeScript or ship an exporter. Never infer a source revision from a filename.

## 2. Translate & run offline lint

Prepare your target locale JSON proposal with matching flattened keys, nonempty translated strings, and exact placeholders, then validate locally:

```sh
python3 -B scripts/check_translation.py \
  --baseline "$APPROVED_EN_JSON" --candidate "$PROPOSED_JSON" \
  --baseline-sha256 "$APPROVED_BASELINE_SHA256" \
  --source-revision "$CORE_REVISION" --locale ar
python3 -B -m unittest discover -s tests -v
```

`scripts/check_translation.py` enforces:
- **Baseline & revision integrity**: exact 64-hex SHA-256 match against the exported `en` baseline and 40-hex commit SHA format.
- **Missing & extra keys**: compares flattened target keys against canonical `en` (allowing Arabic CLDR plural category siblings when source defines a plural group).
- **Placeholder integrity**: exact token and count preservation across `{name}`, `{{name}}`, `%s`, `%d`, `%(name)s`, `%1$s`, and balanced braces.
- **Arabic pluralization sanity**: verifies all six Arabic CLDR plural forms (`zero`, `one`, `two`, `few`, `many`, `other`) for ICU `{var, plural, ...}` expressions and suffixed plural key groups.
- **RTL & Unicode bidi sanity**: rejects disallowed bidi override characters (`LRO`/`RLO`), unbalanced bidi embeddings/isolates (`LRE`/`RLE`/`PDF`, `LRI`/`RLI`/`FSI`/`PDI`), and untranslated pure-Latin strings in Arabic catalogs (while permitting emails, URLs, and mixed Arabic + brand terms).

## 3. Reviewed-PR sync into Core `packages/i18n`

A passing `check_translation.py` report (`"valid": true`, `"approved": false`) is structural lint only — it never auto-approves or mutates Core dictionaries. To land translations into Vibress:

1. **Draft & lint in `vibress/translations`**: open a PR or attach the validated candidate JSON and lint report with the exact `sourceRevision` and digests.
2. **Linguistic & RTL review**: verify natural phrasing, terminology consistency, Arabic plural/context accuracy, mixed-direction text, and escaping on real UI surfaces.
3. **Sync via reviewed PR into `vibress/vibress`**: apply the reviewed entries into `packages/i18n/src/dictionaries/<locale>.ts` (and `registry.ts` if introducing a new locale) in a pull request against Core.
4. **Core verification gates**: pass Core's `packages/i18n` unit and governance tests (`validateTranslationGovernance`, formatters, RTL/accessibility checks) and required review before merge.

Zero remote runtime fetches are permitted: Core ships all approved dictionaries in-repo and verifies them at build and test time.

[العربية](CONTRIBUTIONS.ar.md)
