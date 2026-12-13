# Stability and versioning

benchsane is built to sit in CI pipelines that people rely on, so what can change, and how, is written down.

## What is public

These follow [Semantic Versioning](https://semver.org/). From 1.0, a breaking change to any of them needs a
new major version. Before 1.0, breaking changes can land in a minor release, and each one is listed under
"Changed" in the CHANGELOG with the migration step.

| Interface | Stable parts |
|---|---|
| CLI | Command names, flag names and their meaning, defaults that change a verdict (`--alpha`, `--min-effect`, levels), exit codes |
| JSON outputs | Every `benchsane.*/vN` schema (`benchsane schema NAME`) |
| GitHub Action | Input and output names, their meaning, and defaults that change a verdict |
| Verdict method | The statistics in [METHODOLOGY.md](METHODOLOGY.md): changing the interval, the test or the correction is a breaking change, even if no field moves |

Not public: Python modules other than a future `benchsane.api`, the text layout of Markdown reports,
the knowledge base's card contents, and anything prefixed `_`.

## JSON schema rules

- A schema id names its major version: `benchsane.bench/v1`.
- Within a major version, fields may be **added**. They are never renamed or removed, never change type, and never change meaning.
- Consumers must ignore fields they don't recognize.
- An enum may gain a value only if consumers can treat the unknown value as "not a pass". For example, a new verdict is never a silent success.
- Breaking changes get `v2`. For at least one minor release, the old version stays available with a flag.
- Schemas marked draft (`benchsane.evidence/v0`) may change in any release until promoted to `v1`.
- The test suite validates real output against every schema on every run.

## Determinism

For the same raw data, seed and design, benchsane produces the same verdicts, and the JSON is identical byte for byte.
`bench.rescore` and `evidence verify --samples` check this from a saved record. Timings themselves vary from
run to run, but that's the variation the method measures, not nondeterminism in benchsane.

## Deprecation

- A CLI flag, Action input or MCP tool argument is deprecated before it's removed. It keeps working and prints a warning naming the replacement for at least one minor release (pre-1.0) or one major release (from 1.0).
- Deprecations are listed under "Deprecated" in CHANGELOG.md, and removals under "Removed", with the version that removes them.
- Exit codes never change meaning. A new failure mode gets a new code.
- The Action's floating tags (`v0`, `v0.3`) only ever move forward within their line. A bad release is fixed by re-pointing them to the previous release (docs/maintainers/RELEASING.md), then shipping a patch.

## Supported environments

- Python 3.10–3.14, Linux (x86-64 and arm64) and macOS. Accusing verdicts on macOS need a passing local calibration (METHODOLOGY.md §6).
- No runtime dependencies beyond the standard library, no network access and no telemetry. That's enforced by `tests/test_offline.py`.
- Pre-1.0, only the latest minor release gets fixes. The 1.0 support window will be stated at release.
