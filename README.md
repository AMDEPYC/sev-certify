# Welcome to SEV OS Certification


The purpose of this repository is to provide a unified framework for testing and certifying operating system support for [AMD Secure Encrypted Virtualization (SEV)](https://www.amd.com/en/developer/sev.html) features. These are hardware-enabled security features that provide confidentiality and integrity of VM memory through per-VM encryption keys. Self-service tools are provided to run a series of certification tests using an AMD EPYC server, allowing for any user/organization to verify SEV support on a particular OS. Users who are new to AMD Secure Encrypted Virtualization (SEV) are encouraged to consult the introductory guide titled [Getting Started User Guide for SEV](./docs/getting-started-user-guide-for-sev.md) for foundational information and setup instructions.

**Note**: Currently only linux distributions supported by [`mkosi`](https://github.com/systemd/mkosi) are compatible with this framework. Please take a look at few important key points about `sev-certify` project [here](#key-points).

## Certification Matrix

This table contains operating systems that have undergone certification testing for AMD features through this repository. 

| OS | Status | [EPYC 7003][cert-3.0] | [EPYC 9004][cert-3.1] | [EPYC 8005][cert-4.0] | [EPYC 9005][cert-4.1] |
|---|---|---|---|---|---|
| CentOS 10 | ✅ | [c3.0.0-1](https://github.com/AMDEPYC/sev-certify/issues/350) |
| Debian 13 |  ❌ |  [N/A](https://github.com/AMDEPYC/sev-certify/issues/152) |
| Debian Forky | ✅ | [c3.0.0-1](https://github.com/AMDEPYC/sev-certify/issues/348) |
| Fedora 41 | ✅ | [c3.0.0-1](https://github.com/AMDEPYC/sev-certify/issues/353) |
| Fedora 44 | ✅ | [c3.0.0-1](https://github.com/AMDEPYC/sev-certify/issues/352) |
| Fedora 45 | ✅ | [c3.0.0-2](https://github.com/AMDEPYC/sev-certify/issues/371) |
| Opensuse leap 16.0 | ✅ | [c3.0.0-0](https://github.com/AMDEPYC/sev-certify/issues/357) |
| Rocky 10.1 | ✅ | [c3.0.0-0](https://github.com/AMDEPYC/sev-certify/issues/230) |
| Rocky 10.2 | ✅ | [c3.0.0-1](https://github.com/AMDEPYC/sev-certify/issues/355) |
| Ubuntu 25.04 | ✅ | [c3.0.0-1](https://github.com/AMDEPYC/sev-certify/issues/346) |
| Ubuntu 25.10 | ✅ | [c3.0.0-1](https://github.com/AMDEPYC/sev-certify/issues/347) |
| Ubuntu 26.04 | ✅ | [c3.0.0-1](https://github.com/AMDEPYC/sev-certify/issues/351) |

✅ Latest Level Certified
❌ Latest Level Not Certified
⚠️ Backwards Compatibility Issues - see [hardware tables][hardware-tables]

See [Certificate Level Definitions][cert-definitions]
for the features certified at each level.

## Self-Service Certification Tools


Users/Organizations may target their own SEV-enabled EPYC server for self-service certification runs. Follow our guide on running an automated certification test [here](https://github.com/AMDEPYC/sev-certify/blob/main/docs/how-to-generate-certs.md).

Each certification run automatically creates a GitHub Issue containing the results and assigning a certification level. Issues are tagged by OS and SEV feature to facilitate searching and tracking.

## Images

Host and Guest images are constructed in GitHub Workflows via [`mkosi`](https://github.com/systemd/mkosi). Host images are designed to be booted on a SEV-enabled EPYC server, and are configured with a series of tests in the form of custom systemd services that will run on an embedded guest image. The resulting host and guest images are available in GitHub releases.

[`versions.env`](./versions.env) tracks the versions of upstream components built into the `mkosi` images:

- **Image build components** (passed to mkosi): [`snphost`](https://github.com/virtee/snphost), [`snpguest`](https://github.com/virtee/snpguest), [`beacon`](https://github.com/AMDEPYC/beacon)
- **Excluded tags** (tracked but not passed to mkosi): [`dispatch`](https://github.com/AMDEPYC/dispatch) (`DISPATCH_TAG` — release to run with these images, not built into them)

Leave an entry empty to fall back to the latest upstream release at build time. The `resolve-tags` job of the `build-and-release` workflow shows the resolved versions in a "Resolved component versions" table on the workflow run's Summary page in the GitHub Actions UI.

## Versioning

Certification levels (what a certificate proves, e.g. `3.0.0-1`) and project releases (the images, harness, and pinned dependencies that run the tests, e.g. `v0.1.0`) are versioned separately. Only project releases are tagged in git; a new project release is what introduces new certification levels. See [Versioning](./docs/versioning.md) for what bumps each one and how releases are tagged.

[cert-3.0]: ./docs/certifications.md#amd-epyc-7003-milan
[cert-3.1]: ./docs/certifications.md#amd-epyc-9004-genoa
[cert-4.0]: ./docs/certifications.md#amd-epyc-8005-sorano
[cert-4.1]: ./docs/certifications.md#amd-epyc-9005-turin
[hardware-tables]: ./docs/certifications.md#certification-levels-by-hardware
[cert-definitions]: ./docs/certifications.md#certification-level-definitions

Users seeking to verify [AMD Secure Encrypted Virtualization (SEV) features](https://www.amd.com/en/developer/sev.html) features for an Operating System not included in the current`sev-certify` project can utilize our guide [here](./docs/how-to-add-new-os-images.md).

## Key Points
- Host and guest artifacts under 'devel' tag in sev-certify are purely for development and testing purpose, and may not be a good fit for production purpose.
- Each host image will have an embedded guest image.
- When a host image is booted on the server, host images are installed in RAM.
- Guest images will "fail" if SNP isn't enabled.
- Host will automatically reboot when done.