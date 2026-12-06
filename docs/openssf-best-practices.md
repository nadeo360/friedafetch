# OpenSSF Best Practices: answers for the "passing" badge

The maintainer files these answers at <https://www.bestpractices.dev/en/projects/new>, once for
`nadeo360/friedafetch` and once for `nadeo360/friedafetch-mail` (the same answers fit both).

Every criterion below is **Met** unless it says otherwise.

## Basics

| Criterion | Answer and evidence |
|-----------|---------------------|
| description_good, interact | README.md / README.de.md: what it does, install, use; issues and private security reports on GitHub |
| contribution, contribution_requirements | CONTRIBUTING.md (tests, Ruff, basedpyright, docs DE/EN) |
| floss_license, floss_license_osi, license_location | MIT, `LICENSE` in the repository root |
| documentation_basics, documentation_interface | README (installation, options, MCP endpoint, tools), docs/architecture.md (arc42) |
| sites_https | GitHub only (https) |
| discussion | GitHub issues (searchable, URL per topic) |
| english | Code, issues and English documentation; German alongside |
| maintained | Releases every few weeks, Dependabot, daily run against the newest Home Assistant |

## Change control

| Criterion | Answer and evidence |
|-----------|---------------------|
| repo_public, repo_track, repo_interim, repo_distributed | Public git on GitHub, every change a commit, interim versions between releases |
| version_unique, version_semver, version_tags | `manifest.json` version, SemVer, tag `vX.Y.Z` per release |
| release_notes, release_notes_vulns | GitHub release notes (DE/EN) per version; security fixes named there |

## Reporting

| Criterion | Answer and evidence |
|-----------|---------------------|
| report_process, report_tracker, report_responses | GitHub issues; answered |
| enhancement_responses | Feature requests answered in issues |
| report_archive | GitHub issues are public and kept |
| vulnerability_report_process, vulnerability_report_private, vulnerability_report_response | SECURITY.md: GitHub private vulnerability reporting, answer within 7 days |

## Quality

| Criterion | Answer and evidence |
|-----------|---------------------|
| build, build_common_tools | No build step for the integration; release zip built by GitHub Actions (`release.yml`) |
| test, test_invocation, test_most | pytest (`pytest -q`), Playwright browser tests (Chromium, WebKit); coverage gate in CI (`scripts/coverage_gate.py`, floors in `pyproject.toml`) |
| test_continuous_integration | `ci.yml` on every push and pull request |
| test_policy, tests_are_added, tests_documented_added | CONTRIBUTING.md: every change comes with tests; the commit history shows it |
| warnings, warnings_fixed, warnings_strict | Ruff (with Bandit rules), basedpyright (0 errors, 0 warnings), Bandit, CodeQL |

## Security

| Criterion | Answer and evidence |
|-----------|---------------------|
| know_secure_design, know_common_errors | SECURITY.md: security model and threat model |
| crypto_published, crypto_call, crypto_floss | TLS through Python's OpenSSL (post-quantum hybrid `X25519MLKEM768` where the server offers it); AES-256-GCM from `cryptography` for the in-memory contacts cache; nothing self-made |
| crypto_keylength, crypto_working, crypto_weaknesses | No weak algorithms; SHA-256 for checksums; 256-bit random tokens |
| crypto_pfs | TLS 1.3 key exchange (ephemeral) |
| crypto_password_storage | N/A: no passwords of users are stored for authentication (the app-specific password is a credential to Apple, kept in Home Assistant's config entry) |
| crypto_random | `secrets` (CSPRNG) |
| delivery_mitm, delivery_unsigned | Releases over https from GitHub; SHA-256 and Sigstore build provenance (`scripts/verify_release.sh`) |
| vulnerabilities_fixed_60_days, vulnerabilities_critical_fixed | No open known vulnerabilities in runtime code; Dependabot and pip-audit daily |
| no_leaked_credentials | Secret scanning with push protection enabled |

## Analysis

| Criterion | Answer and evidence |
|-----------|---------------------|
| static_analysis, static_analysis_common_vulnerabilities, static_analysis_fixed, static_analysis_often | CodeQL (Python, JavaScript, Actions) on every push and weekly; Bandit; Ruff `S` rules |
| dynamic_analysis, dynamic_analysis_unsafe, dynamic_analysis_enable_assertions, dynamic_analysis_fixed | Hypothesis fuzzing (flat and structured: MIME trees, attachment names, DAV XML, calendar data); found issues fixed (an unreadable event, rules by the second) |

## Not met, on purpose

- **Code review by a second person (Scorecard "Code-Review").** One maintainer; changes go through CI, CodeQL and
  the coverage gate before release, but nobody else approves them. Not counted as reviewed, and not faked with a bot.
