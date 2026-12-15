# Native task bundle tests

The `task-bundle-test-cli-4-19` Component belongs to the existing
`art-konflux-template` Application in `ocp-art-tenant`.

Its Component source points to this repository so Pipelines as Code can reuse
this repository's webhook and report the build on template pull requests. The
PipelineRun explicitly clones `https://github.com/openshift-priv/oc` at
`art-openshift-4.19-assembly-test-dgk-openshift-enterprise-cli` and builds
the generated root `Dockerfile`. This ART-prepared branch contains the rebased
Dockerfile, ART parent image references, and dependency configuration. No changes
or webhook installation are required in the image repository.

## Provisioning

Apply the Component and private `art-konflux-template-images` ImageRepository once:

```bash
oc apply -f config/task-bundle-tests/cli-4.19.yaml
oc wait -n ocp-art-tenant --for=jsonpath='{.spec.containerImage}' component/task-bundle-test-cli-4-19 --timeout=120s
oc get serviceaccount build-pipeline-task-bundle-test-cli-4-19 -n ocp-art-tenant
oc secrets link build-pipeline-task-bundle-test-cli-4-19 components-namespace-pull openshift-release-dev-pull-secret reg-redhat-art-bot-pull-secret reg-redhat-art-bot-pull-secret-brew -n ocp-art-tenant --for=pull,mount
```

The image controller provisions the private
`quay.io/redhat-user-workloads/ocp-art-tenant/art-konflux-template-images`
repository and its registry credentials, then updates the Component output image.
Build Service creates the component service account and links its image credentials.
Link the shared pull credentials shown above for the prepared parent and builder
images. No credential values are stored here. Test outputs use the distinct
`task-bundle-test-cli-4-19-<template-PR-commit>` tag prefix.

`configure-pac-no-mr` reuses the existing PaC registration without generating
another onboarding PR. Mintmaker is disabled for this test Component because
the existing template Component already manages updates for this repository.

## Pull request builds

Commit `.tekton/task-bundle-test-cli-4-19.yaml` to a template pull request. PaC
matches every authorized pull request targeting main and creates the native
PipelineRun. Do not apply that file directly for normal PR gating.

The build uses the prepared branch's vendored dependencies with hermetic mode,
the standard x86_64 worker, and the existing clone/build/scan task graph. This
trial is temporarily x86_64-only while source authentication and checkout are
verified. Restore aarch64, ppc64le, and s390x after the trial works.
The prepared branch is resolved when cloning; its resolved commit is recorded in the task
results and provenance. Output tags include the template PR commit and expire
after five days. Source authentication uses a GitHub App installation token
generated at runtime by `github-app-source-auth`.

The `art-source-github-app` credential Secret must already exist in the tenant;
see [GitHub App source authentication](../custom-tasks/github-app-source-auth.md)
for its required keys. Only the authentication task mounts that Secret and runs
as the existing `konflux-bot-0` service account. The clone and build tasks retain
the component's build service account.

The authentication task runs after `init`. It creates a unique, TaskRun-owned
checkout Secret and returns only its name. The `git-auth` workspace references
`$(tasks.generate-source-auth.results.secret-name)`, so clone and prefetch mount
the generated credentials without the key or token appearing in PipelineRun
parameters or results. Checkout waits for authentication to finish. No new RBAC
or service accounts are required.

The PipelineRun deliberately retains an embedded pipelineSpec to preserve the
format consumed by ART automation. Keep matching bundle references synchronized
between this test file and the original image template in every task bundle
update PR. A change confined to the original template will not change the bundle
versions exercised by this test.

## Verification

Confirm the build appears under the new Component, clones the prepared OCP 4.19
CLI branch in openshift-priv/oc, completes the image build and checks, and pushes
to `art-konflux-template-images` with the test-specific tag prefix. Once the check
has run successfully, it can be selected as a required check in GitHub branch
protection. This PR does not change branch protection or add an
IntegrationTestScenario or ReleasePlan.
