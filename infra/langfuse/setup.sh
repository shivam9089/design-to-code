#!/usr/bin/env sh
# Writes infra/langfuse/.env with random secrets and project API keys (once; never overwrites).
# The same LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY must be in the repo-root .env for the backend.
set -eu
cd "$(dirname "$0")"
if [ -f .env ]; then echo "infra/langfuse/.env exists; keeping it."; exit 0; fi
r() { openssl rand -hex "$1"; }
umask 077
cat > .env <<ENV
LF_POSTGRES_PASSWORD=$(r 16)
LF_CLICKHOUSE_PASSWORD=$(r 16)
LF_MINIO_PASSWORD=$(r 16)
LF_REDIS_PASSWORD=$(r 16)
LF_SALT=$(r 16)
LF_ENCRYPTION_KEY=$(r 32)
LF_NEXTAUTH_SECRET=$(r 32)
LF_USER_PASSWORD=$(r 12)
LANGFUSE_PUBLIC_KEY=pk-lf-$(r 16)
LANGFUSE_SECRET_KEY=sk-lf-$(r 16)
ENV
echo "Wrote infra/langfuse/.env (login: admin@d2c.local, password: LF_USER_PASSWORD in that file)."
