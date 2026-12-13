## Summary
<!-- One or two sentences: what this PR does, in terms a user of benchsane would recognise. -->

## Motivation
<!-- The problem, who hits it, and why now. Link the issue: Closes #123 -->

## What changed
<!-- Grouped by area. Name new flags, fields, files and behaviour changes. Call out anything user-visible. -->

## Test evidence
<!-- Each command you ran and its result, e.g. `pytest -q`: 261 passed. Paste only what you ran.
     For statistics changes: the reference or simulation it was checked against.
     For numbers in docs: where they came from (run id, script). -->

## Risk
<!-- What could break, for whom, and why you think it won't. Tier: 1 docs/tests/deps | 2 feature | 3 release/CI/supply chain.
     Does bench.json, the CLI or the Action's interface change? Do any verdicts change? -->

## Follow-ups
<!-- Anything deliberately left out, with the issue or PR that will carry it. "None" is fine. -->

## Checklist
- [ ] CHANGELOG.md updated under Unreleased (user-visible changes)
- [ ] Tests added or updated; no assertion weakened or test skipped
- [ ] Version pins still match (`pytest tests/test_distribution.py`) if the version moved
- [ ] No secrets, no outbound-comms code (guard passes)
- [ ] Small commits, history preserved, commits signed
