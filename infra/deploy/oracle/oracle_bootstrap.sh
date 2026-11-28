#!/usr/bin/env bash
# One-time Oracle Linux 9.8 / aarch64 bootstrap for AI Agent Engine.
# Mirrors infra/bootstrap/create_deploy_user.sh and prepare_runtime_identity.sh,
# adapted to Oracle Linux (python3.11, SELinux, Chrome for Testing arm64).
set -Eeuo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi

DEPLOY_KEY="${1:?expected one ed25519 public key}"
CFT_VERSION="${2:?expected chrome-for-testing version}"

if [[ "${DEPLOY_KEY}" != ssh-ed25519\ * || "${DEPLOY_KEY}" == *$'\n'* ]]; then
  echo "Expected exactly one Ed25519 SSH public key." >&2
  exit 2
fi
printf '%s\n' "${DEPLOY_KEY}" | ssh-keygen -l -f - >/dev/null 2>&1 || {
  echo "SSH public key verification failed." >&2; exit 2; }

deploy_user="ae-deploy"
runtime_user="ae-runtime"
runtime_home="/var/lib/ai-agent-engine"
runtime_shell="/usr/sbin/nologin"

# --- deploy user (SSH login only, no sudo) ---------------------------------
if ! id -u "${deploy_user}" >/dev/null 2>&1; then
  useradd --create-home --user-group --shell /bin/bash "${deploy_user}"
fi
ssh_dir="/home/${deploy_user}/.ssh"
auth_file="${ssh_dir}/authorized_keys"
install -d -m 0700 -o "${deploy_user}" -g "${deploy_user}" "${ssh_dir}"
if [[ ! -e "${auth_file}" ]]; then
  install -m 0600 -o "${deploy_user}" -g "${deploy_user}" /dev/null "${auth_file}"
fi
grep -Fxq -- "${DEPLOY_KEY}" "${auth_file}" || printf '%s\n' "${DEPLOY_KEY}" >> "${auth_file}"
chown "${deploy_user}:${deploy_user}" "${ssh_dir}" "${auth_file}"
chmod 0700 "${ssh_dir}"; chmod 0600 "${auth_file}"

# --- runtime identity (no login, no sudo) ----------------------------------
if getent passwd "${runtime_user}" >/dev/null; then
  IFS=: read -r _ _ uid gid _ actual_home actual_shell < <(getent passwd "${runtime_user}")
  if [[ "${uid}" -eq 0 || "${actual_home}" != "${runtime_home}" || "${actual_shell}" != "${runtime_shell}" ]]; then
    echo "Refusing to modify an unexpected pre-existing runtime account." >&2; exit 2
  fi
else
  if getent group "${runtime_user}" >/dev/null; then
    echo "Refusing to reuse a pre-existing runtime group." >&2; exit 2
  fi
  useradd --system --user-group --home-dir "${runtime_home}" --shell "${runtime_shell}" "${runtime_user}"
fi

# --- trusted roots ---------------------------------------------------------
install -d -m 0755 -o root -g root /opt/ai-agent-engine /opt/ai-agent-engine/releases
install -d -m 0700 -o "${runtime_user}" -g "${runtime_user}" "${runtime_home}"
install -d -m 0700 -o "${runtime_user}" -g "${runtime_user}" /var/backups/ai-agent-engine
install -d -m 0700 -o root -g root /etc/ai-agent-engine /etc/ai-agent-engine/secrets
install -d -m 0755 -o root -g root /usr/local/libexec/ae-release

# Only the two directories above may be private. The system configuration
# directory itself must stay traversable for every service account.
chmod 0755 /etc
[[ "$(stat -c '%a' /etc)" == "755" ]] || { echo "Refusing unexpected /etc mode." >&2; exit 3; }

# --- SELinux labels for the service-writable roots -------------------------
if command -v semanage >/dev/null 2>&1; then
  semanage fcontext -a -t var_lib_t "${runtime_home}(/.*)?" 2>/dev/null || true
  semanage fcontext -a -t var_lib_t "/var/backups/ai-agent-engine(/.*)?" 2>/dev/null || true
  semanage fcontext -a -t var_lib_t "/opt/ai-agent-engine/owner-web18-chromium-2(/.*)?" 2>/dev/null || true
  semanage fcontext -a -t var_lib_t "/opt/ai-agent-engine/web18-mcp(/.*)?" 2>/dev/null || true
  restorecon -RFv "${runtime_home}" /var/backups/ai-agent-engine /etc/ai-agent-engine 2>/dev/null || true
fi

# --- Chrome for Testing (arm64) -------------------------------------------
cft_root="/opt/chrome-for-testing/${CFT_VERSION}"
if [[ ! -x "${cft_root}/chrome-linux-arm64/chrome" ]]; then
  tmp="/var/tmp/chrome-for-testing-${CFT_VERSION}"
  rm -rf "${tmp}"
  install -d -m 0700 "${tmp}"
  curl -fsSL -o "${tmp}/chrome.zip" \
    "https://storage.googleapis.com/chrome-for-testing-public/${CFT_VERSION}/linux-arm64/chrome-linux-arm64.zip"
  install -d -m 0755 "${cft_root}"
  unzip -q -o "${tmp}/chrome.zip" -d "${cft_root}"
  rm -rf "${tmp}"
fi
install -m 0755 -o root -g root "${cft_root}/chrome-linux-arm64/chrome" /usr/local/bin/chrome-for-testing
# The reviewed WEB-18 unit uses /usr/bin/chromium; keep that path stable.
ln -sfn /usr/local/bin/chrome-for-testing /usr/bin/chromium
ln -sfn /usr/local/bin/chrome-for-testing /usr/local/bin/chromium

echo "BOOTSTRAP_OK deploy=$(id -u ${deploy_user}) runtime=$(id -u ${runtime_user}) chromium=$(/usr/bin/chromium --version 2>/dev/null || echo pending)"
