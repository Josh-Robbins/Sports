#!/usr/bin/env bash
set -euo pipefail

if [ "${1:-}" = "" ]; then
  echo "Usage: $0 /home/dev/backups/docker-host/<timestamp> [--force]" >&2
  exit 1
fi

backup_dir="$1"
force_flag="${2:-}"

if [ ! -d "${backup_dir}" ]; then
  echo "Backup directory not found: ${backup_dir}" >&2
  exit 1
fi

if [ "${force_flag}" != "--force" ]; then
  echo "Refusing to restore without --force" >&2
  exit 1
fi

stop_stack() {
  local path="$1"
  local compose_file="$2"

  if [ ! -d "${path}" ]; then
    return
  fi

  if [ "${compose_file}" = "docker-compose.yml" ]; then
    (cd "${path}" && docker compose down)
  else
    (cd "${path}" && docker compose -f "${compose_file}" down)
  fi
}

start_stack() {
  local path="$1"
  local compose_file="$2"

  if [ ! -d "${path}" ]; then
    return
  fi

  if [ "${compose_file}" = "docker-compose.yml" ]; then
    (cd "${path}" && docker compose up -d)
  else
    (cd "${path}" && docker compose -f "${compose_file}" up -d)
  fi
}

echo "Stopping Docker stacks before restore"
stop_stack "/home/dev/apps/official-cbb" "compose.prod.yaml"
stop_stack "/opt/sites/covalentdesigns" "docker-compose.yml"
stop_stack "/opt/traefik" "docker-compose.yml"

for archive in "${backup_dir}"/binds/*.tar.gz; do
  [ -e "${archive}" ] || continue
  echo "Restoring bind archive ${archive}"
  sudo tar -C / -xzf "${archive}"
done

for archive in "${backup_dir}"/volumes/*.tar.gz; do
  [ -e "${archive}" ] || continue
  volume_name="$(basename "${archive}" .tar.gz)"
  echo "Restoring volume ${volume_name}"
  docker volume rm -f "${volume_name}" >/dev/null 2>&1 || true
  docker volume create "${volume_name}" >/dev/null
  docker run --rm \
    -v "${volume_name}:/target" \
    -v "${backup_dir}/volumes:/backup:ro" \
    alpine:3.22 \
    sh -c "cd /target && tar -xzf \"/backup/${volume_name}.tar.gz\""
done

echo "Starting Docker stacks after restore"
start_stack "/opt/traefik" "docker-compose.yml"
start_stack "/opt/sites/covalentdesigns" "docker-compose.yml"
start_stack "/home/dev/apps/official-cbb" "compose.prod.yaml"

echo "Restore complete from ${backup_dir}"
