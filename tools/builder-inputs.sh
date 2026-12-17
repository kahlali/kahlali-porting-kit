# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
#
# Sourced by kahlali-build and tools/doctor.sh. Tells whether the local builder image was built from *this* copy of the
# kit: kahlali-build stores a hash of the image's inputs (Dockerfile, .dockerignore and every file the Dockerfile COPYs,
# so template/, the builder scripts, versions.env and brand.toml) as an image label and compares it on each run.
# Host side only: bash 3.2, POSIX tools, no docker build, no network.

BUILDER_LABEL="kahlali.port.builder-inputs"

_bi_hash() {   # stdin -> one word
  local out
  if command -v sha256sum >/dev/null 2>&1; then out="$(sha256sum)"
  elif command -v shasum >/dev/null 2>&1; then out="$(shasum -a 256)"
  else out="$(cksum | tr ' ' '-')"; fi
  printf '%s' "${out%% *}"
}

# "SRC<TAB>DEST" for each file or directory the Dockerfile COPYs (one-line COPY, no flags: tests/test_stale_image.py)
builder_copies() {   # builder_copies KIT
  local words n i
  while read -r -a words; do
    n=${#words[@]}
    i=1; while [ $i -lt $((n - 1)) ]; do printf '%s\t%s\n' "${words[$i]}" "${words[$((n - 1))]}"; i=$((i + 1)); done
  done < <(grep '^COPY ' "$1/builder/Dockerfile")
}

# Every input file, sorted, relative to the kit. The skipped names are the ones in .dockerignore.
builder_input_files() {   # builder_input_files KIT
  ( cd "$1" || exit 1
    { printf '%s\n' .dockerignore builder/Dockerfile
      builder_copies . | while IFS="$(printf '\t')" read -r src _; do
        find "$src" \( -name __pycache__ -o -name dist -o -name .kahlali-build -o -name .DS_Store \) -prune -o -type f -print
      done
    } | LC_ALL=C sort -u )
}

builder_inputs_id() {   # builder_inputs_id KIT -> hash (empty: could not be computed)
  ( cd "$1" 2>/dev/null && [ -f builder/Dockerfile ] || exit 0
    builder_input_files . | while IFS= read -r f; do printf '%s %s\n' "$(_bi_hash < "$f")" "$f"; done | _bi_hash )
}

# builder_image_state IMAGE ID -> current | other (built from different files) | unlabelled (built before this check
# existed, or not by kahlali-build) | unknown (nothing to compare). The image must exist.
builder_image_state() {
  local labels
  [ -n "$2" ] || { echo unknown; return 0; }
  labels="$(docker image inspect "$1" --format '{{json .Config.Labels}}' 2>/dev/null)" || labels=""
  case "$labels" in
    *"\"$BUILDER_LABEL\":\"$2\""*) echo current ;;
    *"\"$BUILDER_LABEL\":"*) echo other ;;
    *) echo unlabelled ;;
  esac
}
