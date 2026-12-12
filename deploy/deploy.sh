#!/usr/bin/env bash
# Deploy the latest main to one environment on the app server.
#
#   sudo bash /srv/cixci_repo/deploy/deploy.sh test
#   sudo bash /srv/cixci_repo/deploy/deploy.sh live
#
# Pulls the repo, copies it to /srv/cixci/<env> (the env file there is kept), builds the backend
# image once (celery and celery-beat use it) and the frontend, runs migrations, then starts only
# the containers whose image or settings changed. Redis is not restarted.
set -euo pipefail

ENV_NAME="${1:-}"
if [[ "$ENV_NAME" != "test" && "$ENV_NAME" != "live" ]]; then
  echo "usage: deploy.sh test|live" >&2
  exit 1
fi

REPO=/srv/cixci_repo
DEST="/srv/cixci/$ENV_NAME"
COMPOSE=(docker compose -f docker-compose.prod.yml --env-file "$ENV_NAME.env")
START=$SECONDS
step() { echo; echo "== $1 ($((SECONDS - START)) s)"; }

step "Pull"
git -C "$REPO" pull --ff-only
git -C "$REPO" log --oneline -1

step "Copy to $DEST"
rsync -a --exclude='.git' --exclude='node_modules' --exclude='backend/venv' --exclude='frontend/dist' "$REPO/" "$DEST/"

cd "$DEST"
step "Build"
DOCKER_BUILDKIT=1 "${COMPOSE[@]}" build

step "Migrate"
"${COMPOSE[@]}" run --rm --no-deps backend python manage.py migrate --noinput

step "Start"
"${COMPOSE[@]}" up -d --remove-orphans

step "Static files"
"${COMPOSE[@]}" exec -T backend python manage.py collectstatic --noinput | tail -1

step "Health"
for _ in $(seq 1 30); do
  status=$(docker inspect --format '{{.State.Health.Status}}' "cixci_backend_$ENV_NAME" 2>/dev/null || true)
  [[ "$status" == "healthy" ]] && break
  sleep 3
done
echo "backend: ${status:-unknown}"
docker image prune -f >/dev/null
echo "Done in $((SECONDS - START)) s"
[[ "${status:-}" == "healthy" ]]
