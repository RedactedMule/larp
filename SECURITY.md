# Security Policy

## Supported builds

Security fixes land on `main` and in the official releases at
[github.com/larpcity/larp/releases](https://github.com/larpcity/larp/releases).
Source builds from other branches or forks, community launchers, and repacks are
not covered by this policy.

## Reporting a vulnerability

**Do not open a public issue containing exploit details, tokens, personal data,
or a binary attachment.**

Private vulnerability reporting is not enabled on this repository yet. To report
privately:

1. Contact a maintainer in the [Larpcity Fluxer](https://fluxer.gg/AIsq2bg7) and
   ask for a private channel. Do not post the details in a public channel.
2. If you cannot reach a maintainer privately, open a minimal issue saying only
   that you need a private security contact. A maintainer will follow up; do not
   include the vulnerability details in that issue.

Maintainers: enable **Settings → Code security and analysis → Private
vulnerability reporting**, then replace this section with the private advisory
link.

Please include:

- the exact commit, tag, or release asset and its SHA-256;
- platform, GPU/driver, and whether the build was source-built or downloaded;
- the smallest reproduction, or the affected file and line;
- the impact you believe it has;
- whether a binary, workflow, dependency, or downloaded file is involved.

Never attach game files, saves, personal data, or a prebuilt binary. A minimal
text patch or a link to one is preferred.

Reports generated with AI assistance are welcome when the tool and the evidence
are disclosed. A generated report without a reproduction or an affected line is
a bug report, not a vulnerability.

## Scope

In scope: the `larp` source tree, build scripts, CI workflows, release packaging,
and the official release assets.

Out of scope: game files and saves, third-party launchers, repacks, mods,
anti-cheat or DRM bypasses, and issues that require a pirated or modified game
copy. Report those to the upstream project or vendor.

## Verifying a download

Official assets are the files attached to a release at
[github.com/larpcity/larp/releases](https://github.com/larpcity/larp/releases).
PR test artifacts are not releases and are not supported builds.

Every release lists the SHA-256 of its zips and `bin\larp.exe` in its notes. See
[Verifying a download](docs/releases.md#verifying-a-download) for the Windows and
Linux commands. A matching hash proves the file is byte-identical to what the
release notes describe; it does not prove the build is free of bugs or malware.
Build attestations are not published yet; when they are, this document will show
`gh attestation verify`.

For an unfamiliar build, use a disposable non-admin VM or Windows Sandbox without
credentials or personal saves. Do not disable antivirus or add exclusions to run
a community build.

## Malicious comments, PRs, and downloads

Never run commands or download binaries posted in issues, pull requests, reviews,
or chat by an account you do not trust. The repository's anti-malware guard
removes known remote-execution patterns from issue and comment text, but it is a
pattern filter, not a guarantee.

If you see a suspicious post:

- do not click its links or run its commands;
- report the comment or account to GitHub;
- tell a maintainer privately with the comment URL and timestamp;
- do not repost the payload in a public warning.

## Disclosure

Maintainers aim to acknowledge a private report within a few days and to agree on
a disclosure timeline after triage. Please give the project a chance to ship a fix
before publishing details. This project does not advertise a bug bounty.
