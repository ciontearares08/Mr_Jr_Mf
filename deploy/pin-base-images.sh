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

# Python edits the files, so the script works the same with GNU and BSD tools.
# It reads each FROM line, skips flags such as --platform=..., and leaves alone
# an image that has a digest or is an earlier stage ("FROM dev AS prod"). An
# image with a build argument in it cannot be pinned here, so it gets a warning.
python3 - apps/api/Dockerfile apps/sim/Dockerfile apps/web/Dockerfile deploy/llm/Dockerfile <<'EOF'
import json
import re
import subprocess
import sys

FROM = re.compile(r"^(FROM\s+(?:--\S+\s+)*)(\S+)(.*)$", re.IGNORECASE)
STAGE = re.compile(r"\s+AS\s+(\S+)", re.IGNORECASE)


def digest_of(image: str) -> str:
    # The digest of the multi-platform index, as docker pull uses it
    out = subprocess.run(
        ["docker", "buildx", "imagetools", "inspect", image,
         "--format", "{{json .Manifest}}"],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(out)["digest"]


for dockerfile in sys.argv[1:]:
    with open(dockerfile) as f:
        lines = f.read().split("\n")
    stages = set()
    for i, line in enumerate(lines):
        match = FROM.match(line)
        if not match:
            continue
        head, image, rest = match.groups()
        stage = STAGE.match(rest)
        if stage:
            stages.add(stage.group(1).lower())
        if "@" in image or image.lower() in stages:
            continue
        if "$" in image:
            print(f"warning: {dockerfile}:{i + 1}: not pinned, has a build argument: {image}")
            continue
        pinned = f"{image}@{digest_of(image)}"
        lines[i] = f"{head}{pinned}{rest}"
        print(f"{dockerfile}: {pinned}")
    with open(dockerfile, "w") as f:
        f.write("\n".join(lines))
EOF
