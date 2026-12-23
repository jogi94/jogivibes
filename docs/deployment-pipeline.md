# Cloud Run deployment

The workflow at .github/workflows/deploy.yml builds and deploys on pushes to
staging and main once the repository variable DEPLOY_ENABLED is set to true.
Each branch uses its corresponding GitHub environment.

## One-time setup

1. In Google Cloud, configure a Workload Identity Federation pool and GitHub
   OIDC provider for each project. Restrict trust to this repository and the
   intended environment. Create a deployment service account per project and
   grant the federated principal permission to impersonate it.
2. Grant each identity the permissions needed for Cloud Run source deployment,
   Cloud Build and Artifact Registry, and permission to act as the Cloud Run
   runtime service account. Configure the Cloud Build service account permissions
   required by your project.
3. In GitHub Settings → Environments, create staging and production. Restrict
   deployment branches to staging and main respectively. Enable required reviewers
   for production if supported by your GitHub plan.
4. Set these environment variables in each environment:
   - GCP_WORKLOAD_IDENTITY_PROVIDER: full provider resource name
   - GCP_SERVICE_ACCOUNT: deployment service account email
   - GCP_PROJECT_ID: jogi-vibes-staging or jogi-vibes-production
   - CLOUD_RUN_SERVICE: jogivibes-staging or jogivibes-production
   - GCP_REGION: asia-south1
5. Set repository Actions variable DEPLOY_ENABLED to true after configuration.
   Check the first workflow run in Actions.

## Release

1. Merge reviewed changes into develop.
2. Promote the reviewed commit to staging and push. The workflow deploys to
   jogivibes-staging.
3. Check the staging service and the user-facing enquiry link.
4. Promote that same commit to main and push. Approve the production environment
   deployment when prompted. The workflow deploys to jogivibes-production.
5. Check the Cloud Run revision and production enquiry link. Roll back by
   routing traffic to the previous healthy Cloud Run revision if needed.

The workflow builds from source separately in each project. Database migrations
are managed separately and must be reviewed before releases that change schemas.
