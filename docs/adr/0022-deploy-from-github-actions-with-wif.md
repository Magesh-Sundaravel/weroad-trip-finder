# 0022. Deploy from GitHub Actions with Workload Identity Federation

## Context
ADR-0013 deploys by hand with `gcloud run services replace`. A manual deploy drifts from what CI tested and depends on one person's machine. The deploy needs GCP credentials, and a stored service-account key would be a long-lived secret in GitHub.

## Decision
- `.github/workflows/deploy.yml` deploys after the `CI` workflow succeeds on a push to `main`, and can also be started by hand (`workflow_dispatch`).
- GitHub authenticates to GCP with Workload Identity Federation: short-lived tokens, no key stored. A dedicated deployer service account does the deploy; the runtime service account stays separate and only reads the secrets.
- Images are tagged with the commit SHA, never `latest`, so a revision always names the code it runs.
- `deploy/service.yaml` keeps its `YOUR_*` placeholders in git. The workflow fills them from repository variables and fails if one is left, so no project value is committed.
- After the deploy, the workflow calls the frontend health endpoint.

## Considered Options
- **Service-account key in a GitHub secret**: simple, but a long-lived credential that can leak and must be rotated.
- **Deploy on every push, without waiting for CI**: faster, but could ship what CI would reject.
- **Cloud Build trigger instead of Actions**: avoids federation, but moves the pipeline out of the repo and next to a second CI system.
- **Real project values committed in `service.yaml`**: no substitution step, but ties the repo to one project and breaks the placeholder test.

## Consequences
- A manual run deploys the selected ref without waiting for CI; it is for the owner only.
- A rollout restarts both containers (ADR-0013), so visitors lose their chat on every merge to `main`.
- One-time setup in GCP and in the repository variables is needed (docs/deploy.md); until it is done, the workflow fails at the authentication step.
- The workflow itself is not covered by tests; the smoke check is its only guard.
