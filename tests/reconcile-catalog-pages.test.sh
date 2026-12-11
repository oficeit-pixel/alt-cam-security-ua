#!/usr/bin/env bash
# No network: real Git fixture + fake GitHub CLI.
set -euo pipefail
script="$(cd "$(dirname "$0")/.." && pwd)/scripts/reconcile-catalog-pages.sh"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/bin"
export QA_ROOT="$tmp" GITHUB_REF=refs/heads/main GITHUB_REPOSITORY=fixture/altcam GH_TOKEN=test-only
cat >"$tmp/bin/gh" <<'MOCK'
#!/usr/bin/env bash
set -eu
printf '%s\n' "$*" >>"$QA_ROOT/requests"
case "$1:$2" in
  api:--method)
    if [[ " $* " == *" status=success "* ]]; then
      [[ ! -f "$QA_ROOT/api-error" ]] || exit 22
      cat "$QA_ROOT/deployed"
    else
      cat "$QA_ROOT/active"
    fi ;;
  workflow:run)
    [[ "$*" == "workflow run pages.yml --repo fixture/altcam --ref main" ]]
    [[ ! -f "$QA_ROOT/dispatch-error" ]] || exit 23
    touch "$QA_ROOT/dispatched"
    ;;
  *) exit 99 ;;
esac
MOCK
chmod +x "$tmp/bin/gh"
export PATH="$tmp/bin:$PATH"
git init -q --bare "$tmp/origin"
git -C "$tmp/origin" symbolic-ref HEAD refs/heads/main
git init -q -b main "$tmp/source"
cd "$tmp/source"
git config user.email qa@example.invalid
git config user.name QA
git remote add origin "$tmp/origin"
mkdir feeds
echo 108 >catalog-data.js
echo 108 >feeds/meta-catalog.csv
git add .
git commit -qm base
git push -q origin main
git rev-parse HEAD >"$tmp/deployed"
printf 0 >"$tmp/active"
git clone -q --depth=1 "file://$tmp/origin" "$tmp/runner"
cd "$tmp/runner"
check_no_dispatch() { [[ ! -e "$tmp/dispatched" ]]; }
must_fail() { if bash "$script"; then echo 'Expected failure' >&2; return 1; fi; }

GITHUB_REF=refs/heads/feature bash "$script"
[[ ! -e "$tmp/requests" ]]
echo 'PASS feature branches make no requests'
bash "$script"; check_no_dispatch
echo 'PASS already deployed catalog'
echo note >"$tmp/source/docs.txt"
git -C "$tmp/source" add .
git -C "$tmp/source" commit -qm 'unrelated update'
git -C "$tmp/source" push -q origin main
bash "$script"; check_no_dispatch
echo 'PASS unrelated main update'

echo 113 >"$tmp/source/feeds/meta-catalog.csv"
git -C "$tmp/source" commit -qam 'catalog push'
git -C "$tmp/source" push -q origin main
touch "$tmp/dispatch-error"
must_fail; check_no_dispatch
rm "$tmp/dispatch-error"
bash "$script"; [[ -e "$tmp/dispatched" ]]
echo 'PASS failed dispatch recovers with no additional supplier changes'
rm "$tmp/dispatched"
echo 1 >"$tmp/active"
bash "$script"; check_no_dispatch
echo 'PASS same revision already building'
echo 0 >"$tmp/active"
git clone -q --depth=1 "file://$tmp/origin" "$tmp/fresh-runner"
old_sha="$(cat "$tmp/deployed")"
cd "$tmp/fresh-runner"
! git cat-file -e "$old_sha^{commit}" 2>/dev/null
bash "$script"; [[ -e "$tmp/dispatched" ]]
git cat-file -e "$old_sha^{commit}"
echo 'PASS shallow runner retrieves the previously deployed revision'
rm "$tmp/dispatched"
git -C "$tmp/source" rev-parse HEAD >"$tmp/deployed"
bash "$script"; check_no_dispatch
echo 'PASS confirmed successful publication prevents another dispatch'

touch "$tmp/api-error"
must_fail; check_no_dispatch
rm "$tmp/api-error"
: >"$tmp/deployed"
must_fail; check_no_dispatch
printf 'invalid\n' >"$tmp/deployed"
must_fail; check_no_dispatch
echo 'PASS API or invalid/missing deployment state fails without publication'
