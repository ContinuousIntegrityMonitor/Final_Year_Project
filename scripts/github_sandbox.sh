#!/usr/bin/env bash
# Install srt and what it needs on GitHub's check machine, and prove that a sandbox starts there.
#
#   scripts/github_sandbox.sh
#
# Only for a machine that is thrown away afterwards: it lifts Ubuntu's limits on user namespaces
# for every program. For your own computer see docs/decisions/ADR-018-updates-rollback-sandbox.md.
set -euo pipefail

if [[ ${1:-} == --help || ${1:-} == -h ]]; then
    sed -n '2,/^set -euo/{/^#/s/^# \{0,1\}//p}' "$0"
    exit 0
fi
[[ ${GITHUB_ACTIONS:-} == true ]] || { echo "this is only for GitHub's machines" >&2; exit 1; }

sudo apt-get update
sudo apt-get install -y bubblewrap socat ripgrep
sudo npm install -g @anthropic-ai/sandbox-runtime@0.0.84
sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0

show() {
    grep PRETTY_NAME /etc/os-release
    echo "bubblewrap: $(bwrap --version), srt: $(command -v srt)"
    echo "AppArmor profiles that name bwrap:"
    sudo grep -i bwrap /sys/kernel/security/apparmor/profiles || echo "  none"
    grep -rl bwrap /etc/apparmor.d 2>/dev/null || true
}

show
if srt -c true; then
    echo "the sandbox starts"
    exit 0
fi

# This profile lets bwrap itself use a user namespace, but takes every right from what it starts,
# and srt needs a second one inside.
echo "the sandbox does not start; removing the profile that limits what bwrap starts"
profiles=$(grep -rlE '^[[:space:]]*profile[[:space:]]+(unpriv_)?bwrap\b' /etc/apparmor.d || true)
for profile in $profiles; do
    echo "removing $profile"
    sudo apparmor_parser -R "$profile"
done
show
srt -c true || { echo "::error::srt cannot start a sandbox on this machine, see above"; exit 1; }
echo "the sandbox starts now, so that profile was the cause"
