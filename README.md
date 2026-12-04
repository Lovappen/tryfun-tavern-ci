# Tavern CI

This repository contains a reusable GitHub Actions workflow. Business source checkout, build logs and releases belong to the private calling repository.

In a private, non-fork repository, call `.github/workflows/build.yml` using its full commit SHA. The calling workflow must use `workflow_dispatch` on a trusted branch and grant the reusable job `contents: write` so the release can be published. Checkout does not persist credentials. The build script receives no release token. The release shell step receives the write token explicitly.

The caller implements `.github/tavern-ci/build.sh`. Its arguments are the target name and an absolute output directory. The script installs any required tools, verifies inputs, runs the build or tests, and writes deliverables to that directory. That directory becomes the release bundle. Use `target` to pick the desired build. The default is `all`.

For additional private repositories under the same owner, pass their names in `source_repositories` and explicitly map `source_app_client_id` and `source_app_private_key` from caller secrets. Install a dedicated, contents-read GitHub App on the selected repositories. The build script receives its short-lived installation token as `SOURCE_READ_TOKEN`. Private Maven repositories can be configured by mapping `maven_settings_xml` from a caller secret. The build script receives the settings file path as `MAVEN_SETTINGS_FILE`. Keep credentials out of build output and logs.

The hosted runner checks out the exact calling SHA, packages the build and verifies the bundle's SHA-256 and source SHA. It creates a tag pointing at that commit, verifies the digests of the uploaded release assets, and publishes the prerelease directly in the caller. The run uses no intermediate Actions artifact or dependency cache. Business builds run on GitHub-hosted runners in the private caller's context and are billed to that private caller.

Every push to this repository and each manual self-check validates the workflows and runs the same build bundling action on a synthetic fixture. It verifies the caller SHA, bundle digest and archive contents on the same runner, and cleans up the temporary bundle.
