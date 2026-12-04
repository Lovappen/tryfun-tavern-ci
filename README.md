# Public CI

The [manual workflow](.github/workflows/build.yml) accepts a fresh dispatch on this repository's `main` branch. Choose `synthetic` to verify the archive inventory, file contents, originating commit, and checksum on a GitHub-hosted runner. The same test runs after pushes. Bundles live only in the runner's temporary directory and the script deletes them when it exits.

The manual workflow rejects debug runs and fails before checkout when `controlled` is selected. The public workflow uses no repository secrets, accepts no source locations or refs, and publishes no artifacts, caches, or releases.

A future controlled executor would authenticate the approved workflow using a short-lived OIDC token. It would verify the issuer, audience, immutable repository identities, exact workflow revision, ref, and event, and enforce its own operator policy and replay protection. Source selection and checkout, dependency access, detailed logs, and delivery would stay in that executor's isolated private environment. Public status would expose only a fixed result. Controlled execution requires a separately authorized executor.
