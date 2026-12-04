# Tavern CI

This repository contains a reusable GitHub Actions workflow. Source checkout, build logs, temporary artifacts and releases belong to the private calling repository.

In a private, non-fork repository, call `.github/workflows/build.yml` using its full commit SHA. The calling workflow must use `workflow_dispatch` on a branch and grant the reusable job `contents: write` and `actions: read`. The build job reduces this to `contents: read`. The release job runs separately and does not execute the caller's build script.

The caller implements `.github/tavern-ci/build.sh`. Its arguments are the target name and an absolute output directory. The script installs any required tools, verifies inputs, runs the build or tests, and writes deliverables to that directory. That directory becomes the release bundle. Use `target` to pick the desired build. The default is `all`.

For additional private repositories under the same owner, pass their names in `source_repositories` and explicitly map `source_app_client_id` and `source_app_private_key` from caller secrets. Install a dedicated, contents-read GitHub App on the selected repositories. The build script receives its short-lived installation token as `SOURCE_READ_TOKEN`. Private Maven repositories can be configured by mapping `maven_settings_xml` from a caller secret. The build script receives the settings file path as `MAVEN_SETTINGS_FILE`. Keep credentials out of build output and logs.

The hosted build checks out the exact calling SHA and uses no Actions dependency cache. The separate publish job verifies the bundle's SHA-256 and source SHA, creates a tag pointing at that commit, verifies the uploaded bundle digest, and publishes the prerelease in the caller. The temporary Actions artifact has a one-day retention period.

Every push to this repository and each manual self-check validates the workflows and runs the same bundling workflow with a synthetic fixture. It verifies the artifact transfer, the caller SHA, the bundle digest and the archive contents. Only this synthetic artifact is visible in the public run. Business builds run on GitHub-hosted runners in the private caller's context and are billed to that private caller.
