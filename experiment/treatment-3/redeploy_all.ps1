<#
.SYNOPSIS
  Despliega T3 completo en AWS: VPC, S3, authorizer + DynamoDB, API Gateway y 5 Lambdas.

.DESCRIPTION
  Sustituye al script anterior, que:
    - empaquetaba las Lambdas sin el paquete `shared/` ni sus dependencias (no podían arrancar),
    - empaquetaba el authorizer sin PyJWT,
    - desplegaba un API con AuthorizationType NONE (el authorizer no se usaba),
    - dejaba el secreto JWT en su valor por defecto de texto plano.

  NO despliega RDS/Aurora ni Redis (decisión de costo): los endpoints de negocio que usan la base
  de datos NO funcionarán. Sí se pueden demostrar: el authorizer (JWT válido/ausente/manipulado/
  revocado), el enrutamiento y los 3 endpoints públicos de catálogo hasta el punto en que tocan la base.

  Costo estimado mientras esté activo: ~$1,5/día (NAT Gateway de la VPC). Elimina todo con
  cleanup_infrastructure.ps1 al terminar.

.PARAMETER DryRun
  Construye y valida los paquetes y las plantillas SIN llamar a AWS. Úsalo primero.

.PARAMETER SkipVpc
  No despliega la VPC (las Lambdas no la usan; solo el Skill 02 la genera). Ahorra ~$33/mes de NAT.

.EXAMPLE
  $env:JWT_SECRET_KEY = '<el mismo secreto del monolito, 32+ caracteres>'
  .\redeploy_all.ps1 -DryRun        # sin tocar AWS
  .\redeploy_all.ps1                # despliega
#>
param(
    [string]$Region = "us-east-1",
    [string]$ProjectPrefix = "kiro-migration",
    [string]$EnvironmentName = "taller",
    [switch]$DryRun,
    [switch]$SkipVpc
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Step($n, $total, $text) { Write-Host "`n[$n/$total] $text" -ForegroundColor Cyan }
function Ok($text)   { Write-Host "  OK  $text" -ForegroundColor Green }
function Info($text) { Write-Host "      $text" -ForegroundColor Gray }
function Fail($text) { Write-Host "  ERROR  $text" -ForegroundColor Red; exit 1 }

function Invoke-Aws {
    # Ejecuta aws y falla si el código de salida no es 0 ($ErrorActionPreference no cubre programas nativos).
    $out = & aws @args 2>&1
    if ($LASTEXITCODE -ne 0) { Fail "aws $($args -join ' ') -> $out" }
    return $out
}

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " DESPLIEGUE T3 $(if ($DryRun) { '(DRY RUN: no se llama a AWS)' })" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "Región: $Region | Prefijo: $ProjectPrefix | Ambiente: $EnvironmentName"
Write-Host "Aviso: SIN RDS ni Redis. Los endpoints que usan la base de datos fallarán." -ForegroundColor Yellow

$total = 8

# ---------------------------------------------------------------------------
Step 1 $total "Secreto JWT (nunca se escribe en archivos)"
# ---------------------------------------------------------------------------
$secret = $env:JWT_SECRET_KEY
if (-not $secret) {
    if ($DryRun) {
        $secret = "x" * 32
        Info "DryRun: se usa un valor ficticio; en un despliegue real se pide."
    } else {
        $secure = Read-Host "JWT secret (el MISMO que firma los tokens, 32+ caracteres)" -AsSecureString
        $secret = [System.Net.NetworkCredential]::new("", $secure).Password
    }
}
if ($secret.Length -lt 32) { Fail "El JWT secret debe tener al menos 32 caracteres." }
if ($secret -match "change-in-production|jwt-secret-cambiar|kiro-migration-secret") {
    Fail "El JWT secret es un valor de ejemplo conocido. Usa uno propio."
}
Ok "Secreto recibido ($($secret.Length) caracteres)"

# ---------------------------------------------------------------------------
Step 2 $total "Dependencias de desarrollo y regeneración de la plantilla del API"
# ---------------------------------------------------------------------------
& python -c "import cfnlint" 2>$null
if ($LASTEXITCODE -ne 0) { Fail "Falta cfn-lint: python -m pip install -r ..\..\requirements-dev.txt" }
& python build_api_template.py --check
if ($LASTEXITCODE -ne 0) { Fail "deploy/template-api-complete.yaml está desactualizado: ejecuta python build_api_template.py" }
Ok "Plantilla del API al día"

# ---------------------------------------------------------------------------
Step 3 $total "Validando plantillas con cfn-lint"
# ---------------------------------------------------------------------------
$templates = @(
    "output\persistence\template-vpc.yaml",
    "output\uploads\template-s3.yaml",
    "deploy\template-authorizer-cf.yaml",
    "deploy\template-api-complete.yaml"
)
foreach ($t in $templates) {
    $json = & python -c "import sys; from cfnlint.runner import main; sys.argv=['cfn-lint', sys.argv[1], '--format', 'json']; main()" $t
    $errors = @(($json | ConvertFrom-Json) | Where-Object { $_.Level -eq "Error" })
    if ($errors.Count -gt 0) { Fail "$t tiene $($errors.Count) errores de cfn-lint: $($errors[0].Message)" }
    Ok $t
}

# ---------------------------------------------------------------------------
Step 4 $total "Empaquetando Lambdas (shared/, dependencias para Linux, PyJWT en el authorizer)"
# ---------------------------------------------------------------------------
$zipDir = Join-Path $env:TEMP "t3-lambda-zips"
if (Test-Path $zipDir) { Remove-Item $zipDir -Recurse -Force }
& python package_lambdas.py --output $zipDir
if ($LASTEXITCODE -ne 0) { Fail "package_lambdas.py falló" }
$expected = @("auth", "clientes", "servicios", "transacciones", "reportes", "authorizer") | ForEach-Object { "$_.zip" }
foreach ($z in $expected) { if (-not (Test-Path (Join-Path $zipDir $z))) { Fail "Falta $z" } }
Ok "6 paquetes en $zipDir"

if ($DryRun) {
    Write-Host "`nDRY RUN completado: paquetes y plantillas válidos. No se creó nada en AWS." -ForegroundColor Green
    exit 0
}

# ---------------------------------------------------------------------------
Step 5 $total "Verificando credenciales AWS y subiendo el código"
# ---------------------------------------------------------------------------
$identity = (Invoke-Aws sts get-caller-identity --region $Region) | ConvertFrom-Json
Ok "Cuenta $($identity.Account) | $($identity.Arn)"
$bucket = "kiro-lambda-code-$($identity.Account)-$(Get-Random -Minimum 1000 -Maximum 9999)"
Invoke-Aws s3 mb "s3://$bucket" --region $Region | Out-Null
Set-Content -Path (Join-Path $PSScriptRoot "lambda_bucket_name.txt") -Value $bucket -NoNewline
foreach ($z in $expected) { Invoke-Aws s3 cp (Join-Path $zipDir $z) "s3://$bucket/$z" --region $Region | Out-Null }
Ok "Código subido a s3://$bucket"

function Deploy-Stack($name, $template, $params, $capabilities) {
    $args = @("cloudformation", "create-stack", "--stack-name", $name, "--template-body", "file://$((Resolve-Path $template).Path -replace '\\','/')", "--region", $Region)
    if ($params)       { $args += @("--parameters") + $params }
    if ($capabilities) { $args += @("--capabilities", $capabilities) }
    Invoke-Aws @args | Out-Null
    & aws cloudformation wait stack-create-complete --stack-name $name --region $Region
    if ($LASTEXITCODE -ne 0) {
        $why = & aws cloudformation describe-stack-events --stack-name $name --region $Region --query "StackEvents[?ResourceStatus=='CREATE_FAILED'].[LogicalResourceId,ResourceStatusReason]" --output text 2>&1
        Fail "Stack $name falló: $why"
    }
}

# ---------------------------------------------------------------------------
Step 6 $total "VPC y bucket de adjuntos (Skills 02 y 04)"
# ---------------------------------------------------------------------------
if (-not $SkipVpc) {
    Deploy-Stack "$ProjectPrefix-vpc" "output\persistence\template-vpc.yaml" $null $null
    Ok "VPC"
} else { Info "VPC omitida (-SkipVpc)" }
Deploy-Stack "$ProjectPrefix-s3" "output\uploads\template-s3.yaml" $null $null
$uploadsBucket = (Invoke-Aws cloudformation describe-stacks --stack-name "$ProjectPrefix-s3" --region $Region --query "Stacks[0].Outputs[?OutputKey=='BucketName'].OutputValue" --output text).Trim()
Ok "S3: $uploadsBucket"
# El template de las Lambdas añade "-*" al nombre para cubrir el sufijo de entorno; aquí se pasa sin sufijo.
$uploadsPrefix = $uploadsBucket -replace "-(dev|staging|prod)$", ""

# ---------------------------------------------------------------------------
Step 7 $total "Authorizer + DynamoDB (Skill 03)"
# ---------------------------------------------------------------------------
Deploy-Stack "$ProjectPrefix-authorizer" "deploy\template-authorizer-cf.yaml" @(
    "ParameterKey=EnvironmentName,ParameterValue=$EnvironmentName",
    "ParameterKey=LambdaCodeBucket,ParameterValue=$bucket",
    "ParameterKey=JWTSecretKey,ParameterValue=$secret"
) "CAPABILITY_IAM"
Ok "Authorizer + tabla de revocación"

# ---------------------------------------------------------------------------
Step 8 $total "API Gateway + 5 Lambdas (con el authorizer conectado)"
# ---------------------------------------------------------------------------
Deploy-Stack "$ProjectPrefix-api-complete" "deploy\template-api-complete.yaml" @(
    "ParameterKey=EnvironmentName,ParameterValue=$EnvironmentName",
    "ParameterKey=LambdaCodeBucket,ParameterValue=$bucket",
    "ParameterKey=JWTSecretKey,ParameterValue=$secret",
    "ParameterKey=UploadsBucketName,ParameterValue=$uploadsPrefix"
) "CAPABILITY_IAM"
$apiUrl = (Invoke-Aws cloudformation describe-stacks --stack-name "$ProjectPrefix-api-complete" --region $Region --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text).Trim()
Ok "API: $apiUrl"

# El secreto no se guarda: solo datos no sensibles.
@{
    DeploymentDate   = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Region           = $Region
    LambdaCodeBucket = $bucket
    UploadsBucket    = $uploadsBucket
    ApiUrl           = $apiUrl
} | ConvertTo-Json | Set-Content (Join-Path $PSScriptRoot "last_deployment.json")

Write-Host "`n========================================" -ForegroundColor Cyan
Write-Host " DESPLIEGUE COMPLETADO" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "API: $apiUrl"
Write-Host "Verifica el authorizer:  .\verify_deployment.ps1" -ForegroundColor Yellow
Write-Host "Elimina todo al terminar: .\cleanup_infrastructure.ps1" -ForegroundColor Yellow
