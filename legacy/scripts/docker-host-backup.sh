#!/usr/bin/env bash
set -euo pipefail

umask 077

backup_root="${BACKUP_ROOT:-/home/dev/backups/docker-host}"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
target_dir="${backup_root}/${timestamp}"
binds_dir="${target_dir}/binds"
volumes_dir="${target_dir}/volumes"
metadata_dir="${target_dir}/metadata"

bind_paths=(
  "/opt/traefik"
  "/opt/sites"
  "/home/dev/apps"
)

mkdir -p "${binds_dir}" "${volumes_dir}" "${metadata_dir}"

echo "Creating Docker host backup in ${target_dir}"

docker ps -a --format '{{json .}}' > "${metadata_dir}/containers.ndjson"
docker volume ls --format '{{.Name}}' > "${metadata_dir}/volumes.txt"
docker network ls --format '{{json .}}' > "${metadata_dir}/networks.ndjson"

if docker ps -aq >/dev/null 2>&1 && [ -n "$(docker ps -aq)" ]; then
  docker inspect $(docker ps -aq) > "${metadata_dir}/container-inspect.json"
fi

if docker volume ls -q >/dev/null 2>&1 && [ -n "$(docker volume ls -q)" ]; then
  docker volume inspect $(docker volume ls -q) > "${metadata_dir}/volume-inspect.json"
fi

for bind_path in "${bind_paths[@]}"; do
  if [ ! -e "${bind_path}" ]; then
    continue
  fi

  archive_name="$(echo "${bind_path}" | sed 's#^/##; s#/#-#g').tar.gz"
  echo "Backing up bind path ${bind_path}"
  sudo tar -C / -czf - "${bind_path#/}" > "${binds_dir}/${archive_name}"
done

while IFS= read -r volume_name; do
  [ -n "${volume_name}" ] || continue
  echo "Backing up volume ${volume_name}"
  docker run --rm \
    -v "${volume_name}:/source:ro" \
    -v "${volumes_dir}:/backup" \
    alpine:3.22 \
    sh -c "cd /source && tar -czf \"/backup/${volume_name}.tar.gz\" ."
done < "${metadata_dir}/volumes.txt"

(cd "${target_dir}" && find . -type f ! -name 'SHA256SUMS' -print0 | sort -z | xargs -0 sha256sum) > "${target_dir}/SHA256SUMS"
ln -sfn "${target_dir}" "${backup_root}/latest"

echo "Backup complete: ${target_dir}"
