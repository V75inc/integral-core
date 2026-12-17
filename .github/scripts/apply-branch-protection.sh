#!/usr/bin/env bash
# Apply branch protection from .github/branch-protection.json
# Usage: apply-branch-protection.sh (prints desired configuration only)
#        apply-branch-protection.sh --apply (administrator-approved change)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
REPO="${GITHUB_REPOSITORY:-V75inc/integral-core}"
case "${1:-}" in
  "") apply=false ;;
  --apply) apply=true ;;
  *) echo "Expected --apply or no arguments" >&2; exit 2 ;;
esac
cd "$ROOT"
protection=$(python3 - <<'PYCFG'
import json, pathlib
cfg = json.loads(pathlib.Path(".github/branch-protection.json").read_text())
policy = cfg["protection"]
body = {
    "required_status_checks": policy["required_status_checks"],
    "enforce_admins": policy["enforce_admins"],
    "required_pull_request_reviews": policy["required_pull_request_reviews"],
    "restrictions": None,
    "required_linear_history": policy["required_linear_history"],
    "allow_force_pushes": policy["allow_force_pushes"],
    "allow_deletions": policy["allow_deletions"],
    "block_creations": False,
    "required_conversation_resolution": policy["required_conversation_resolution"],
    "lock_branch": False,
    "allow_fork_syncing": False,
}
print(json.dumps(body))
PYCFG
)
if [[ "$apply" == false ]]; then
  printf 'Proposed protection for %s (not applied):\n%s\n' "$REPO" "$protection"
  exit 0
fi

command -v gh >/dev/null 2>&1 || { echo "gh CLI required" >&2; exit 1; }
branches=$(python3 -c "import json, pathlib; print(' '.join(json.loads(pathlib.Path('.github/branch-protection.json').read_text())['branches']))")
for branch in $branches; do
  echo "Applying protection to ${REPO}@${branch}"
  gh api --method PUT "repos/${REPO}/branches/${branch}/protection" --input - <<<"$protection" >/dev/null
done
echo "Applied; verify active rules and status contexts with repository administrators."
