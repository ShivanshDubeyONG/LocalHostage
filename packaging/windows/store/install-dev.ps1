# Install the test package on a THROWAWAY Windows (a VM you delete afterwards), never on a PC you use.
# It makes that Windows trust a certificate that is made here, on the spot. Run it as administrator:
#   powershell -ExecutionPolicy Bypass -File install-dev.ps1 -Package LocalHostage-<version>-windows-x64-dev.msix -SignTool signtool.exe
# After that any user of that Windows can install the package with a double-click or Add-AppxPackage.
param([Parameter(Mandatory)] $Package, [Parameter(Mandatory)] $SignTool)
$ErrorActionPreference = "Stop"

$model = (Get-CimInstance Win32_ComputerSystem).Model
if ($model -notmatch "Virtual|VMware|Standard PC") { throw "This is not a virtual machine ($model). Nothing was changed." }

$certificate = New-SelfSignedCertificate -Type Custom -Subject "CN=LocalHostage Development" -KeyUsage DigitalSignature `
    -CertStoreLocation Cert:\LocalMachine\My -NotAfter (Get-Date).AddDays(7) -TextExtension "2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}"
$file = Join-Path $env:TEMP "localhostage-dev.cer"
Export-Certificate -Cert $certificate -FilePath $file | Out-Null
Import-Certificate -FilePath $file -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
& $SignTool sign /sm /fd SHA256 /sha1 $certificate.Thumbprint $Package
if ($LASTEXITCODE) { throw "signtool failed" }
"Signed for this machine only: $Package"
