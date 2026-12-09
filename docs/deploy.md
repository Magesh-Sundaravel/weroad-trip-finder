# Deploy

One Cloud Run service with two containers (frontend ingress, backend sidecar on localhost) and exactly one instance (ADR-0013). The definition is `deploy/service.yaml`. Run these by hand from the repo root; they need your own GCP project.

**Replace these placeholders before deploying:**

| Placeholder | Where | What |
| --- | --- | --- |
| `YOUR_GCP_PROJECT` | `deploy/service.yaml`, commands below | GCP project id |
| `YOUR_REGION` | `deploy/service.yaml`, commands below | Cloud Run and Artifact Registry region |
| `YOUR_REPO` | `deploy/service.yaml`, commands below | Artifact Registry repository name |
| `YOUR_TAG` | `deploy/service.yaml`, commands below | Image tag |
| `YOUR_SERVICE_ACCOUNT` | `deploy/service.yaml` | Runtime service account (needs Secret Manager Secret Accessor on both secrets) |
| `YOUR_ANTHROPIC_SECRET_NAME` | `deploy/service.yaml` | Secret Manager secret holding the Anthropic key |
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

No key is in the repo, the images or the service definition; the two secrets come from Secret Manager.
