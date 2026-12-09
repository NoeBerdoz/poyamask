# Shared by the operator scripts: tool checks and confirmed absence. Sourced, not run.
#
# A step of an undo is skipped only when the target is confirmed absent: GitHub answers 404 on
# the exact endpoint, gcloud answers NOT_FOUND (or "deleted") when it describes the exact
# resource, or gcloud refuses to remove a binding because that member has no binding with that
# role. Anything else, a missing tool, a denied permission or an unknown error, stops the script.

# Stops before any change if a tool is missing.
require_tools() {
  local tool
  for tool in "$@"; do
    command -v "$tool" >/dev/null 2>&1 ||
      { echo "Missing $tool: install it or put it on PATH. Nothing was changed." >&2; exit 1; }
  done
}

# Returns 0 when GitHub answers 404 on the endpoint, 1 when it exists. Exits on any other error.
gh_absent() {
  local out
  if out=$(gh api "$1" 2>&1); then
    return 1
  fi
  if grep -q '(HTTP 404)' <<<"$out"; then
    return 0
  fi
  printf '%s\n' "$out" >&2
  exit 1
}

# Returns 0 when gcloud describes the resource as NOT_FOUND or deleted, 1 when it exists.
# Exits on any other error. Pass the describe command without --format.
gc_absent() {
  local out
  if out=$("$@" --format=json 2>&1); then
    jq -e '(.state == "DELETED") or (.deleted == true)' <<<"$out" >/dev/null 2>&1
    return
  fi
  if grep -q 'NOT_FOUND' <<<"$out"; then
    return 0
  fi
  printf '%s\n' "$out" >&2
  exit 1
}

# Runs a remove-iam-policy-binding command. Its only accepted failure is gcloud's own message
# that this member has no binding with this role (and condition).
unbind() {
  local out
  if out=$("$@" 2>&1); then
    return 0
  fi
  if grep -qE 'Policy bindings? with the specified principal(, role, and condition| and role) not found!' \
    <<<"$out"; then
    echo "notice: no such binding, skipped: ${*:2:5}"
    return 0
  fi
  printf '%s\n' "$out" >&2
  return 1
}
