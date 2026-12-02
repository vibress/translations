# Translation contributions — offline review

Core owns the runtime dictionaries and locale registry. Reference the published [English dictionary](https://github.com/vibress/vibress/blob/v1.1.0/packages/i18n/src/dictionaries/en.ts), [Arabic dictionary](https://github.com/vibress/vibress/blob/v1.1.0/packages/i18n/src/dictionaries/ar.ts), [registry](https://github.com/vibress/vibress/blob/v1.1.0/packages/i18n/src/registry.ts) and [governance implementation](https://github.com/vibress/vibress/blob/v1.1.0/packages/i18n/src/translation-governance.ts).

From a trusted isolated checkout of the supported source, have the owning Core team export the exact English dictionary as JSON using its approved build tooling; retain the Git revision and authenticated digest of that JSON. This repository does not parse or execute TypeScript or supply an official exporter. Do not infer the revision from a filename. Translate the exported dictionary as a separate JSON proposal with exactly the same flattened keys and named variables. Use nonempty strings, preserve meaning, and avoid ambiguous dotted keys. The initial lint uses Core's simple named-variable convention, not a full ICU/plural parser.

```sh
python3 -B scripts/check_translation.py \
  --baseline "$APPROVED_EN_JSON" --candidate "$PROPOSED_JSON" \
  --baseline-sha256 "$APPROVED_BASELINE_SHA256" \
  --source-revision "$CORE_REVISION" --locale ar
python3 -B -m unittest discover -s tests -v
```

The baseline pin must come from the trusted export record. The source revision is a label validated for format, not independently authenticated by this tool. The output binds both file digests to the report and lists missing/extra keys and variable mismatches. It does not publish, import or modify any dictionary. Valid means structural lint only. Human linguistic review, Core's governance tests, Arabic plural/context/formatting checks, fallback, mixed-direction text, RTL layout, keyboard and screen-reader checks remain required. Review placeholders, markup and escaping in the real consuming surfaces. Submit reviewed changes through Core's normal contribution process. No runtime language pack is distributed here.

[العربية](CONTRIBUTIONS.ar.md)
