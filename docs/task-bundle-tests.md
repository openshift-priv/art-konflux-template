# Native task bundle tests

Template pull requests run the complete configured image testing matrix directly in
Konflux. Each image/version has its own Component and PaC PipelineRun in the
`art-konflux-template` Application, namespace `ocp-art-tenant`. Existing image,
bundle, and FBC template pipelines remain enabled.

## Coverage and sources

`config/task-bundle-tests/matrix.yaml` records the imported matrix, its upstream
revision, build-data revisions, prepared source branches, supported platforms,
and prefetch settings. The source is
[ART AI helpers](https://gitlab.cee.redhat.com/hybrid-platforms/art/art-ai-helpers/-/blob/d8ca1479968c9b6a670986c176011446d9e920ae/plugins/buildvm-jenkins/skills/trigger-jobs-from-pr/config.yaml).

| Coverage | Image/version entries |
| --- | ---: |
| OCP 4.12, 4.14, 4.16, 4.18–4.23 and 5.0–5.2 | 124 |
| Logging 6.5: vector | 1 |
| OADP 1.5: three Velero plugins | 3 |
| MTA 8.3: mta-cli | 1 |
| Total | 129 |

All 129 entries are enabled, including driver-toolkit for each OCP version and driver-toolkit-rhel10 for 5.0–5.2. CLI 4.19 builds
x86_64, aarch64, ppc64le, and s390x into a multi-architecture image index.
OCP 4.12 uses its build-data x86_64-only Konflux configuration. PTP uses
its image-specific architecture restrictions; MTA supports x86_64 and aarch64.
Console retains its larger amd64/arm64 worker overrides.

An ART-prepared branch contains the rebased root `Dockerfile`, parent image
references, and dependency configuration. For example, CLI 4.19 uses
`openshift-priv/oc`, branch
`art-openshift-4.19-assembly-stream-dgk-openshift-enterprise-cli`.
All catalog entries use the `stream` assembly so the tests follow ART's stream
build sources instead of older test assemblies.
All 129 stream branches and root Dockerfiles were verified when switching the matrix.
By default, checkout resolves the configured stream branch at build time.
`source.verified-commit` records the last inspected revision. If a stream
Dockerfile references an unpublished parent, set `source.pin-verified-commit: true`
to check out that full SHA temporarily. Remove the flag and regenerate the
manifests once the stream parent is available. The PTP 4.14 test uses this
exception for the missing December 17 must-gather parent.
When refreshing prepared branches, review the corresponding prefetch settings.

Tests consume the parents already referenced by these Dockerfiles. They do not
rebase sources or rebuild a parent dependency graph. RPM lockfiles, console Yarn
and vector Cargo dependencies are prefetched where required. Vendored Go sources
reuse their prepared dependencies; explicit layered-product Go prefetch settings
are retained. The prepared kubevirt Velero plugin uses open network mode; the
other prepared Dockerfiles use hermetic mode.

## FBC fixture

Both FBC template runs build `catalog.Dockerfile` with the OCP 4.18 operator
registry base. The single test package uses the first bundle and related image
digests from the [PF Status Relay 4.18 catalog](https://github.com/openshift-priv/art-fbc/blob/3dcd5247576fd7bbeff10722fbf7e67ff855d887/catalog/pf-status-relay-operator/catalog.yaml).
It has a distinct package name so the pruning check does not interpret the
fixture as a replacement for the released operator's full channel history.
Use `opm validate catalog` and `opm render catalog` to check it locally.
The ordinary image and bundle templates continue to use the root `Dockerfile`.

## Native PR builds

Component sources point to this template repository so PaC uses its existing
webhook and reports checks on template PRs. Each PipelineRun explicitly clones
its image source repository and branch. Image repositories need no new PRs,
webhooks, or Konflux onboarding.

All test outputs use the existing private repository
`quay.io/redhat-user-workloads/ocp-art-tenant/art-konflux-template-images`, with
distinct `<test-name>-<template-PR-commit>` tags and five-day expiration.
New Components set `spec.containerImage` explicitly and disable automatic image
repository creation. The existing CLI bootstrap owns the shared ImageRepository.
MintMaker remains disabled on test Components because the original template
Component already manages repository dependency updates.

`github-app-source-auth` runs after `init` as the existing `konflux-bot-0`.
It mounts the existing `art-source-github-app` Secret, mints a repository-scoped
installation token and creates a TaskRun-owned checkout Secret. Only the Secret
name becomes a task result. Clone/prefetch mount it through the `git-auth`
workspace. Other tasks use the Component's build service account. No new auth
service accounts or RBAC are introduced; the app key and token are not PipelineRun
parameters or results. See [source authentication](../custom-tasks/github-app-source-auth.md).

## Provisioning

Requirements: Python 3 with PyYAML, `oc`, and access to `ocp-art-tenant` on the
intended Konflux cluster. The GitHub App Secret must already exist and its
installation must cover all matrix source repositories.

```bash
python3 scripts/render-task-bundle-tests.py --check
python3 scripts/provision-task-bundle-tests.py
```

The provisioning script applies `config/task-bundle-tests/cli-4.19.yaml` and
`matrix-components.yaml`, waits for Build Service to create the build service
accounts, and patches their registry credential references. Strategic merge
preserves existing references. It reads credential names from ImageRepository
status and never fetches Secret objects or their contents.

The shared `art-konflux-template-images-image-push` credential is labelled
`build.appstudio.openshift.io/common-secret: "true"` for automatic linking when
future component build accounts are created in the tenant. The provisioning
script explicitly links the existing enabled accounts through `secrets`.
The matching pull-only credential stays in `imagePullSecrets` and is removed
from task `secrets`, preventing it from overriding the push credential for the
same registry repository. Other credential references are preserved. See
[Konflux shared secrets](https://konflux-ci.dev/docs/building/secrets/creating-registry-pull-secrets/).

Test PipelineRuns explicitly set `kueue.x-k8s.io/priority-class: build-priority-10`
from the matrix defaults. This overrides the automatic PR build priority for
future test runs. Existing queued or running PipelineRuns are not modified.

The PaC Repository and its concurrency configuration are unchanged. Existing
cluster scheduling and quotas govern execution. No existing pipeline triggers
are disabled. Subsequent PR events start the enabled native builds.

Do not apply `.tekton/task-bundle-test-*.yaml` manually for normal PR gating.
PaC matches authorized pull requests targeting `main` or `konflux/references/main` and creates those runs. Allowed target branches are configured in the matrix defaults.

## Updating the matrix and task bundles

Enable or disable entries with `enabled` in `config/task-bundle-tests/matrix.yaml`, retaining the upstream matrix
revision and supported architectures. Verify each prepared branch's Dockerfile,
lockfiles and dependency requirements before changing its parameters. Then run:

```bash
python3 scripts/render-task-bundle-tests.py
python3 scripts/render-task-bundle-tests.py --check
```

The renderer copies the embedded pipeline from
`.tekton/art-konflux-template-pull-request.yaml`, inserts source authentication,
and renders the checked-in native PipelineRuns and additional Component manifests.
It runs only during development; Konflux does not invoke it to orchestrate builds.
The original template files remain in place for ART automation.

The repository `renovate.json` allows Tekton dependency updates daily between
00:00 and 04:00 UTC, including updates to existing PR branches only within that
window (`updateNotScheduled: false`). This explicitly overrides MintMaker's
Saturday-only Tekton schedule. MintMaker's base checks run every four hours;
the window permits a daily scheduled check rather than guaranteeing an exact
execution time. See [MintMaker scheduling](https://konflux-ci.dev/docs/mintmaker/user/#scheduling)
and [Renovate's daily preset](https://docs.renovatebot.com/presets-schedule/#scheduledaily).

MintMaker's Tekton manager scans the rendered `.tekton` files too. Matching task
bundle references must change together with the original image template. Rerun
the renderer after changing the canonical template and commit its output in the
same PR. `--check` detects drift without modifying files.

## Verification

Run `python3 -m unittest discover -s scripts` and
`python3 scripts/render-task-bundle-tests.py --check` after changing source
selection or matrix parameters.

Check that each PR check uses its expected source branch, completes its supported
architecture builds, assembles the image index and publishes to the shared test
repository. Watch PaC queue and tenant quota usage during the first full matrix
run. A running or queued check is not a verified image build.

Required checks in GitHub branch protection are configured separately. This
change does not modify branch protection, IntegrationTestScenarios or ReleasePlans.
