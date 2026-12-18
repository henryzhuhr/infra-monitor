#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
for tool in git yamllint shellcheck ruff ruby; do
    if ! command -v "$tool" >/dev/null; then
        echo "[ERROR] Missing $tool. See CONTRIBUTING.md for installation instructions" >&2
        exit 1
    fi
done

# Include new files but skip private configuration ignored by Git.
files=$(mktemp)
trap 'rm -f "$files"' EXIT
git ls-files -z --cached --others --exclude-standard > "$files"
yaml=()
shell=()
python=()
while IFS= read -r -d '' file; do
    [[ -f "$file" ]] || continue
    case "$file" in
        *.yaml|*.yml|*.yaml.example|*.yml.example|.yamllint) yaml+=("$file") ;;
        *.sh) shell+=("$file") ;;
        *.py) python+=("$file") ;;
        *.rb) ruby -c "./$file" ;;
    esac
done < "$files"

echo "[INFO] Checking YAML, Shell and Python"
yamllint --strict -c .yamllint -- "${yaml[@]}"
shellcheck -- "${shell[@]}"
ruff check --no-cache -- "${python[@]}"
