sev-certify versions two things separately: **certification levels**, which define what a certificate proves, and **project releases**, which define the implementation that runs the tests and the dependencies and platforms it supports. This page describes both tracks, what bumps each one, and how they are tagged and released.

To add a test, follow [How to create new tests](how-to-create-new-tests.md). The levels that exist today are listed in [Certification Level Definitions](certifications.md#certification-level-definitions).

## Contents

- [Why two tracks](#why-two-tracks)
- [The two tracks](#the-two-tracks)
  - [How vs. what](#how-vs-what)
  - [Which track owns what](#which-track-owns-what)
- [Certification versions](#certification-versions)
  - [Scheme](#scheme)
  - [What bumps the certification version](#what-bumps-the-certification-version)
  - [Test versions (V2)](#test-versions-v2)
  - [Defect fixes and errata](#defect-fixes-and-errata)
- [Project release versions](#project-release-versions)
  - [Scheme](#project-release-scheme)
  - [What bumps the project version](#what-bumps-the-project-version)
- [Deciding which track a change belongs to](#deciding-which-track-a-change-belongs-to)
- [Worked examples](#worked-examples)
- [Tags, releases, and milestones](#tags-releases-and-milestones)
- [Release notes template](#release-notes-template)
- [Compatibility matrix](#compatibility-matrix)
- [Adopting this scheme](#adopting-this-scheme)
- [Open questions](#open-questions)

# Why two tracks

There are two kinds of change in this repository:

- **Infrastructure and compatibility** — Beacon, Dispatch, the `sev_verify` harness, the host and guest images, and support for firmware versions, kernels, VirTEE tools (`snphost`, `snpguest`), and processor generations.
- **Certification coverage** — which features are tested, what behavior the tests validate, and what counts as a pass or a fail.

Until now both were versioned as one: the only published release is tagged `v3.0.0-1`, the same as the certification level it shipped. That makes it impossible to ship an infrastructure fix without implying that what is certified has changed.

Example: `snpguest` v0.11.0 ([virtee/snpguest#145](https://github.com/virtee/snpguest/pull/145)) changed `snpguest generate id-block --family-id/--image-id` from 16 ASCII characters to 32 hex characters. ID block generation in `sev_verify/cvm_props.py` broke, so `id-block-test` and `key-derivation` failed, and `versions.env` had to hold `snpguest` at v0.10.0. Updating the harness to pass hex IDs changes *how* the test builds the ID block. It does not change the feature tested or the expected behavior. That is a project release, and certification level `3.0.0-1` stays the same.

Moving tests off CLI output and onto stable interfaces (as `sev_verify/attestation_report.py` already does for `snpguest display report`) will reduce this kind of breakage, but compatibility changes still have to be managed today.

# The two tracks

| | Certification version | Project release version |
|---|---|---|
| Answers | What does a certificate prove? | Which implementation, dependencies and platforms produced it? |
| Format | `G.g.F-N`, e.g. `3.0.0-1` | `vMAJOR.MINOR.PATCH`, e.g. `v1.2.0` |
| Defined by | Released entries in `sev_verify/cert_tests/<gen>/manifest.toml`, the pass/fail criteria of those tests, and the requirements in [certifications.md](certifications.md) and [features/](features/) | Everything else: the harness, `images/`, `modules/`, `versions.env`, workflows |
| Git tag | `cert-3.0.0-1` | `v1.2.0` |
| Artifacts | None (a definition) | GitHub release with host and guest images |

The two are related but independent:

- A project release **implements** one or more certification levels.
- A certification level is **implemented by** one or more project releases, possibly with different platform support.

Example: certification level `3.0.0-0` includes `attestation-test`. Project release v1 supports processors through Turin. Project release v2 adds Venice. The attestation test implementation may need updating to run on Venice, but if it still validates the same behavior against the same requirements, the level stays `3.0.0-0`. Both releases implement `3.0.0-0` with different platform support.

Each project release documents both its supported platforms and dependencies and the certification levels it implements (see the [release notes template](#release-notes-template)). Infrastructure can then evolve without redefining certification every time a dependency or platform changes.

## How vs. what

> **A change to HOW a test runs is a project change. A change to WHAT a test proves is a certification change.**

- *How*: the commands a step runs, tool invocations and their argument formats, parsing, `VMProfile` launch parameters, timeouts, harness code, platform detection.
- *What*: the requirement the test checks, its assertions, its `expected_result` values, which steps are `required` versus `info`, and which tests belong to a level.

If a test's requirements or pass/fail criteria change, that is a certification change. Prefer introducing a V2 of the test over silently changing the existing definition (see [Test versions](#test-versions-v2)). Fixing a genuine defect in the original test is handled explicitly (see [Defect fixes and errata](#defect-fixes-and-errata)).

## Which track owns what

| Component | Where | Track |
|---|---|---|
| Level assignments, `max_certification_level` | `sev_verify/cert_tests/<gen>/manifest.toml` | Certification |
| Assertions, `expected_result`, step `type` of released tests | test modules under `sev_verify/cert_tests/<gen>/<level>/` | Certification |
| Level and feature requirements | [certifications.md](certifications.md), [features/](features/) | Certification |
| Commands, tool calls, parsing, `VMProfile`, timeouts inside a test | test modules | Project |
| Prerequisites (`snp_ok`) | `sev_verify/cert_tests/common/` | Project. They gate every level but certify nothing. |
| Harness (`runner`, `cli`, `vm_profile`, `guest_vsock`, `cvm_props`, `attestation_report`, `output`) | `sev_verify/` | Project |
| Host and guest images, systemd test pipeline | `images/`, `modules/` | Project |
| Pinned tools: `snphost`, `snpguest`, `beacon`, `dispatch` | [`versions.env`](../versions.env) | Project |
| QEMU, OVMF, kernel | distro packages in each `images/*/mkosi.conf` (not pinned). Versions are recorded in each certificate's Environment section. | Project |
| Processor generation support | `SUPPORTED_GENERATIONS` in `sev_verify/attestation_report.py`, `get_processor_model.py`, `processorNativeLevel` in `.github/workflows/update-certification-matrix.yml` | Project |
| SEV firmware support | Firmware ships with the platform, not the project. Handling of report versions and new firmware fields lives in the harness. | Project |
| Beacon, Dispatch | separate repositories ([AMDEPYC/beacon](https://github.com/AMDEPYC/beacon), [AMDEPYC/dispatch](https://github.com/AMDEPYC/dispatch)) with their own releases, pinned here | Project, through the pin |
| Certification matrix, certificate issues | `README.md`, [certifications.md](certifications.md), GitHub issues | Neither (results data) |

# Certification versions

## Scheme

Certification levels are written `G.g.F-N` (for example `3.0.0-1`). The meaning below is inferred from the manifests, [certifications.md](certifications.md), and the repository milestones. Maintainers should confirm it (see [Open questions](#open-questions)).

| Part | Meaning | Evidence |
|---|---|---|
| `G.g` | **Certificate generation**: the minimum AMD EPYC generation that supports the features (3.0 Milan, 3.1 Genoa, 4.0 Sorano, 4.1 Turin, 5.0 Venice) | manifest `version`, the `c3_0`…`c5_0` folders ([organization table](sev-verify.md#organization)) |
| `F` | **Feature release** within the generation: a planned batch of certification items | milestones such as `v3.1.0-0` (25Q4), `v3.1.1-0` (26Q1), `v3.1.2-0` (26Q2) |
| `N` | **Iteration** within that feature release. `-0` is the base, and each later iteration adds tests. | `3.0.0-0` = attestation. `3.0.0-1` adds key derivation, snphost config & commit, and ID block. |

The harness already enforces two rules:

- **Levels are cumulative.** A level is achieved only if every earlier level in the manifest also ran and passed (`_highest_certified_level` in `sev_verify/cli.py`).
- **Only released levels count.** `max_certification_level` in the manifest caps the achievable level, so tests can be developed at a higher level without affecting certificates.

**Policy:** a level is **released** when `max_certification_level` is raised to include it and the commit is tagged `cert-G.g.F-N`. A released level's test set and pass/fail criteria are frozen.

## What bumps the certification version

A certification change never edits a released level. It lands in a **new, unreleased level**: usually the next `-N`. It goes into the next `F` when maintainers open a new feature release, or into a new generation manifest for features native to a newer processor.

Changes that require a new level:

- **A new test.** Add it at the newest unreleased level, never an older one (this rule is already in [How to create new tests](how-to-create-new-tests.md#add-a-test)).
- **New assertions in an existing test** (expanded coverage). Add a V2 of the test or a new test at the new level.
- **Tightened or changed pass/fail criteria.** This includes a different `expected_result`, an `info` step becoming `required`, or a stricter comparison. Add a V2 at the new level.
- **Changed requirements** in [certifications.md](certifications.md) or a feature page for a released level. Add a V2 at the new level.
- **Removing or loosening a requirement.** Released levels cannot drop a test. See [Open questions](#open-questions).

Changes that release a level:

- **Raising `max_certification_level`.** This publishes the level. Tag it `cert-G.g.F-N`, and ship it in a project release (MINOR).

Changes that never bump the certification version: anything on the *how* side, such as tool argument formats, harness refactors, new platform or dependency support, timeouts, and logging.

## Test versions (V2)

When a released test's requirements or criteria must change, add a new version alongside it:

- Name it `<test>-v2` in the manifest (for example `id-block-test-v2`) and create the module as `<test>_v2.py` in the new level's folder.
- Write the `description` so it states what V2 proves that V1 does not.
- Leave V1 and its level untouched. Because levels are cumulative, V1 keeps running in every run that reaches V2's level, so it must stay working. Infrastructure fixes to V1 are project changes as usual.
- Move logic that V1 and V2 share to `sev_verify/cert_tests/common/`.

## Defect fixes and errata

A defect is a test that does not check what its level's documented requirement says. Fix defects explicitly, never as a silent edit.

- **False failure** (the test rejects platforms that meet the requirement, e.g. a wrong expected string or a timeout too short for large hosts): fix it in place. It is a project PATCH and the level is unchanged. Previously failed OSes can simply re-run. Mention it in the release notes.
- **False pass** (the test accepts behavior the requirement says to reject, e.g. a comparison that never ran): fix it in place so the level means what it claims, and **record an erratum**:
  - Add an *Errata* entry under the level in [certifications.md](certifications.md). Include the date, a description, the project release containing the fix, and which earlier releases were affected.
  - List the erratum in the project release notes.
  - Mark certificates for that level produced by affected releases for re-run, for example with a `cert-erratum` label on their issues.

If the "fix" really adopts a new or stricter reading of an ambiguous requirement, it is a requirement change, so add a V2. When in doubt, choose V2.

# Project release versions

<a id="project-release-scheme"></a>
## Scheme

Project releases use [Semantic Versioning](https://semver.org/): `vMAJOR.MINOR.PATCH`, starting at `v1.0.0`.

Why semver:

- Release consumers have to know whether they can upgrade without changing their setup. Consumers are operators running Dispatch with the host images, users running `sev_verify` standalone, and automation that reads result JSON and certificate issues (`beacon-report.sh`, `update-certification-matrix.yml`). Semver says exactly that.
- Project numbers must not look like certification levels. `v1.x` cannot be mistaken for level `3.0.0-1`, whereas `v3.x` could be.
- Pre-releases for hardware validation use `vX.Y.Z-rc.N`. The rolling `devel` pre-release built from `main` stays as it is.

The `sev-verify` package version in `pyproject.toml` (currently `0.1.0`) should match the project release version, since the harness ships as part of the project rather than separately.

A project release's **supported dependencies** are the versions pinned in `versions.env` plus the distro packages in its images. Other versions passed with `--snphost-path`, `--snpguest-path`, `--qemu-binary` or `--ovmf` are best effort.

## What bumps the project version

If a release contains several changes, the highest bump wins.

**MAJOR** (an operator has to change something, or something that worked stops working):

- Dropping a processor generation, OS image, firmware version, or certification level that a previous release supported.
- Incompatible changes to the `sev_verify` CLI (removed or renamed flags, changed defaults that change behavior).
- Incompatible changes to the result format (the JSON `schema_version` major), or to the issue titles, labels, or milestones that automation relies on.
- Incompatible changes to the test-authoring API (`Step`, `StepContext`, `VMProfile`, manifest fields) that break existing test modules.
- A `DISPATCH_TAG` or `BEACON_TAG` bump that no longer works with the previously pinned Dispatch.

**MINOR** (new support or capability, backward compatible):

- Adding a processor generation (e.g. Venice), an OS image, or support for a firmware version.
- Bumping a pinned tool in `versions.env` (`SNPHOST_TAG`, `SNPGUEST_TAG`, `BEACON_TAG`, compatible `DISPATCH_TAG`), including any harness changes needed to keep tests working with it.
- Supporting new firmware or request fields so that existing tests run on new platforms.
- Implementing a newly released certification level (raising `max_certification_level`).
- New harness features: new CLI flags, step kinds, or `VMProfile` fields, and additive result fields (`schema_version` minor).

**PATCH** (fixes only, with no new support and no interface change):

- Bug fixes in the harness, images, modules or workflows.
- False-failure and false-pass test defect fixes (a false pass also needs an [erratum](#defect-fixes-and-errata)).
- Upstream patch-level pin bumps (e.g. `v0.9.0` to `v0.9.1`) with no harness changes.
- Rebuilding images to pick up distro package updates (kernel, QEMU, OVMF, security fixes). **Never replace the assets of a published release.** The build workflow deletes and recreates a release when its tag is pushed again, so cut a new PATCH instead.

**No release needed**:

- Documentation-only changes (the build workflow already ignores `docs/**` and `**.md` on push).
- Certification matrix and certificate issue updates.
- CI changes that do not affect the images or the harness (e.g. lint).
- Tests added at unreleased levels above `max_certification_level`. They ship with the next release but do not need one.

# Deciding which track a change belongs to

```mermaid
flowchart TD
    A[Change] --> B{Does it change WHAT a released-level test proves?<br/>requirements, assertions, expected_result,<br/>required vs info, tests in a level}
    B -- No --> P{Project impact}
    B -- Yes --> C{Was the test failing to match its<br/>documented requirement?}
    C -- Yes --> D{False pass?}
    D -- No --> P1[Fix in place<br/>project PATCH]
    D -- Yes --> E[Fix in place + erratum<br/>re-run affected certificates<br/>project PATCH]
    C -- No --> F[New test or test V2<br/>at a new unreleased level]
    F --> G[Raise max_certification_level, tag cert-G.g.F-N<br/>project MINOR]
    P --> H{Breaks an operator, CLI,<br/>result format, or drops support?}
    H -- Yes --> MAJ[MAJOR]
    H -- No --> I{Adds platform, firmware, OS,<br/>dependency bump or feature?}
    I -- Yes --> MIN[MINOR]
    I -- No --> J{Changes shipped images or harness?}
    J -- Yes --> PAT[PATCH]
    J -- No --> NONE[No release]
```

Checklist for a PR description:

- [ ] **Does this change what any released-level test proves?** If yes: new level or V2, or a defect fix with an erratum if it is a false pass.
- [ ] **Does a test in a released level still check the same requirement with the same pass/fail criteria?** If yes, the change is infrastructure only.
- [ ] **Does it change `versions.env`, an image, platform detection, or firmware handling?** Note the project bump (MINOR or PATCH).
- [ ] **Does it remove support, or change the CLI, result format, or Dispatch/Beacon compatibility?** Then it is MAJOR.
- [ ] State both impacts in the PR, e.g. `Certification: none` / `Project: minor`.

# Worked examples

| Change | Certification | Project | Why |
|---|---|---|---|
| `snpguest` v0.11.0 changes `generate id-block` IDs from ASCII to hex; `cvm_props.py` passes hex and `SNPGUEST_TAG` is bumped | none (`3.0.0-1` unchanged) | MINOR | Same ID block fields checked, same rejections expected. Only the tool invocation changed. |
| Add Venice (EPYC 9006) support so the existing 3.0 tests run there (`SUPPORTED_GENERATIONS`, `get_processor_model.py`, matrix mapping, attestation test tweaks) | none | MINOR | Same behavior validated on a new platform. Venice-native features would be new 5.0 levels. |
| Key derivation: send the new request fields that Venice or firmware 1.59 expects, so `key-derivation` keeps working | none | MINOR | Still validates the same derived-key behavior. |
| Key derivation: add assertions that the new fields actually change or bind the derived key | new level (`key-derivation-v2` or a new test) | MINOR when the level is released | Expands what is certified. |
| Bump `SNPHOST_TAG` `v0.9.0` → `v0.10.0`, no test changes | none | MINOR (PATCH if upstream patch release) | Changes the supported dependency set. |
| Bump `DISPATCH_TAG` to a release that older images or Dispatch cannot work with | none | MAJOR | Operators must change their Dispatch setup. |
| Add a new test (e.g. memory hotplug for `3.1.1-0`) | new level | MINOR when released | New coverage. |
| Tighten criteria: `id-block-test` must also reject an additional malformed ID block | new level with `id-block-test-v2` | MINOR when released | Changes what passing proves. |
| Defect, false failure: a step times out on large hosts | none | PATCH | Requirement unchanged. Affected OSes re-run. |
| Defect, false pass: a handler compared the wrong report field, so mismatches passed | none, but an erratum on the level | PATCH | The level now means what it always claimed. Affected certificates are re-run. |
| Add host and guest images for a new OS release | none | MINOR | New supported OS. |
| Drop an OS image or a processor generation | none | MAJOR | Removes support. |
| Add `project_version` to the result JSON | none | MINOR | Additive result field. |
| Fix a typo in a feature page | none | none | Documentation only. |

# Tags, releases, and milestones

| What | Name | Created by | Notes |
|---|---|---|---|
| Project release | tag `vX.Y.Z`, GitHub release "SEV Certify vX.Y.Z" | pushing the tag (`build-and-release.yml` builds on `v*`) | Host and guest `.efi` assets. Body follows the [template](#release-notes-template). |
| Project pre-release | `vX.Y.Z-rc.N` | same | Mark it as a pre-release. Use it for hardware validation before the final tag. |
| Development build | `devel` | every push to `main` | Rolling pre-release, rebuilt in place. Not for certificates of record. |
| Certification level | annotated tag `cert-G.g.F-N` | maintainers, when the level is released | No assets. Does not match `v*`, so it does not trigger image builds. Normally on the same commit as the first project release that implements it. |
| Certificate | issue with milestone `cG.g.F-N` and labels `certificate`, `os-*`, `proc-*` | `beacon-report.sh` from `certified_level` | Existing format. `update-certification-matrix.yml` parses `^c(\d+\.\d+)`, so do not rename these milestones. |
| Level planning | milestone, currently `vG.g.F-N` | maintainers | Proposed: rename to `cert-G.g.F-N` so the `v` prefix belongs only to project releases. |

How they relate:

- Every project release lists the certification levels it implements.
- Every certificate should record the project release that produced it, next to the level and environment it already records. Today the result JSON and issue carry the level and tool versions but not the release (see [Adopting this scheme](#adopting-this-scheme)).
- A certificate is identified by *level + project release + platform*, e.g. `3.0.0-1` produced by `v1.2.0` on EPYC 9004.

# Release notes template

Use this as the GitHub release body for every `vX.Y.Z`. The values shown are examples:

```markdown
# SEV Certify vX.Y.Z

One-paragraph summary.

## Certification levels implemented
| Generation | Manifest | Levels (up to max_certification_level) | Change since previous release |
|---|---|---|---|
| 3.0 | c3_0 | 3.0.0-0 – 3.0.0-1 | none / newly released: 3.0.0-2 / erratum: ... |

## Supported platforms
| Processor | Series | Status |
|---|---|---|
| Milan | EPYC 7003 | validated |
| Genoa | EPYC 9004 | validated |
| Turin | EPYC 9005 | validated / recognized only |

SEV firmware validated: <versions>

## OS images
Host and guest images: centos-10, debian-13, ...

## Pinned dependencies (versions.env)
| Component | Version |
|---|---|
| snphost | v0.9.0 |
| snpguest | v0.11.0 |
| beacon | v1.1.0 |
| dispatch (run on the Dispatch Host) | v1.1.0 |

QEMU, OVMF and the kernel come from each OS image's distro packages. Per-image
versions are in the package manifests and in each certificate's Environment section.

## Changes
### Breaking
### Added
### Fixed

## Errata
None / <level>: <description>, affected releases <...>
```

# Compatibility matrix

Keep one row per project release here, updated when the release is cut.

| Project release | Certification levels | Processors | snphost | snpguest | beacon | dispatch |
|---|---|---|---|---|---|---|
| `v3.0.0-1` (legacy, pre-scheme) | 3.0.0-0 – 3.0.0-1 | Milan, Genoa (certified) | not recorded | not recorded | not recorded | not recorded |
| `v1.0.0` | *tbd* | *tbd* | *tbd* | *tbd* | *tbd* | *tbd* |

`v3.0.0-1` predates `versions.env`, so its builds used the latest upstream release of each tool at build time and the exact versions were not recorded.

# Adopting this scheme

These changes are needed to make the policy effective. None of them are implemented yet.

- Tag the existing levels: `cert-3.0.0-1` on the commit of the current `v3.0.0-1` release, and `cert-3.0.0-0` on a commit the maintainers choose.
- Cut the first project release as `v1.0.0`, and set `pyproject.toml` to match.
- Record the project version in results: add `project_version` to the result JSON and Markdown (`sev_verify/output.py`), and bake it into the images so `beacon-report.sh` includes it in the issue.
- Replace the release body in `build-and-release.yml` ("OS images for … certification") with the [template](#release-notes-template), filled from `versions.env` and the manifests where possible.
- Add an *Errata* subsection to each released level in [certifications.md](certifications.md).

# Open questions

1. **Meaning of `F` and `-N`.** The feature-release and iteration reading above is inferred from milestones. Is that right, and who decides between the next `-N` and the next `F`?
2. **The legacy `v3.0.0-1` tag and `v*` planning milestones.** Under semver, `v3.0.0-1` sorts above `v1.0.0`. Options: keep it as a legacy release and retitle it, or replace it with `cert-3.0.0-1` and stop using it. Also, should the planning milestones be renamed to `cert-*`?
3. **False-pass errata.** Is fixing in place plus an erratum acceptable, or should a false-pass fix always mint a new level? How long do affected certificates stay valid, and how are they marked?
4. **Retiring or loosening requirements.** With cumulative levels, a released test can never be dropped within a generation. Is a requirement that is later found to be wrong handled only through errata, or through a new generation manifest?
5. **Definition of "supported" processor.** Is it recognized by the harness, or validated on hardware for that release? The template distinguishes the two.
6. **QEMU, OVMF and kernel pinning.** These follow each distro, so rebuilding a release changes them. Should they be pinned (e.g. in `versions.env`) for reproducible releases?
7. **Beacon and Dispatch.** They are versioned independently in their own repositories and pinned here. Is that enough, or should a project release also guarantee a Dispatch compatibility range?
