#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/prepare-openwrt-router.sh [options]

Print bootstrap commands for connecting an OpenWrt router to the current
OpenWISP deployment.

Options:
  --controller-host HOST        Public FQDN or IP of the OpenWISP dashboard.
  --management-interface IFACE  Interface to report to OpenWISP. Default: br-lan
  --org-slug SLUG               Organization slug used to read shared_secret.
                                Default: default
  --verify-ssl 0|1              Override verify_ssl emitted for the router.
  --apply-vpn-host              Update default-management-vpn remote host too.
  -h, --help                    Show this help text.
EOF
}

controller_host=""
management_interface="br-lan"
org_slug="default"
verify_ssl=""
apply_vpn_host=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --controller-host)
      controller_host="${2:-}"
      shift 2
      ;;
    --management-interface)
      management_interface="${2:-}"
      shift 2
      ;;
    --org-slug)
      org_slug="${2:-}"
      shift 2
      ;;
    --verify-ssl)
      verify_ssl="${2:-}"
      shift 2
      ;;
    --apply-vpn-host)
      apply_vpn_host=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if ! command -v docker >/dev/null 2>&1; then
  echo "docker is required" >&2
  exit 1
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

compose_value() {
  local key="$1"
  awk -F= -v target="$key" '
    $1 == target {
      sub(/^[^=]*=/, "", $0)
      print $0
      exit
    }
  ' .env
}

detect_host_ip() {
  hostname -I 2>/dev/null | awk '{print $1; exit}'
}

if [[ -z "$controller_host" ]]; then
  controller_host="$(compose_value DASHBOARD_DOMAIN || true)"
fi
if [[ -z "$controller_host" ]]; then
  controller_host="$(detect_host_ip || true)"
fi
if [[ -z "$controller_host" ]]; then
  echo "Unable to determine controller host automatically. Use --controller-host." >&2
  exit 1
fi

if [[ -z "$verify_ssl" ]]; then
  ssl_mode="$(compose_value SSL_CERT_MODE || true)"
  case "$ssl_mode" in
    SelfSigned|No|"")
      verify_ssl="0"
      ;;
    *)
      verify_ssl="1"
      ;;
  esac
fi

if [[ "$verify_ssl" != "0" && "$verify_ssl" != "1" ]]; then
  echo "--verify-ssl must be 0 or 1" >&2
  exit 1
fi

django_eval() {
  local code="$1"
  docker compose exec -T dashboard python manage.py shell -c "$code" \
    | awk 'NF {line=$0} END {print line}'
}

shared_secret="$(
  django_eval "from openwisp_users.models import Organization; o=Organization.objects.select_related('config_settings').get(slug='${org_slug}'); print(o.config_settings.shared_secret)"
)"

credential_name="$(
  django_eval "from openwisp_controller.connection.models import Credentials; c=Credentials.objects.order_by('name').first(); print(c.name if c else '')"
)"

vpn_remote_host=""
if [[ "$apply_vpn_host" -eq 1 ]]; then
  escaped_host="${controller_host//\'/\\\'}"
  vpn_remote_host="$(
    django_eval "from openwisp_controller.config.models import Template; t=Template.objects.get(name='default-management-vpn'); t.config['openvpn'][0]['remote'][0]['host'] = '${escaped_host}'; t.save(); print(t.config['openvpn'][0]['remote'][0]['host'])"
  )"
else
  vpn_remote_host="$(
    django_eval "from openwisp_controller.config.models import Template; t=Template.objects.get(name='default-management-vpn'); print(t.config['openvpn'][0]['remote'][0]['host'])"
  )"
fi

controller_url="https://${controller_host}"

cat <<EOF
Controller URL: ${controller_url}
Management interface for bootstrap: ${management_interface}
Organization slug: ${org_slug}
Organization shared secret: ${shared_secret}
Auto-added SSH credential in OpenWISP: ${credential_name:-<none>}
Management VPN remote host in template: ${vpn_remote_host}

Run this on the OpenWrt router:
opkg update
opkg install openwisp-config openwisp-monitoring netjson-monitoring luci-app-openwisp openvpn-openssl

uci set openwisp.http.url='${controller_url}'
uci set openwisp.http.verify_ssl='${verify_ssl}'
uci set openwisp.http.shared_secret='${shared_secret}'
uci set openwisp.http.management_interface='${management_interface}'
uci commit openwisp

/etc/init.d/openwisp_config enable
/etc/init.d/openwisp_config restart
/etc/init.d/openwisp-monitoring enable
/etc/init.d/openwisp-monitoring restart

After the router appears in OpenWISP and the management tunnel is up,
switch management_interface to 'tun0' if you want controller traffic to
go through the VPN.
EOF
