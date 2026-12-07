#!/usr/bin/env bash
# Pins every base image in the Dockerfiles to its current digest (S4-36
# follow-up 13), so a build always starts from the same image, even if
# someone pushes a new image under the same tag.
#
#   FROM python:3.13-slim-trixie AS prod
# becomes
#   FROM python:3.13-slim-trixie@sha256:... AS prod
#
# Run from the repo root on a machine with Docker (Cloud Shell has it):
#   bash deploy/pin-base-images.sh
# Lines that already have a digest are left alone. After that, Dependabot
# keeps the tags and digests up to date (.github/dependabot.yml).
set -euo pipefail

cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

for dockerfile in apps/api/Dockerfile apps/sim/Dockerfile apps/web/Dockerfile; do
    # Only FROM lines with a registry image and no digest yet, not
    # "FROM dev AS prod". grep finds nothing in a file that is already pinned.
    { grep -E '^FROM [^ @]+:[^ @]+ ' "${dockerfile}" || true; } | awk '{print $2}' | sort -u |
        while read -r image; do
            # The digest of the multi-platform index, as docker pull uses it
            digest="$(docker buildx imagetools inspect "${image}" --format '{{json .Manifest}}' |
                python3 -c 'import json, sys; print(json.load(sys.stdin)["digest"])')"
            sed -i "s|^FROM ${image} |FROM ${image}@${digest} |" "${dockerfile}"
            echo "${dockerfile}: ${image}@${digest}"
        done
done
