# Первая настройка сервера IC Vending: вход кассира Kaspi, автомат, товары в ячейках.
# Запуск из папки backend (сервер уже поднят через docker compose):
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = 'Stop'

function Fail([string]$Message) {
    Write-Host ''
    Write-Host $Message -ForegroundColor Red
    exit 1
}

# ── настройки из .env ──
$envFile = Join-Path $PSScriptRoot '.env'
if (-not (Test-Path $envFile)) { Fail 'Нет файла .env рядом со скриптом.' }
$cfg = @{}
foreach ($line in Get-Content $envFile -Encoding UTF8) {
    if ($line -match '^\s*([A-Z_]+)\s*=\s*(.*)$') { $cfg[$matches[1]] = $matches[2].Trim() }
}
$adminToken = $cfg['ADMIN_TOKEN']
if (-not $adminToken) { Fail 'В .env не задан ADMIN_TOKEN.' }
$port = '8080'
if ($cfg['API_PORT']) { $port = $cfg['API_PORT'] }
$base = "http://localhost:$port"

# ── запросы к серверу (HttpClient: одинаково работает в PowerShell 5 и 7, кириллица не ломается) ──
Add-Type -AssemblyName System.Net.Http
$http = New-Object System.Net.Http.HttpClient
$http.Timeout = [TimeSpan]::FromSeconds(60)
$http.DefaultRequestHeaders.Add('X-Admin-Token', $adminToken)

function Invoke-Api([string]$Method, [string]$Path, $Body = $null) {
    $req = New-Object System.Net.Http.HttpRequestMessage((New-Object System.Net.Http.HttpMethod $Method), "$base$Path")
    if ($null -ne $Body) {
        $json = $Body | ConvertTo-Json -Compress
        $req.Content = New-Object System.Net.Http.StringContent($json, [Text.Encoding]::UTF8, 'application/json')
    }
    try {
        $resp = $http.SendAsync($req).GetAwaiter().GetResult()
    } catch {
        throw "Нет связи с сервером $base. Он запущен? Проверь: docker compose ps"
    }
    $bytes = $resp.Content.ReadAsByteArrayAsync().GetAwaiter().GetResult()
    $text = [Text.Encoding]::UTF8.GetString($bytes)
    if (-not $resp.IsSuccessStatusCode) {
        $msg = $text
        try {
            $detail = ($text | ConvertFrom-Json).detail
            if ($detail -is [string]) { $msg = $detail } elseif ($detail) { $msg = ($detail | ConvertTo-Json -Compress -Depth 5) }
        } catch { }
        throw "Сервер ответил ошибкой $([int]$resp.StatusCode): $msg"
    }
    return ($text | ConvertFrom-Json)
}

function Read-Int([string]$Prompt) {
    while ($true) {
        $s = (Read-Host $Prompt).Trim()
        $v = 0
        if ([int]::TryParse($s, [ref]$v) -and $v -ge 0) { return $v }
        Write-Host '   Нужно целое число' -ForegroundColor Yellow
    }
}

function Show-Token($Machine) {
    Write-Host ''
    Write-Host "   Токен автомата: $($Machine.token)" -ForegroundColor Green
    try { Set-Clipboard -Value $Machine.token; Write-Host '   (уже скопирован в буфер обмена)' } catch { }
}

try {
    Write-Host ''
    Write-Host '== IC Vending: первая настройка ==' -ForegroundColor Green
    $null = Invoke-Api GET '/health'

    # ── 1. кассир Kaspi ──
    Write-Host ''
    Write-Host '1. Кассир Kaspi' -ForegroundColor Cyan
    $st = Invoke-Api GET '/api/admin/kaspi/status'
    $doLogin = $true
    if ($st.connected -and $st.active) {
        Write-Host "   Уже подключён: $($st.org_name)"
        $doLogin = ((Read-Host '   Подключить заново? (y/N)') -eq 'y')
    }
    if ($doLogin) {
        Write-Host '   Вход с этого номера в другом месте (приложение Kaspi Pay, другой проект) потом выбьет эту сессию.' -ForegroundColor Yellow
        $phone = (Read-Host '   Номер кассира, 10 цифр без +7 (например 7001234567)').Trim()
        $start = Invoke-Api POST '/api/admin/kaspi/login/start' @{ phone = $phone }
        Write-Host '   SMS отправлено.'
        $ok = $false
        for ($i = 1; $i -le 3 -and -not $ok; $i++) {
            $otp = (Read-Host '   Код из SMS').Trim()
            try {
                $v = Invoke-Api POST '/api/admin/kaspi/login/verify' @{ process_id = $start.process_id; otp = $otp }
                $ok = $true
                Write-Host "   Подключено: $($v.org_name)" -ForegroundColor Green
            } catch {
                Write-Host "   $($_.Exception.Message)" -ForegroundColor Yellow
            }
        }
        if (-not $ok) { Fail 'Вход не удался. Запусти скрипт ещё раз.' }
    }

    # ── 2. автомат ──
    Write-Host ''
    Write-Host '2. Автомат' -ForegroundColor Cyan
    $code = (Read-Host '   Код автомата (Enter = ZX20000901)').Trim()
    if (-not $code) { $code = 'ZX20000901' }
    $machines = Invoke-Api GET '/api/admin/machines'
    $m = $machines | Where-Object { $_.code -eq $code } | Select-Object -First 1
    if ($m) {
        Write-Host "   Автомат $code уже есть."
        if ((Read-Host '   Выдать новый токен? Старый перестанет работать (y/N)') -eq 'y') {
            $m = Invoke-Api POST "/api/admin/machines/$($m.id)/rotate-token"
            Show-Token $m
        }
    } else {
        $name = (Read-Host '   Название (Enter = Офис)').Trim()
        if (-not $name) { $name = 'Офис' }
        $m = Invoke-Api POST '/api/admin/machines' @{ code = $code; name = $name }
        Write-Host '   Автомат создан.' -ForegroundColor Green
        Show-Token $m
    }

    # ── 3. ячейки ──
    Write-Host ''
    Write-Host '3. Товары. Пустое название = не трогать ячейку.' -ForegroundColor Cyan
    for ($n = 1; $n -le 8; $n++) {
        $cell = $m.cells | Where-Object { $_.number -eq $n } | Select-Object -First 1
        $hint = ''
        if ($cell -and $cell.title) { $hint = " [сейчас: $($cell.title), $($cell.price) тг, остаток $($cell.stock)]" }
        $title = (Read-Host "   Ячейка $n, название$hint").Trim()
        if (-not $title) { continue }
        $price = Read-Int "   Ячейка $n, цена в тенге"
        $stock = Read-Int "   Ячейка $n, сколько штук заложено"
        $null = Invoke-Api PUT "/api/admin/machines/$($m.id)/cells/$n" @{ title = $title; price = $price; stock = $stock; enabled = $true }
    }

    # ── 4. итог ──
    Write-Host ''
    Write-Host '4. Что ввести на автомате' -ForegroundColor Cyan
    $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.InterfaceAlias -notlike 'vEthernet*' } |
        Select-Object -ExpandProperty IPAddress
    foreach ($ip in $ips) { Write-Host "   Адрес сервера: http://${ip}:$port" }
    if ($m.token) { Show-Token $m } else { Write-Host '   Токен: прежний, выданный при создании автомата.' }
    Write-Host ''
    Write-Host '   Если автомат пишет «Нет связи с сервером», открой порт (PowerShell от администратора):' -ForegroundColor Yellow
    Write-Host "   New-NetFirewallRule -DisplayName 'IC Vending' -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow"
    Write-Host ''
} catch {
    Fail $_.Exception.Message
}
