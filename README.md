# Tavern Public CI

This public repository runs isolated verification of pinned `Lovappen/tryfun-tavern-source` snapshots on disposable GitHub-hosted Ubuntu runners without storing long-lived source-read tokens, uploading artifacts, or writing Actions caches.

## Security Model

- **5-minute pre-signed tarball URLs**: `snapshots.py` resolves a 40-character commit SHA locally, requests a short-lived `codeload.github.com` redirect URL using the maintainer's local GitHub session, writes only the ephemeral snapshot URL and SHA secret, and dispatches the workflow on `refs/heads/main`.
- **Strict snapshot validation & `.git` removal**: Runners enforce `umask 077`, reject `runner.debug`, validate the HTTPS download host, repository path, commit prefix, and archive member safety (`filter="data"`), strip `.git`, and verify `SOURCE-SHA256SUMS`.
- **Protected Environment secret isolation**: `TAVERN_MAVEN_SETTINGS_XML` is stored exclusively in the `approved-source` Protected Environment and written only to a `0600` temporary file for the duration of the Java step.
- **Silent public logs & deterministic cleanup**: Private build/test stdout and stderr are suppressed (`>/dev/null 2>&1`), emitting only fixed stage pass/fail markers, and `if: always()` steps wipe temporary directories and isolated Docker containers.

## Workflows

- [`.github/workflows/verify.yml`](.github/workflows/verify.yml): Verifies `SOURCE-SHA256SUMS` and runs the Admin Vue unit tests, Vite build, and distribution checks on Node.js 22.
- [`.github/workflows/java-verify.yml`](.github/workflows/java-verify.yml): Verifies `chatbot` and `admin-java` on Temurin JDK 8 under Protected Environment `approved-source`, with optional isolated loopback MySQL 8.0 worldbook tests (`worldbook_mysql=true`) and isolated MySQL 8.0/8.4 recovery, mapper, and character-card suites (`suite=ordinary-qa-mysql|ordinary-character-card|all`).
- [`.github/workflows/build.yml`](.github/workflows/build.yml) & [`.github/workflows/self-check.yml`](.github/workflows/self-check.yml): Synthetic smoke check and workflow/script linter (`actionlint`, `shellcheck`, `py_compile`).

## Local Dispatch

```bash
# Admin Vue verification
python3 snapshots.py dispatch --workflow verify.yml --ref main

# Chatbot + Admin Java verification (with isolated MySQL 8.0 worldbook check)
python3 snapshots.py dispatch --workflow java-verify.yml --suite java --components both --worldbook-mysql --ref main

# Ordinary QA MySQL 8.0/8.4 backup-restore & mapper rehearsal
python3 snapshots.py dispatch --workflow java-verify.yml --suite ordinary-qa-mysql --ref main

# Ordinary QA character-card shared MySQL & HTTP rehearsal
python3 snapshots.py dispatch --workflow java-verify.yml --suite ordinary-character-card --ref main
```
