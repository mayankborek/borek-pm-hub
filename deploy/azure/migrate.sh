#!/bin/sh
# What the migration job borek-pm-hub-migrate runs before every rollout. Stops at the first error.
set -e
alembic upgrade head
python -m scripts.apply_sql_migrations
python -m scripts.bootstrap_users
