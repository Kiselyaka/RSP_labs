# A fresh, uniquely named Compose project. Never runs down -v on the demo project.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$project = 'rsp-lab10-check-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$temporary = Join-Path ([IO.Path]::GetTempPath()) $project
$variables = @('APP_ENV_FILE','HTTP_PORT','DB_USER','DB_PASSWORD','DB_NAME','DB_MAX_CONNS','JWT_SECRET','JWT_TTL')
$saved = @{}
foreach ($key in $variables) { $saved[$key] = [Environment]::GetEnvironmentVariable($key, 'Process') }
$exitCode = 1
$cleanupOK = $true
Push-Location -LiteralPath $repo
try {
    [IO.Directory]::CreateDirectory($temporary) | Out-Null
    function New-Secret {
        $bytes = New-Object byte[] 32
        $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $generator.GetBytes($bytes) } finally { $generator.Dispose() }
        return [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
    }
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = $listener.LocalEndpoint.Port
    $listener.Stop()
    $testEnv = Join-Path $temporary '.env'
    $settings = @{
        APP_ENV_FILE=$testEnv; HTTP_PORT="$port"; DB_USER='survey_check';
        DB_PASSWORD=(New-Secret); DB_NAME='survey_check'; DB_MAX_CONNS='5';
        JWT_SECRET=(New-Secret); JWT_TTL='3600'
    }
    $lines = @('APP_ENV=test')
    foreach ($key in $variables) {
        [Environment]::SetEnvironmentVariable($key, $settings[$key], 'Process')
        if ($key -ne 'APP_ENV_FILE') { $lines += "$key=$($settings[$key])" }
    }
    [IO.File]::WriteAllLines($testEnv, $lines, [Text.UTF8Encoding]::new($false))
    $compose = @('compose','--project-directory',$repo,'--env-file',$testEnv,'-f',(Join-Path $repo 'docker-compose.yml'),'-p',$project)
    Write-Output "Checking a fresh disposable project: $project"
    & docker @compose up --build -d --wait app
    if ($LASTEXITCODE -ne 0) { throw 'Clean Compose start failed.' }
    & docker @compose run --build --rm check
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    $logLines = & docker @compose logs --no-log-prefix --no-color app
    if ($LASTEXITCODE -ne 0) { throw 'Cannot read application logs.' }
    $access = @()
    foreach ($line in $logLines) {
        if ($line.StartsWith('{')) {
            $entry = $line | ConvertFrom-Json
            if ($entry.message -eq 'http_request') { $access += $entry }
        }
    }
    if ($access.Count -eq 0) { throw 'No JSON access logs found.' }
    foreach ($entry in $access) {
        if (-not $entry.requestId -or -not $entry.method -or -not $entry.path -or -not $entry.status -or $null -eq $entry.duration_ms) { throw 'Incomplete access log.' }
    }
    if (-not ($access | Where-Object { $_.userId })) { throw 'Authenticated userId is missing from access logs.' }
    $logText = $logLines -join "`n"
    foreach ($sensitive in @($settings.DB_PASSWORD, $settings.JWT_SECRET, 'E2E-DemoPassword123')) {
        if ($logText.Contains($sensitive)) { throw 'A credential was found in the application log.' }
    }
    if ($logText -match 'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+') { throw 'A JWT was found in the application log.' }
    Write-Output 'JSON access logs contain requestId, method, path, status, duration_ms and authenticated userId; credentials are absent.'
    & docker @compose stop db
    if ($LASTEXITCODE -ne 0) { throw 'Cannot stop the test database.' }
    $url = "http://127.0.0.1:$port/api/v1/health"
    $probe = & curl.exe -sS -w "`n%{http_code}" $url
    if ($LASTEXITCODE -ne 0 -or $probe[-1] -ne '503') { throw 'Expected HTTP 503 after database stop.' }
    $down = (($probe | Select-Object -SkipLast 1) -join "`n") | ConvertFrom-Json
    if ($down.status -ne 'DOWN' -or $down.db -ne 'DOWN') { throw 'Expected DOWN/DOWN.' }
    Write-Output 'Stopped DB: HTTP 503, status=DOWN, db=DOWN.'
    & docker @compose start db
    if ($LASTEXITCODE -ne 0) { throw 'Cannot restart the test database.' }
    $ready = $false
    for ($attempt=0; $attempt -lt 30; $attempt++) {
        $probe = & curl.exe -sS -w "`n%{http_code}" $url
        if ($LASTEXITCODE -eq 0 -and $probe[-1] -eq '200') { $ready=$true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw 'Health did not recover.' }
    Write-Output 'Restarted DB: HTTP 200. All checks passed.'
    $exitCode = 0
} catch {
    Write-Error -ErrorAction Continue $_.Exception.Message
} finally {
    if ($compose) {
        & docker @compose down --volumes --remove-orphans
        if ($LASTEXITCODE -ne 0) { $cleanupOK=$false; $exitCode=1 }
    }
    foreach ($key in $variables) { [Environment]::SetEnvironmentVariable($key, $saved[$key], 'Process') }
    if ($cleanupOK -and (Test-Path -LiteralPath $temporary)) {
        # Verify the exact generated directory before removing its secret env file.
        $expected = [IO.Path]::GetFullPath((Join-Path ([IO.Path]::GetTempPath()) $project))
        if ([IO.Path]::GetFullPath($temporary) -ne $expected -or $project -notmatch '^rsp-lab10-check-[a-f0-9]{10}$') { throw 'Invalid cleanup path' }
        Remove-Item -LiteralPath (Join-Path $temporary '.env') -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $temporary -Force
    }
    if (-not $cleanupOK) { Write-Warning "Cleanup failed. Retry with the generated project $project and env file $testEnv." }
    Pop-Location
}
exit $exitCode
