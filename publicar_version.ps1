<#
.SYNOPSIS
    Compila, firma y publica una nueva versión de Inbox Radar en GitHub Releases.

.DESCRIPTION
    Todo ocurre en este PC: la clave privada del certificado de firma no sale
    nunca del almacén de certificados de Windows ni pasa por GitHub.

    Requisitos:
      - Árbol de git limpio y en la rama main.
      - .venv con las dependencias (requirements.txt y requirements_installer.txt).
      - GitHub CLI autenticado (gh auth login).
      - El certificado de firma en Cert:\CurrentUser\My, con su huella incluida
        en SIGNING_CERT_THUMBPRINTS (config/update_settings.py).

.EXAMPLE
    .\publicar_version.ps1 -Version 1.0.1

.EXAMPLE
    .\publicar_version.ps1 -Version 1.0.1 -SinPublicar
    Compila, firma y verifica en dist\ sin tocar git ni GitHub (para probar).

.EXAMPLE
    .\publicar_version.ps1 -Version 1.0.1 -SinGh
    Todo igual pero sin GitHub CLI: hace commit, tag y push con git y te indica
    cómo crear la Release en la web subiendo los dos archivos de dist\.
#>
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [string]$Thumbprint = "FB86DCDAD8238F3A0D0C717B9D22B5174065BAFE",
    [string]$TimestampServer = "http://timestamp.digicert.com",
    [switch]$SinPublicar,
    [switch]$SinGh
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invoke-Paso([string]$Descripcion, [scriptblock]$Bloque) {
    Write-Host "==> $Descripcion" -ForegroundColor Cyan
    & $Bloque
    if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { throw "Falló: $Descripcion (código $LASTEXITCODE)" }
}

$Tag = "v$Version"
$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$Exe = Join-Path $PSScriptRoot "dist\inbox_radar.exe"
$Sha = "$Exe.sha256"
$VersionJson = Join-Path $PSScriptRoot "version.json"

# ---------------------------------------------------------------- comprobaciones
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Versión no válida: '$Version' (usa X.Y.Z, por ejemplo 1.0.1)" }
if (-not (Test-Path $Python)) { throw "No se encuentra $Python. Crea el entorno: python -m venv .venv" }
if (-not $SinPublicar) {
    if (git status --porcelain) { throw "Hay cambios sin commit. Haz commit o descártalos antes de publicar." }
    if ((git rev-parse --abbrev-ref HEAD) -ne "main") { throw "Publica desde la rama main." }
    if (git tag --list $Tag) { throw "El tag $Tag ya existe." }
    if (git ls-remote --tags origin "refs/tags/$Tag") { throw "El tag $Tag ya existe en GitHub." }
    if (-not $SinGh) {
        gh auth status *> $null
        if ($LASTEXITCODE -ne 0) { throw "GitHub CLI no está autenticado. Ejecuta: gh auth login (o usa -SinGh)" }
    }
}

$cert = Get-Item "Cert:\CurrentUser\My\$Thumbprint" -ErrorAction SilentlyContinue
if (-not $cert -or -not $cert.HasPrivateKey) { throw "No se encuentra el certificado $Thumbprint con su clave privada." }
if ($cert.NotAfter -lt (Get-Date).AddDays(30)) { Write-Warning "El certificado caduca el $($cert.NotAfter). Prepara uno nuevo." }
if (-not (Select-String -Path "config\update_settings.py" -Pattern $Thumbprint -Quiet)) {
    throw "La huella $Thumbprint no está en SIGNING_CERT_THUMBPRINTS: los clientes rechazarían esta versión."
}

$local = (Get-Content $VersionJson -Raw -Encoding UTF8 | ConvertFrom-Json).version
if ([version]$Version -le [version]$local) { throw "La versión $Version no es mayor que la actual ($local)." }

# ---------------------------------------------------------------- compilar y firmar
$versionJsonOriginal = [IO.File]::ReadAllText($VersionJson)
try {
    $datos = Get-Content $VersionJson -Raw -Encoding UTF8 | ConvertFrom-Json
    $datos.version = $Version
    # UTF-8 sin BOM: json.load(encoding="utf-8") no acepta BOM
    [IO.File]::WriteAllText($VersionJson, ($datos | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))

    Invoke-Paso "Compilando $Tag" { & $Python build_installer.py }

    Invoke-Paso "Firmando con CN=$($cert.GetNameInfo('SimpleName', $false))" {
        $firma = Set-AuthenticodeSignature -FilePath $Exe -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $TimestampServer
        if (-not $firma.SignerCertificate -or $firma.SignerCertificate.Thumbprint -ne $Thumbprint) {
            throw "La firma no se aplicó: $($firma.StatusMessage)"
        }
        if (-not $firma.TimeStamperCertificate) { Write-Warning "Firmado SIN sello de tiempo: la firma dejará de ser válida cuando caduque el certificado." }
    }

    # La misma comprobación que hará el actualizador en los equipos de los usuarios
    Invoke-Paso "Verificando la firma como el actualizador" {
        & $Python -c "import sys; from core.firma import firma_valida; from config.update_settings import SIGNING_CERT_THUMBPRINTS as H; sys.exit(0 if firma_valida(sys.argv[1], H) else 1)" $Exe
    }

    Invoke-Paso "Calculando SHA-256" {
        $hash = (Get-FileHash $Exe -Algorithm SHA256).Hash.ToLower()
        [IO.File]::WriteAllText($Sha, "$hash  inbox_radar.exe", [Text.Encoding]::ASCII)
        Write-Host "    $hash"
    }
}
catch {
    [IO.File]::WriteAllText($VersionJson, $versionJsonOriginal, (New-Object Text.UTF8Encoding $false))
    throw
}

if ($SinPublicar) {
    [IO.File]::WriteAllText($VersionJson, $versionJsonOriginal, (New-Object Text.UTF8Encoding $false))
    Write-Host "`nListo (sin publicar): $Exe firmado y verificado." -ForegroundColor Green
    return
}

# ---------------------------------------------------------------- publicar
Invoke-Paso "Commit y tag $Tag" {
    git add version.json
    git commit -m "Release $Tag"
    if ($LASTEXITCODE -eq 0) { git tag -a $Tag -m "Inbox Radar $Tag" }
}
Invoke-Paso "Subiendo main y $Tag" { git push origin main; if ($LASTEXITCODE -eq 0) { git push origin $Tag } }
if ($SinGh) {
    $repo = (git remote get-url origin) -replace '\.git$', ''
    Write-Host "`nTag $Tag subido. Falta crear la Release en la web:" -ForegroundColor Yellow
    Write-Host "  1. Abre $repo/releases/new?tag=$Tag"
    Write-Host "  2. Titulo: Inbox Radar $Tag  (pulsa 'Generate release notes' si quieres)"
    Write-Host "  3. Arrastra estos dos archivos a la zona de adjuntos:"
    Write-Host "       $Exe"
    Write-Host "       $Sha"
    Write-Host "  4. Deja marcado 'Set as the latest release' y pulsa 'Publish release'."
    return
}
Invoke-Paso "Creando la Release en GitHub" {
    gh release create $Tag $Exe $Sha --title "Inbox Radar $Tag" --generate-notes --verify-tag
}

Write-Host "`nPublicada $Tag. Los usuarios la recibirán al abrir el programa." -ForegroundColor Green
