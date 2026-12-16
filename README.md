# action-validate-gocd-pipelines

Validates GoCD pipelines with the GoCD config repo preflight API.

To use this in a new repository you'll need to add it to `gha-gocd-api` in security-as-code.
Open a PR like [this](https://github.com/getsentry/security-as-code/pull/286) one.

The action uploads each file that matches `gocd/*/*.yaml` in the working directory, such as `gocd/pipelines/foo.yaml` or `gocd/generated-pipelines/foo.yaml`. It does not upload `gocd/foo.yaml`, deeper files, or `.yml` files. It fails when no file matches, when the request fails, or when GoCD reports the pipelines as invalid.

The action runs `bin/validate-pipelines` with the runner's `python3` and `curl`. It installs no tools and does not run mise, so it does not read your repository's `mise.toml`.

## Inputs

| Input | Description |
| --- | --- |
| `configrepo` | The GoCD config repo ID, usually `{repo}__{branch}`, such as `getsentry__master`. |
| `gocd_access_token` | A GoCD access token. |
| `google_oidc_token` | A Google ID token for the IAP in front of GoCD. |

## Example Usage

```yaml
jobs:
    files-changed:
        name: files-changed
        runs-on: ubuntu-latest
        # Map a step output to a job output
        outputs:
            gocd: ${{ steps.changes.outputs.gocd }}
        steps:
          - name: Check for relevant file changes
            uses: getsentry/paths-filter@4512585405083f25c027a35db413c2b3b9006d50 # v2.11.1
            id: changes
            with:
              filters: |
                gocd:
                  - 'gocd/**'

    validate:
        if: needs.files-changed.outputs.gocd == 'true'
        needs: files-changed
        name: Validate GoCD Pipelines
        runs-on: ubuntu-latest

        # required for google auth
        permissions:
            contents: "read"
            id-token: "write"

        steps:
            - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
              with:
                persist-credentials: false
            - id: 'auth'
              uses: google-github-actions/auth@7c6bc770dae815cd3e89ee6cdf493a5fab2cc093 # v3.0.0
              with:
                workload_identity_provider: 'projects/868781662168/locations/global/workloadIdentityPools/prod-github/providers/github-oidc-pool'
                service_account: 'gha-gocd-api@sac-prod-sa.iam.gserviceaccount.com'
                token_format: 'id_token'
                id_token_audience: '610575311308-9bsjtgqg4jm01mt058rncpopujgk3627.apps.googleusercontent.com'
                id_token_include_email: true
            - uses: getsentry/action-validate-gocd-pipelines@5662a2b631d4e2aa1bfc21e878f9e131c31c40c1 # v1.0.0
              with:
                configrepo: chartcuterie__master
                gocd_access_token: ${{ secrets.GOCD_ACCESS_TOKEN }}
                google_oidc_token: ${{ steps.auth.outputs.id_token }}
```

## Development

`mise.toml` pins uv, and `mise.lock` records its checksums. uv downloads the Python that the tests use.

- `mise run setup`: install the pinned tools.
- `mise run test`: run `bin/validate-pipelines` against a fake `curl`, with the unittest tests in `tests/`. CI runs it.
