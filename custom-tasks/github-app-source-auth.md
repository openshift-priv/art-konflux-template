# GitHub App source authentication

This task mints a GitHub App installation token with `contents: read` access to
one repository and creates an immutable Kubernetes Secret containing
`.gitconfig` and `.git-credentials`. The only Tekton result is `secret-name`.

The generated Secret has a TaskRun owner reference. Kubernetes removes it when
the TaskRun is deleted; completion alone does not delete it. The GitHub token
expires after one hour. Run authentication immediately before source checkout.

## Prerequisites

The GitHub App installation must already have Contents read access to the source
repository. Store the credentials in the task's namespace:

```bash
oc create secret generic art-source-github-app -n ocp-art-tenant \
  --from-literal=app-id='<APP_ID>' \
  --from-literal=installation-id='<INSTALLATION_ID>' \
  --from-file=private-key.pem=/path/to/app-private-key.pem
```

Keep the actual credentials out of repository YAML. The mounted app Secret must
contain `app-id`, `installation-id`, and `private-key.pem`.

## Service account and permissions

Use the existing `konflux-bot-0` account in `ocp-art-tenant`. Its existing
`appstudio-admin-user-actions` RoleBinding grants Secret creation. No new
ServiceAccount, Role, or RoleBinding is supplied by this change.

The implementation only POSTs a new Secret; it does not read, list, patch, or
replace Secrets through the Kubernetes API. Kubernetes mounts the app credential
Secret into the helper pod. If `secret-name` names an existing object, the task
fails instead of modifying it. Without that parameter Kubernetes generates a
unique name. Kubernetes RBAC cannot restrict Secret creation by name prefix.

## Run the task

After the app credential Secret is present, copy
`custom-tasks/examples/github-app-source-auth.yaml` into `.tekton/` in a test PR.
PaC resolves the local Task through the `pipelinesascode.tekton.dev/task`
annotation and inlines it into the PipelineRun. No standalone Task or TaskRun
creation permission is required for the user opening that PR. The example is
kept outside `.tekton/` so adding this reusable task does not activate it.

The example uses `konflux-bot-0`. A PipelineRun can select that account only for
the authentication task, while keeping its normal build account:

```yaml
spec:
  taskRunSpecs:
  - pipelineTaskName: generate-source-auth
    serviceAccountName: konflux-bot-0
```

Use the returned Secret name for the consumer's Git auth mount. If a consumer
requires a name known before the helper runs, supply a unique `secret-name` and
bind that same name to its auth workspace. Do not use one shared name across
concurrent runs or retries. An existing Secret is never overwritten.

This PR adds the reusable task only. It does not change the CLI gate PipelineRun
or wire the generated Secret into its existing clone workspace.

## Credential handling

The private key is mounted read-only only into the helper step. It signs the JWT
using OpenSSL; the key contents, JWT, installation token, and Kubernetes token
are never passed as command-line arguments. API credentials are sent in HTTPS
headers. Redirects are rejected and response bodies are never logged, including
on HTTP failures. Signing stderr is captured and omitted from error messages.
Unexpected errors fail with a fixed message instead of a traceback.

Token-bearing data is submitted directly to the Kubernetes API from memory.
It is not written to Tekton results, termination messages, a source workspace,
or an OCI artifact. Logs contain only a fixed success message or sanitized
failure diagnostics. The Git configuration enables path-specific credential
matching. Kubernetes users with Secret-read permission can still read the
created credentials; standard namespace access controls remain applicable.

## Checks

The tests use temporary RSA keys and synthetic credential sentinels. They cover
JWT signing, repository scoping, Secret ownership, redirect rejection, and
credential-free output on success, API errors, signer failures, and unexpected
exceptions. In a virtual environment with PyYAML installed, run:

```bash
python -m unittest discover -s custom-tasks/tests -p 'test_github_app_source_auth.py' -v
```

A live token request and private checkout require the actual app credential
Secret and are not part of the synthetic tests.
