# Prueba las 4 APIs.  Ejecutar con:  powershell -ExecutionPolicy Bypass -File test.ps1
function Call($method, $url, $body) {
    Write-Host "$method $url" -ForegroundColor Cyan
    try {
        $json = if ($body) { $body | ConvertTo-Json } else { $null }
        $r = Invoke-RestMethod -Method $method -Uri $url -ContentType 'application/json' -Body $json
        Write-Host "  $($r | ConvertTo-Json -Compress)" -ForegroundColor Green
        return $r
    } catch {
        Write-Host "  [$([int]$_.Exception.Response.StatusCode)] $($_.ErrorDetails.Message)" -ForegroundColor Red
    }
}

Write-Host "`n=== USERS API (Python :8000) ===" -ForegroundColor Yellow
Call GET http://localhost:8000/health | Out-Null
$u = Call POST http://localhost:8000/users @{ name = 'Ana'; email = "ana$(Get-Random)@mail.com"; password = '1234' }
Call GET http://localhost:8000/users | Out-Null
Call GET "http://localhost:8000/users/$($u.id)" | Out-Null
Call PUT "http://localhost:8000/users/$($u.id)" @{ name = 'Ana Maria' } | Out-Null
Call DELETE "http://localhost:8000/users/$($u.id)" | Out-Null

Write-Host "`n=== AUTH API (Java :8001) ===" -ForegroundColor Yellow
Call GET  http://localhost:8001/health | Out-Null
Call POST http://localhost:8001/login @{ username = 'admin'; password = 'admin123' } | Out-Null
Call POST http://localhost:8001/login @{ username = 'admin'; password = 'mala' } | Out-Null
Call GET  http://localhost:8001/logins | Out-Null

Write-Host "`n=== ORDERS API (Go :8002) ===" -ForegroundColor Yellow
Call GET http://localhost:8002/health | Out-Null
$o = Call POST http://localhost:8002/orders @{ customer = 'Ana'; product = 'Laptop'; quantity = 1; total = 1200 }
Call GET http://localhost:8002/orders | Out-Null
Call GET "http://localhost:8002/orders/$($o.id)" | Out-Null
Call PUT "http://localhost:8002/orders/$($o.id)" @{ status = 'enviado' } | Out-Null
Call DELETE "http://localhost:8002/orders/$($o.id)" | Out-Null

Write-Host "`n=== PRODUCTS API (JavaScript :8003) ===" -ForegroundColor Yellow
Call GET http://localhost:8003/health | Out-Null
$p = Call POST http://localhost:8003/products @{ name = 'Mouse'; description = 'Inalambrico'; price = 25.5; stock = 10 }
Call GET http://localhost:8003/products | Out-Null
Call GET "http://localhost:8003/products/$($p.id)" | Out-Null
Call PUT "http://localhost:8003/products/$($p.id)" @{ stock = 8 } | Out-Null
Call DELETE "http://localhost:8003/products/$($p.id)" | Out-Null
