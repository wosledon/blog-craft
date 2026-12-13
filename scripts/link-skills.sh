#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source="$root/skills"
dest="$root/.agents/skills"

if [ ! -d "$source" ]; then
  echo "skills directory not found: $source" >&2
  exit 1
fi

mkdir -p "$dest"

for dir in "$source"/*/; do
  name="$(basename "$dir")"
  target="$dest/$name"
  if [ -L "$target" ]; then
    rm "$target"
  elif [ -e "$target" ]; then
    echo "Skipping non-link path: $target" >&2
    continue
  fi
  ln -s "../../skills/$name" "$target"
  echo "Linked $name"
done
