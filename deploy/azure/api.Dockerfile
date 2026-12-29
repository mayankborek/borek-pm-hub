# API image of the main instance: the regular backend image with the SQL migrations and the
# command of the migration job. Build context: the repository root (supabase/ is outside backend/).
# BASE_IMAGE is the image built from backend/Dockerfile.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
COPY supabase/migrations /app/supabase/migrations
COPY deploy/azure/migrate.sh /app/migrate.sh
