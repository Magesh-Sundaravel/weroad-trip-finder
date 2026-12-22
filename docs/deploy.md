# Deploy

One Cloud Run service with two containers (frontend ingress, backend sidecar on localhost) and exactly one instance (ADR-0013). The definition is `deploy/service.yaml`. Run these by hand from the repo root; they need your own GCP project.

**Replace these placeholders before deploying:**

| Placeholder | Where | What |
| --- | --- | --- |
| `YOUR_GCP_PROJECT` | `deploy/service.yaml`, commands below | GCP project id |
| `YOUR_REGION` | `deploy/service.yaml`, commands below | Cloud Run and Artifact Registry region |
| `YOUR_REPO` | `deploy/service.yaml`, commands below | Artifact Registry repository name |
| `YOUR_TAG` | `deploy/service.yaml`, commands below | Image tag |
| `YOUR_SERVICE_ACCOUNT` | `deploy/service.yaml` | Runtime service account (needs Secret Manager Secret Accessor on all three secrets) |
| `YOUR_ANTHROPIC_SECRET_NAME` | `deploy/service.yaml` | Secret Manager secret holding the Anthropic key |
| `YOUR_DATABASE_SECRET_NAME` | `deploy/service.yaml` | Secret Manager secret holding the Neon connection string |
| `YOUR_LANGFUSE_SECRET_NAME` | `deploy/service.yaml` | Secret Manager secret holding the Langfuse secret key |
| `YOUR_LANGFUSE_PUBLIC_KEY` | `deploy/service.yaml` | Langfuse public key (`pk-lf-...`) |
| `trip-finder` | `deploy/service.yaml` `metadata.name`, commands below | Service name (change if you like) |
| `<LIVE_APP_URL>` | `README.md` | URL printed by the deploy |
| `<LANGFUSE_PROJECT_URL>` | `README.md` | Your Langfuse project |
| `<SHARED_TRACE_URL>` | `README.md` | A trace shared publicly from Langfuse |

```bash
IMAGES=YOUR_REGION-docker.pkg.dev/YOUR_GCP_PROJECT/YOUR_REPO

# once: secrets (paste the value on stdin; never commit it)
gcloud secrets create YOUR_ANTHROPIC_SECRET_NAME --project YOUR_GCP_PROJECT --data-file=-
gcloud secrets create YOUR_LANGFUSE_SECRET_NAME --project YOUR_GCP_PROJECT --data-file=-
gcloud secrets create YOUR_DATABASE_SECRET_NAME --project YOUR_GCP_PROJECT --data-file=-   # see "Database (Neon)"

# build and push both images
docker build -f backend/Dockerfile -t $IMAGES/trip-finder-backend:YOUR_TAG .
docker build -f frontend/Dockerfile -t $IMAGES/trip-finder-frontend:YOUR_TAG .
docker push $IMAGES/trip-finder-backend:YOUR_TAG
docker push $IMAGES/trip-finder-frontend:YOUR_TAG

# deploy
gcloud run services replace deploy/service.yaml --project YOUR_GCP_PROJECT --region YOUR_REGION

# once: allow public access to the frontend (the backend has no URL)
gcloud run services add-iam-policy-binding trip-finder --project YOUR_GCP_PROJECT --region YOUR_REGION \
  --member=allUsers --role=roles/run.invoker
```

No key is in the repo, the images or the service definition; the three secrets come from Secret Manager.

## Database (Neon)

Postgres runs on [Neon](https://neon.com) (ADR-0025). Do this once, **before** deploying:

1. Create a Neon project in an EU region, then link it. This writes `DATABASE_URL` to your git-ignored local settings:

   ```bash
   npm i -g neon@latest && neon login
   neon init --no-config --no-agent-setup --org-id YOUR_NEON_ORG --project-id YOUR_NEON_PROJECT
   ```

2. Load the data:

   ```bash
   PYTHONPATH=backend uv run python -m store.ingest   # "Ingested 50 trips, 1504 search chunks"
   ```

3. Copy the connection string into a secret without showing it, and let the runtime service account read it:

   ```bash
   printf %s "$(neon connection-string --pooled)" | gcloud secrets create YOUR_DATABASE_SECRET_NAME --project YOUR_GCP_PROJECT --data-file=-
   gcloud secrets add-iam-policy-binding YOUR_DATABASE_SECRET_NAME --project YOUR_GCP_PROJECT \
     --member=serviceAccount:YOUR_SERVICE_ACCOUNT@YOUR_GCP_PROJECT.iam.gserviceaccount.com --role=roles/secretmanager.secretAccessor
   ```

After a change to `data/` or the embedding model, run step 2 again and restart the service. If Neon can't be reached, the app uses the JSON files and the keyword search, and logs "Postgres unavailable".

## Automatic deploy (GitHub Actions)

`.github/workflows/deploy.yml` deploys after `CI` passes on `main`, or by hand from the Actions tab (ADR-0022). Do the "once" steps above first (secrets, first manual deploy, public access), then this one-time setup. Replace the uppercase values.

```bash
PROJECT=YOUR_GCP_PROJECT
REPO=YOUR_GITHUB_OWNER/YOUR_GITHUB_REPO   # for example Magesh-Sundaravel/weroad-trip-finder
PROJECT_NUMBER=$(gcloud projects describe $PROJECT --format='value(projectNumber)')

# deployer service account (separate from the runtime one)
gcloud iam service-accounts create trip-finder-deployer --project $PROJECT
DEPLOYER=trip-finder-deployer@$PROJECT.iam.gserviceaccount.com
for ROLE in roles/run.admin roles/artifactregistry.writer; do
  gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$DEPLOYER --role=$ROLE
done
# lets the deployer start the service as the runtime account
gcloud iam service-accounts add-iam-policy-binding YOUR_SERVICE_ACCOUNT@$PROJECT.iam.gserviceaccount.com \
  --project $PROJECT --member=serviceAccount:$DEPLOYER --role=roles/iam.serviceAccountUser

# workload identity pool and provider, limited to this repository
gcloud iam workload-identity-pools create github --project $PROJECT --location=global
gcloud iam workload-identity-pools providers create-oidc github-actions --project $PROJECT --location=global \
  --workload-identity-pool=github --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping=google.subject=assertion.sub,attribute.repository=assertion.repository \
  --attribute-condition="assertion.repository=='$REPO'"
gcloud iam service-accounts add-iam-policy-binding $DEPLOYER --project $PROJECT \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/$REPO"

# the value for WIF_PROVIDER below
echo "projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/providers/github-actions"
```

Then add these as **repository variables** (GitHub: Settings → Secrets and variables → Actions → Variables). None is a secret, so they are variables, not secrets.

| Variable | Value |
| --- | --- |
| `GCP_PROJECT`, `GCP_REGION`, `AR_REPO` | same as the placeholders above |
| `RUNTIME_SERVICE_ACCOUNT` | the runtime account's name, without `@project...` |
| `ANTHROPIC_SECRET_NAME`, `DATABASE_SECRET_NAME`, `LANGFUSE_SECRET_NAME` | the three Secret Manager secret names |
| `LANGFUSE_PUBLIC_KEY` | `pk-lf-...` |
| `WIF_PROVIDER` | the path printed by the last command |
| `DEPLOYER_SERVICE_ACCOUNT` | `trip-finder-deployer@YOUR_GCP_PROJECT.iam.gserviceaccount.com` |

## Cost guard operations

The limits themselves are listed in the README ("Cost guard").

**Turn the assistant off on the live deploy** by updating the backend container's env var (this starts a new revision, so the daily counters reset):

```bash
gcloud run services update trip-finder --project YOUR_GCP_PROJECT --region YOUR_REGION \
  --container backend --update-env-vars ASSISTANT_ENABLED=false
```

**Where each protection holds**

- **Session limit:** a UX cap per conversation. It resets on page refresh (Streamlit creates a new session), so it is not a security control.
- **Daily turn and cost limits:** the real budget protection. They live on the server, so refreshing or opening new tabs doesn't reset them. They reset at UTC midnight and on server restart (in-memory, max instances = 1). Turns in flight at the same time can overshoot a limit slightly.
- **Anthropic Console spend limit:** the final hard cap, independent of the app. Set one.
- **Known gaps / next steps:** a per-IP rate limit; counters in Redis for multi-instance deploys.
