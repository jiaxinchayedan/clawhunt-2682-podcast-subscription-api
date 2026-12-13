# curl smoke evidence (PowerShell 5.1; ASCII only on purpose).
#
# 1) start the API:   uvicorn app.main:app --host 127.0.0.1 --port 8099
# 2) run this file:   powershell -NoProfile -File scripts/evidence_curl.ps1
#
# Request bodies are read from files (evidence/req_*.json) because PowerShell
# strips double quotes from inline -d arguments.
# jq is NOT installed on this machine, so raw curl output is kept as is; the
# equivalent jq pipelines are listed in README under evidence-and-limits.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Base = if ($env:API_BASE) { $env:API_BASE } else { 'http://127.0.0.1:8099' }
$Out = Join-Path $Root 'evidence'
$Json = 'Content-Type: application/json'
$NL = [string][char]10
$Fmt = $NL + 'HTTP %{http_code}' + $NL

function Step($name, $argv) {
    Write-Output ('### ' + $name)
    & curl.exe -sS -w $Fmt @argv
}

Step 'POST subscriptions (first, expect 201)' @('-X','POST',"$Base/api/mini/podcast/subscriptions",'-H','X-User-Id: u_a01','-H',$Json,'-d',"@$Out/req_subscribe.json")
Step 'POST subscriptions (repeat, expect 200 + same id)' @('-X','POST',"$Base/api/mini/podcast/subscriptions",'-H','X-User-Id: u_a01','-H',$Json,'-d',"@$Out/req_subscribe.json")
Step 'POST subscribe-quota accept #1' @('-X','POST',"$Base/api/mini/podcast/subscribe-quota",'-H','X-User-Id: u_a02','-H',$Json,'-d',"@$Out/req_quota_accept.json")
Step 'POST subscribe-quota accept #2' @('-X','POST',"$Base/api/mini/podcast/subscribe-quota",'-H','X-User-Id: u_a02','-H',$Json,'-d',"@$Out/req_quota_accept.json")
Step 'POST subscribe-quota accept #3' @('-X','POST',"$Base/api/mini/podcast/subscribe-quota",'-H','X-User-Id: u_a02','-H',$Json,'-d',"@$Out/req_quota_accept.json")
Step 'GET subscriptions/me (expect remaining_remind_count=3)' @("$Base/api/mini/podcast/subscriptions/me",'-H','X-User-Id: u_a02')
Step 'POST subscribe-quota ban (expect available_count=0, needs_guide=true)' @('-X','POST',"$Base/api/mini/podcast/subscribe-quota",'-H','X-User-Id: u_a02','-H',$Json,'-d',"@$Out/req_quota_ban.json")
Step 'DELETE subscriptions?column_id=col_ops' @('-X','DELETE',"$Base/api/mini/podcast/subscriptions?column_id=col_ops",'-H','X-User-Id: u_a01')
Step 'GET admin stats' @("$Base/api/admin/podcast/subscriptions/stats",'-H','X-User-Id: admin_a01')
Step 'GET admin stats without login (expect 401)' @("$Base/api/admin/podcast/subscriptions/stats")
