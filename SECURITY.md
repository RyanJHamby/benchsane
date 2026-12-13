# Security policy

## Reporting a vulnerability

Please report privately through GitHub's "Report a vulnerability" (private security advisory) on this repository. Don't open a public issue. Expect an acknowledgement within a week; this is a single-maintainer project, so response times are best-effort.

## What benchsane does and does not do

- Read-only by design: `doctor` and `capture` read system state and never change settings.
- No network calls and no telemetry in the core package.
- `ab` executes the commands you give it, as you. Only pass commands you trust.
- `bench`, `check` and the Action build and run the pull request's own code: that is the measurement. Run them on `pull_request`, never `pull_request_target` or `workflow_run` with the PR's head checked out. Those triggers give fork code the base repository's secrets and a write token. Keep `permissions: contents: read`, and post PR comments from a separate job that doesn't check out PR code. A self-hosted benchmark runner that takes fork PRs runs untrusted code: give it no credentials and reset it between jobs.
- Results can reveal hardware and workload details. See "privacy" in `docs/OUTPUT-FORMATS.md` before sharing them.

## Supply chain

- No runtime dependencies: the core package uses only the Python standard library.
- From 0.2.0, releases are built once in CI from a signed tag. Each wheel and sdist carries a SLSA build provenance attestation and an attested CycloneDX SBOM. Files go to PyPI by Trusted Publishing, so no long-lived upload token exists. Each upload also carries PEP 740 attestations.
- The workflow's third-party actions are pinned to full commit SHAs.

Verify a downloaded file came from this repository's release workflow:

```bash
gh attestation verify benchsane-<version>-py3-none-any.whl --repo RyanJHamby/benchsane
```

For air-gapped installs, download the wheel and verify it on a connected machine, then copy it in. benchsane needs no network access at run time.

## In scope

Anything that makes the tool read more than it documents, write outside its output directory, leak secrets into outputs, execute something the user didn't ask for, or make a pinned install unsafe.

## Supported versions

Only the latest minor release receives fixes while the project is pre-1.0.
