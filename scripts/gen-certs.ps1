<#
  SecureIoT - Phase 1 : certificate authority and certificates (Windows)
  ----------------------------------------------------------------------
  Creates, inside .\certs :
     ca.crt / ca.key              the private root CA (keep ca.key offline)
     server.crt / server.key      broker + OTA server identity (serverAuth)
     dashboard.crt / dashboard.key  the Node-RED client identity (clientAuth)
     esp32-node-01.crt / .key     the device identity (clientAuth, CN = device name)

  Run it once:            powershell -ExecutionPolicy Bypass -File scripts\gen-certs.ps1
  Add another device:     powershell -ExecutionPolicy Bypass -File scripts\gen-certs.ps1 -DeviceName esp32-node-02
  Different laptop IP:    powershell -ExecutionPolicy Bypass -File scripts\gen-certs.ps1 -BrokerIp 192.168.1.50
#>
param(
  [string]$DeviceName = "esp32-node-01",
  [string]$BrokerIp   = "192.168.137.1",
  [string]$OutDir     = "certs"
)

$ErrorActionPreference = "Stop"

function Get-OpenSSL {
  $candidates = @()
  $cmd = Get-Command openssl -ErrorAction SilentlyContinue
  if ($cmd) { $candidates += $cmd.Source }
  $candidates += (Join-Path $env:ProgramFiles "Git\usr\bin\openssl.exe")
  if (${env:ProgramFiles(x86)}) { $candidates += (Join-Path ${env:ProgramFiles(x86)} "Git\usr\bin\openssl.exe") }
  $candidates += "C:\Program Files\OpenSSL-Win64\bin\openssl.exe"
  $candidates += "C:\Program Files\OpenSSL\bin\openssl.exe"
  foreach ($c in $candidates) {
    if ($c -and (Test-Path $c)) { return $c }
  }
  throw "openssl.exe not found. Install Git for Windows (it ships openssl) or run: winget install --id ShiningLight.OpenSSL.Light"
}

$openssl = Get-OpenSSL
Write-Host "using openssl: $openssl"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

function Invoke-Ossl {
  param([string[]]$ArgList)
  & $openssl @ArgList
  if ($LASTEXITCODE -ne 0) { throw ("openssl failed: " + ($ArgList -join " ")) }
}

function New-ClientCert {
  param([string]$Name)
  $key = Join-Path $OutDir "$Name.key"
  $csr = Join-Path $OutDir "$Name.csr"
  $crt = Join-Path $OutDir "$Name.crt"
  $ext = Join-Path $OutDir "$Name.ext"

  Invoke-Ossl @("genrsa", "-out", $key, "2048")
  Invoke-Ossl @("req", "-new", "-key", $key, "-out", $csr,
                "-subj", "/C=EG/O=SecureIoT Lab/CN=$Name")
  @"
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=clientAuth
subjectAltName=DNS:$Name
"@ | Set-Content -Path $ext -Encoding ascii
  Invoke-Ossl @("x509", "-req", "-in", $csr, "-CA", (Join-Path $OutDir "ca.crt"),
                "-CAkey", (Join-Path $OutDir "ca.key"), "-CAcreateserial",
                "-out", $crt, "-days", "825", "-sha256", "-extfile", $ext)
  Remove-Item $csr, $ext -Force
  Write-Host "  created $crt"
}

$caCrt = Join-Path $OutDir "ca.crt"

if (-not (Test-Path $caCrt)) {
  Write-Host "[1/4] root CA (ca.key must never leave this machine)"
  Invoke-Ossl @("genrsa", "-out", (Join-Path $OutDir "ca.key"), "2048")
  Invoke-Ossl @("req", "-x509", "-new", "-key", (Join-Path $OutDir "ca.key"),
                "-sha256", "-days", "3650", "-out", $caCrt,
                "-subj", "/C=EG/ST=Cairo/L=Cairo/O=SecureIoT Lab/CN=SecureIoT-Lab Root CA",
                "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
                "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                "-addext", "subjectKeyIdentifier=hash")

  Write-Host "[2/4] broker / OTA server certificate (serverAuth)"
  $srvKey = Join-Path $OutDir "server.key"
  $srvCsr = Join-Path $OutDir "server.csr"
  $srvExt = Join-Path $OutDir "server.ext"
  Invoke-Ossl @("genrsa", "-out", $srvKey, "2048")
  Invoke-Ossl @("req", "-new", "-key", $srvKey, "-out", $srvCsr,
                "-subj", "/C=EG/O=SecureIoT Lab/CN=secureiot-broker")
  @"
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:$BrokerIp,IP:127.0.0.1,DNS:localhost,DNS:mosquitto.local,DNS:secureiot-broker
"@ | Set-Content -Path $srvExt -Encoding ascii
  Invoke-Ossl @("x509", "-req", "-in", $srvCsr, "-CA", $caCrt,
                "-CAkey", (Join-Path $OutDir "ca.key"), "-CAcreateserial",
                "-out", (Join-Path $OutDir "server.crt"), "-days", "825",
                "-sha256", "-extfile", $srvExt)
  Remove-Item $srvCsr, $srvExt -Force
  Write-Host "  created certs\server.crt (SAN: $BrokerIp, localhost)"

  Write-Host "[3/4] dashboard client certificate (CN=dashboard)"
  New-ClientCert -Name "dashboard"
} else {
  Write-Host "[1/4] CA already exists, reusing certs\ca.crt"
}

Write-Host "[4/4] device certificate (CN=$DeviceName)"
New-ClientCert -Name $DeviceName

Write-Host ""
Write-Host "--- what was created ---"
foreach ($f in @("ca.crt","server.crt","dashboard.crt","$DeviceName.crt")) {
  $path = Join-Path $OutDir $f
  if (Test-Path $path) {
    Write-Host "== $f"
    & $openssl x509 -in $path -noout -subject -issuer -enddate -fingerprint -sha256
  }
}
Write-Host ""
Write-Host "Next: python scripts\embed_certs.py --device $DeviceName"
Write-Host "If this is an extra device, add its block to broker\acl.conf too."
