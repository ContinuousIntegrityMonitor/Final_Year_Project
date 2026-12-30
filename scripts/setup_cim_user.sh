#!/usr/bin/env bash
# Run CIM as its own Linux user, so that the agent cannot approve things or edit CIM's records.
#
#   sudo scripts/setup_cim_user.sh <the user the agent runs as>
#
# Needs CIM in /opt/cim (a virtual environment owned by root) and srt for all users. Afterwards:
#   the agent starts a server with   sudo -n -u cim /opt/cim/bin/cim-server <server id>
#   you approve with your password   sudo -k -u cim /opt/cim/bin/cim mcp-version <server id>
# See docs/decisions/ADR-018-updates-rollback-sandbox.md for what this does not cover.
set -euo pipefail

agent=${1:?usage: setup_cim_user.sh <user>}
if [[ $agent == --help || $agent == -h ]]; then
    sed -n '2,/^set -euo/{/^#/s/^# \{0,1\}//p}' "$0"
    exit 0
fi
cim=/opt/cim/bin/cim

[[ $EUID -eq 0 ]] || { echo "run this with sudo" >&2; exit 1; }
[[ $agent =~ ^[a-z_][a-z0-9_-]*$ ]] || { echo "not a plain user name: $agent" >&2; exit 1; }
[[ $agent != root ]] || { echo "the agent must not run as root" >&2; exit 1; }
id "$agent" >/dev/null
[[ -x $cim ]] || { echo "install CIM in /opt/cim first" >&2; exit 1; }
loose=$(find /opt/cim \( ! -user root -o -perm /022 \) ! -type l -print -quit)
[[ -z $loose ]] || { echo "someone other than root can change $loose" >&2; exit 1; }

# With password-free sudo the agent can become root, and nothing here would help.
if runuser -u "$agent" -- sudo -k -n true 2>/dev/null; then
    echo "$agent can use sudo without a password: change that first" >&2
    exit 1
fi

id cim >/dev/null 2>&1 || useradd --system --home-dir /var/lib/cim --shell /usr/sbin/nologin cim
install -d -o cim -g cim -m 0700 /var/lib/cim
install -d -o root -g root -m 0755 /etc/cim
if [[ ! -e /etc/cim/cim.toml ]]; then
    printf '[store]\npath = "/var/lib/cim/store.sqlite"\n' >/etc/cim/cim.toml
    chmod 0644 /etc/cim/cim.toml
fi
# Keys for servers, one NAME=value on each line. Only root and CIM can read it.
[[ -e /etc/cim/keys.env ]] || install -o root -g cim -m 0640 /dev/null /etc/cim/keys.env

# The only thing the agent may start as this user. It names a server and nothing else.
cat >/opt/cim/bin/cim-server <<'WRAPPER'
#!/usr/bin/env bash
set -euo pipefail
[[ $# -eq 1 && $1 =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { echo "cim-server: one server id" >&2; exit 2; }
while IFS= read -r line; do
    [[ $line =~ ^[A-Za-z_][A-Za-z0-9_]*= ]] && export "${line?}"
done </etc/cim/keys.env
cd /var/lib/cim
exec /opt/cim/bin/cim proxy --config /etc/cim/cim.toml --server "$1"
WRAPPER
chmod 0755 /opt/cim/bin/cim-server

rule=$(mktemp)
trap 'rm -f "$rule"' EXIT
printf '%s ALL=(cim) NOPASSWD: /opt/cim/bin/cim-server\n' "$agent" >"$rule"
visudo -cqf "$rule"
install -o root -g root -m 0440 "$rule" /etc/sudoers.d/cim-server
echo "ready: $agent can start approved servers as the user cim"
