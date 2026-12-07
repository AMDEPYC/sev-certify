# Versioning

sev-certify versions two things separately: **certification levels**, which define what a certificate proves, and **project releases**, which define the implementation that runs the tests and the dependencies and platforms it supports. Use this guide to decide what a change bumps, how a release is cut, and what a release publishes.

To add a test, follow [How to create new tests](how-to-create-new-tests.md). The levels are listed in [Certification Level Definitions](certifications.md#certification-level-definitions).

## Contents

- [Overview](#overview): [the two tracks](#the-two-tracks)
- [Certification versions](#certification-versions): [level numbering](#level-numbering), [what requires a new level](#what-requires-a-new-level), [test versions (V2)](#test-versions-v2), [defect fixes and errata](#defect-fixes-and-errata), [deprecating a test](#deprecating-a-test)
- [Project release versions](#project-release-versions): [release numbering](#release-numbering), [where the version lives](#where-the-version-lives), [supported platforms and dependencies](#supported-platforms-and-dependencies), [what bumps the project version](#what-bumps-the-project-version)
- [Releases](#releases): [artifacts](#release-artifacts), [tags, builds and milestones](#tags-builds-and-milestones), [release notes template](#release-notes-template)

# Overview

## The two tracks

| | Certification version | Project release version |
|---|---|---|
| Answers | What does a certificate prove? | Which implementation, dependencies and platforms produced it? |
| Format | `A.B.C-D`, e.g. `3.0.0-1` | `MAJOR.MINOR.PATCH`, e.g. `0.1.0` (git tag `v0.1.0`) |
| Defined by | Released entries in `sev_verify/cert_tests/<gen>/manifest.toml`, the pass/fail criteria of those tests, and the requirements in [certifications.md](certifications.md) and [features/](features/) | Everything else: the harness, `images/`, `modules/`, `versions.env`, workflows |
| Git tag | None. Certification levels are not tagged. | `v<PROJECT_VERSION>` |
| Artifacts | None (a definition) | A GitHub release with the host and guest images and the `sev-verify` binary |

How they relate:

- A project release **implements** one or more certification levels, and a level can be implemented by many project releases, possibly with different platform support.
- **New levels come with a project release.** A release that adds what is needed to run new tests (test modules, harness capabilities, step kinds) introduces the levels it makes available.
- Only project releases are tagged. Each release's notes list the levels it implements.
- A certificate is identified by *level + project release + platform*, e.g. `3.0.0-1` produced by `v0.1.0` on EPYC 7003.

A level stays the same when a release only changes platform support. For example, if release `v0.1.0` supports processors through Turin and `v0.2.0` adds Venice, the attestation test may need changes to run on Venice, but if it validates the same behavior against the same requirements, the level is unchanged. Both releases implement it.

# Certification versions

## Level numbering

Levels use the SEV version numbering `A.B.C-D` (for example `3.0.0-1`):

| Part | Meaning | Examples |
|---|---|---|
| `A` | **SEV technology generation**: `1` = SEV, `2` = SEV-ES, `3` = SNP, `4` = TIO, `5` = RMPOPT (per AMD's SEV naming) | `3` = SNP |
| `B` | **Chip release** within that generation | `3.0` = EPYC 7003 (Milan). `3.1` = EPYC 9004 (Genoa) and 8004. `4.0` = EPYC 8005 (Sorano), which is Turin generation silicon without TIO and so falls between generations 3 and 4. `4.1` = EPYC 9005 (Turin). `5.0` = EPYC 9006 (Venice). |
| `C` | **Current upstreaming version.** Carried as `0` and handled outside this project. It is not tracked in this repository. | `0` |
| `D` | **Certification number** for that chip release. It goes up each time a new certification is released for an existing chip release. | `3.0.0-0` (attestation), `3.0.0-1` (adds key derivation, snphost config & commit, and ID block) |

Rules:

- **Levels are cumulative.** A level is achieved only if every earlier level in the manifest also ran and passed (`_highest_certified_level` in `sev_verify/cli.py`).
- **Only released levels count.** `max_certification_level` in the manifest caps the achievable level, so tests can be developed at a higher level without affecting certificates.
- **A level is released** when `max_certification_level` is raised to include it in the project release that ships it. The release notes list the level. A released level's test set and pass/fail criteria are frozen.
- **Levels are not tagged in git.**

## What requires a new level

A certification change never edits a released level. It lands in a **new, unreleased level**, which becomes the next `D` for its chip release (for example `3.0.0-2` after `3.0.0-1`). A chip release without a manifest starts at `-0`, for example `3.1.0-0`. A feature for a newer processor goes into that chip release's manifest. `C` is never changed by these rules.

A new level is required for:

- **A new test.** Add it at the newest unreleased level, never an older one (see [How to create new tests](how-to-create-new-tests.md#add-a-test)).
- **New assertions in an existing test.** Add a V2 or a new test at the new level.
- **Tightened or changed pass/fail criteria**, such as a different `expected_result`, an `info` step becoming `required`, or a stricter comparison. Add a V2 at the new level.
- **Changed requirements** in [certifications.md](certifications.md) or a feature page for a released level. Add a V2 at the new level.
- **A false pass in a released test.** Add a V2 at the new level and [deprecate](#deprecating-a-test) the original.
- **Removing or loosening a requirement.** A released test is never deleted from a level. If its requirement was wrong, add a V2 with the corrected requirement and [deprecate](#deprecating-a-test) the original.

A level is **released** by raising `max_certification_level` in a project release (MINOR) and listing the level in that release's notes.

Nothing on the *how* side bumps a certification version: tool argument formats, harness refactors, new platform or dependency support, timeouts and logging.

## Test versions (V2)

When a released test's requirements or criteria must change, add a new version alongside it:

- Name it `<test>-v2` in the manifest (for example `id-block-test-v2`) and create the module as `<test>_v2.py` in the new level's folder.
- Write the `description` so it states what V2 proves that V1 does not.
- Leave V1 and its level untouched. Because levels are cumulative, V1 keeps running in every run that reaches V2's level, so it must stay working unless it is [deprecated](#deprecating-a-test). Infrastructure fixes to V1 are project changes as usual.
- Move logic that V1 and V2 share to `sev_verify/cert_tests/common/`.

## Defect fixes and errata

A defect is a test that does not check what its level's documented requirement says. Fix defects explicitly, never as a silent edit.

- **False failure** (the test rejects platforms that meet the requirement, e.g. a wrong expected string or a timeout too short for large hosts): fix it in place. It is a project PATCH and the level is unchanged. Previously failed OSes re-run. Mention the fix in the release notes.
- **False pass** (the test accepts behavior the requirement says to reject, e.g. a comparison that never ran): the fix rejects reports that used to pass, so it changes what passing proves. Fix it as a **V2**, never in place:
  1. Add `<test>-v2` at the next unreleased level. This is a certification change and a project MINOR.
  2. [Deprecate](#deprecating-a-test) the original test.
  3. Add an *Errata* entry under the original level in [certifications.md](certifications.md): the date, a description, the V2 and project release that replace the test, and which earlier releases were affected.
  4. List the erratum in the project release notes.
  5. Mark certificates for the original level produced by affected releases for re-run, with a `cert-erratum` label on their issues.

If a "fix" adopts a new or stricter reading of an ambiguous requirement, it is a requirement change: add a V2. When in doubt, choose V2.

Example erratum (illustrative), placed under the level's heading in [certifications.md](certifications.md):

```markdown
### Errata

#### 2027-01-15: `id-block-test` did not check the report policy (`3.0.0-1`)

- **Defect:** `id-block-test` compared `guest_svn`, `family_id` and `image_id` with the ID block, but not `policy`. A report with the wrong policy passed (false pass).
- **Requirement:** [ID block](features/id-block.md) requires the guest policy to match the ID block.
- **Fix:** level `3.0.0-2` adds `id-block-test-v2`, which also compares `policy`, in project release `v0.2.0`. `id-block-test` is deprecated and no longer runs. The requirement does not change.
- **Affected:** certificates for `3.0.0-1` produced with `v0.1.0`, on any processor generation where the test ran.
- **Action:** re-run on `3.0.0-2` with `v0.2.0`. Their issues carry the `cert-erratum` label until a `3.0.0-2` result replaces them.
```

The release notes for the release that ships the fix list the same entry under *Errata*, so the release and the level point to each other.

## Deprecating a test

A released test is never deleted. When its results can no longer be trusted, it is **deprecated**:

- **Manifest:** the entry stays, with `deprecated = "<reason>"` and `superseded_by = "<test>-v2"`. The test module and its history stay in the repository.
- **Harness:** a deprecated test does not run. It is reported as skipped with its reason, so results show that it existed and why it did not run. Running the original level, for example `-v 3.0.0-1`, does not execute it.
- **certifications.md:** the test stays in the level's table, struck through and linked to its erratum and replacement, e.g. `~~id-block-test~~ (deprecated, see errata; replaced by id-block-test-v2 at 3.0.0-2)`.
- **Level status:** a level is achieved if every non-deprecated test in it passes and every earlier level is achieved. A deprecated test is neither a pass nor a fail and does not block the level.
- **Certificates:** certificates issued at the level before the deprecation become invalid as soon as the V2 is created. Their issues get the `cert-erratum` label, the affected hosts are re-run as soon as possible, and a certificate stays invalid until a re-run passes.

# Project release versions

## Release numbering

Project releases use [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`. The version is **`PROJECT_VERSION` in [`versions.env`](../versions.env)**, and the git tag is the same number with a `v` prefix.

Semver tells consumers (operators running Dispatch with the host images, users running `sev-verify` standalone, and automation that reads result JSON and certificate issues) whether they can upgrade without changing their setup.

**Development versions.** While a version is being developed, `PROJECT_VERSION` ends in `-dev`, for example `0.2.0-dev`. `devel` builds report that value, so a development result never looks like a release. To cut a release:

1. The last commit before the release removes the suffix (`0.2.0-dev` becomes `0.2.0`).
2. Push the tag `v0.2.0` from that commit. The workflow builds and publishes the release.
3. Starting the next version sets `PROJECT_VERSION` to the next number with `-dev`, for example `0.3.0-dev`.

Never push a tag while `PROJECT_VERSION` ends in `-dev`.

## Where the version lives

`PROJECT_VERSION` in `versions.env` is the single number that is bumped. Everything else follows it:

| Consumer | How it follows `PROJECT_VERSION` |
|---|---|
| Git tag and GitHub release | Tag `v<PROJECT_VERSION>`. `build-and-release.yml` builds the release when a `v*` tag is pushed and titles it `SEV Certify vX.Y.Z`. |
| `sev-verify` package and binary | The package version in `pyproject.toml` is the same number. The binary reports the version of the release it was built for. |
| Result JSON and Markdown, certificate issues | `sev_verify/environment.py` reads `PROJECT_VERSION` into the result's `environment.project_version`. The Markdown report prints it and `beacon-report.sh` appends it to the certificate issue title. It reads `versions.env` at the repository root in a checkout, or the copy the host image build places in `sev_verify/` of the installed package. |

`PROJECT_VERSION` is not an upstream release tag, so `make check-versions` and the release workflow accept it without checking it against GitHub.

## Supported platforms and dependencies

- A **supported processor** is one the harness recognizes. Certificates show which supported processors have been validated for a level.
- A release's **supported dependencies** are the versions pinned in `versions.env` plus the distro packages in its images.
- Other versions passed with `--snphost-path`, `--snpguest-path`, `--qemu-binary` or `--ovmf` are best effort.
- Pin the Dispatch release that is compatible with the pinned Beacon in `DISPATCH_TAG`. Operators need that Dispatch version to interact with the images.

## What bumps the project version

If a release contains several changes, the highest bump wins.

**MAJOR** (an operator has to change something, or something that worked stops working):

- Dropping a processor generation, OS image, firmware version, or certification level that a previous release supported.
- Incompatible changes to the `sev_verify` CLI (removed or renamed flags, changed defaults that change behavior).
- Incompatible changes to the result format (the JSON `schema_version` major), or to the issue titles, labels or milestones that automation relies on.
- Incompatible changes to the test-authoring API (`Step`, `StepContext`, `VMProfile`, manifest fields) that break existing test modules.
- A `BEACON_TAG` bump that needs a different Dispatch than the previous release. `DISPATCH_TAG` moves with it.

**MINOR** (new support or capability, backward compatible):

- Adding a processor generation, an OS image, or support for a firmware version.
- Bumping a pinned tool in `versions.env` (`SNPHOST_TAG`, `SNPGUEST_TAG`, `BEACON_TAG`, compatible `DISPATCH_TAG`), including any harness changes needed to keep tests working with it.
- Supporting new firmware or request fields so that existing tests run on new platforms.
- Releasing a certification level (raising `max_certification_level`).
- New harness features: new CLI flags, step kinds or `VMProfile` fields, and additive result fields (`schema_version` minor).

**PATCH** (fixes only, with no new support and no interface change):

- Bug fixes in the harness, images, modules or workflows.
- False-failure test fixes. A false pass is not a PATCH: it is a V2 at a new level, which is a MINOR.
- Upstream patch-level pin bumps (e.g. `v0.9.0` to `v0.9.1`) with no harness changes.
- Rebuilding images to pick up distro package updates (kernel, QEMU, OVMF, security fixes).

**No release needed:**

- Documentation-only changes (the build workflow ignores `docs/**` and `**.md` on push).
- Certification matrix and certificate issue updates.
- CI changes that do not affect the images or the harness (e.g. lint).

**Never replace the assets of a published release.** The build workflow deletes and recreates a release when its tag is pushed again, so cut a new PATCH instead.

# Releases

## Release artifacts

Every project release publishes these assets on its GitHub release:

- **Host and guest images** (`.efi`) for each supported OS.
- **The `sev-verify` binary**, the standalone harness, built from the tagged commit. It reports the release's `PROJECT_VERSION`, so results produced with it carry the release that built it.

Both are built from the same tag, so the images and the binary of one release always match.

## Tags, builds and milestones

| What | Name | Created by | Notes |
|---|---|---|---|
| Project release | tag `v<PROJECT_VERSION>`, GitHub release "SEV Certify vX.Y.Z" | pushing the tag after removing `-dev` (`build-and-release.yml` builds on `v*`) | Images and `sev-verify` binary. Body follows the [template](#release-notes-template). |
| Development build | `devel` | every push to `main` | Rolling pre-release, rebuilt in place. Reports `PROJECT_VERSION` with its `-dev` suffix. |
| Certification level | none in git | not applicable | Levels are listed in the release notes and in `max_certification_level`. |
| Certificate | issue with milestone `cA.B.C-D` and labels `certificate`, `os-*`, `proc-*` | `beacon-report.sh` from `certified_level` | `update-certification-matrix.yml` parses `^c(\d+\.\d+)`, so do not rename these milestones. |
| Level planning | milestone `cA.B.C-D`, the same milestone that holds that level's certificates | maintainers | Test work for a level (new tests, V2s, errata) is tracked on it. |
| Project planning | milestone `vX.Y.Z`, one per project release | maintainers | Harness, image and tool work for that release is tracked on it. |

## Release notes template

Use this as the GitHub release body for every `vX.Y.Z`:

```markdown
# SEV Certify vX.Y.Z

One-paragraph summary.

## Certification levels implemented
| Generation | Manifest | Levels (up to max_certification_level) | Change since previous release |
|---|---|---|---|
| 3.0 | c3_0 | 3.0.0-0 – 3.0.0-N | none / newly released: ... / erratum: ... / deprecated tests: ... |

### Errata
None / <level>: <description>, affected releases <...>

## Supported platforms

A processor is **supported** in a release when the harness recognizes it. Status shows whether the release has certificates for it.

| Processor | Series | Status |
|---|---|---|
| <name> | <EPYC series> | recognized only / recognized, validated |

## Distro support
Supported OSes: <list of distros and releases>

SEV firmware validated: <versions>

## Pinned dependencies (versions.env)
| Component | Version |
|---|---|
| snphost | vX.Y.Z |
| snpguest | vX.Y.Z |
| beacon | vX.Y.Z |
| dispatch (run on the Dispatch Host; the release compatible with the Beacon above) | vX.Y.Z |

## Changes

### Test changes
- New tests (level, short description, links to feature docs and test module), V2 tests, deprecated tests, and test fixes.

### Distro changes
- Added this release: <list or none>
- Deprecated/removed this release: <list or none>

### Infrastructure changes
- `sev-verify` CLI and harness changes, image/module/workflow updates, and any breaking changes for operators or standalone users.
```
