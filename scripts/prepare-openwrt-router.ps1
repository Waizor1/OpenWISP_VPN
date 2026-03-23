param(
    [string]$ControllerHost,
    [string]$ManagementInterface = 'br-lan',
    [switch]$ApplyVpnHost
)

$ErrorActionPreference = 'Stop'

function Get-PreferredIPv4 {
    $routes = Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' |
        Sort-Object RouteMetric, ifMetric
    foreach ($route in $routes) {
        $address = Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $route.InterfaceIndex |
            Where-Object { $_.IPAddress -notlike '169.254.*' } |
            Select-Object -First 1 -ExpandProperty IPAddress
        if ($address) {
            return $address
        }
    }
    throw 'Unable to determine the preferred LAN IPv4 address.'
}

function Get-ComposeValue {
    param(
        [Parameter(Mandatory = $true)]
        [string]$PythonCode
    )

    $output = docker compose exec -T dashboard python manage.py shell -c $PythonCode
    return ($output | Where-Object { $_.Trim() } | Select-Object -Last 1).Trim()
}

if (-not $ControllerHost) {
    $ControllerHost = Get-PreferredIPv4
}

$sharedSecret = Get-ComposeValue "from openwisp_users.models import Organization; print(Organization.objects.select_related('config_settings').first().config_settings.shared_secret)"
$credentialName = Get-ComposeValue "from openwisp_controller.connection.models import Credentials; print(Credentials.objects.first().name)"

if ($ApplyVpnHost) {
    $escapedHost = $ControllerHost -replace "'", "\\'"
    $vpnResult = Get-ComposeValue @"
from openwisp_controller.config.models import Template
t = Template.objects.get(name='default-management-vpn')
t.config['openvpn'][0]['remote'][0]['host'] = '$escapedHost'
t.save()
print(t.config['openvpn'][0]['remote'][0]['host'])
"@
}
else {
    $vpnResult = Get-ComposeValue "from openwisp_controller.config.models import Template; t=Template.objects.get(name='default-management-vpn'); print(t.config['openvpn'][0]['remote'][0]['host'])"
}

$controllerUrl = "https://$ControllerHost"

Write-Output "Controller URL: $controllerUrl"
Write-Output "Management interface for first bootstrap: $ManagementInterface"
Write-Output "Organization shared secret: $sharedSecret"
Write-Output "Auto-added SSH credential in OpenWISP: $credentialName"
Write-Output "Management VPN remote host in template: $vpnResult"
Write-Output ""
Write-Output "Run this on the OpenWrt router:"
Write-Output @"
opkg update
opkg install openwisp-config openwisp-monitoring netjson-monitoring luci-app-openwisp openvpn-openssl

uci set openwisp.http.url='$controllerUrl'
uci set openwisp.http.verify_ssl='0'
uci set openwisp.http.shared_secret='$sharedSecret'
uci set openwisp.http.management_interface='$ManagementInterface'
uci commit openwisp

/etc/init.d/openwisp_config enable
/etc/init.d/openwisp_config restart
/etc/init.d/openwisp-monitoring enable
/etc/init.d/openwisp-monitoring restart
"@
Write-Output ""
Write-Output "After the router shows up in OpenWISP and the VPN comes up, switch management_interface to 'tun0' if you want management traffic over the VPN."
