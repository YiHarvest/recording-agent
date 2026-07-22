[CmdletBinding()]
param([ValidateSet("Install","Start","Stop","Restart","Status","Logs")][string]$Action="Install")
$ErrorActionPreference="Stop"
$ProjectDir=Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir
function Assert-DockerDesktop {
  if(-not(Get-Command docker -ErrorAction SilentlyContinue)){throw "未找到 Docker。请安装 Docker Desktop for Windows，并启用 WSL2 后端。"}
  docker info *> $null
  if($LASTEXITCODE -ne 0){throw "Docker Desktop 尚未启动。请启动后重试。"}
  docker compose version *> $null
  if($LASTEXITCODE -ne 0){throw "当前 Docker Desktop 不包含 Compose v2。请升级 Docker Desktop。"}
}
function New-LocalEnv {
  if(Test-Path ".env"){return $true}
  Copy-Item ".env.example" ".env"
  $bytes=New-Object byte[] 32
  $rng=New-Object Security.Cryptography.RNGCryptoServiceProvider
  $rng.GetBytes($bytes)
  $rng.Dispose()
  $password=([BitConverter]::ToString($bytes)-replace '-','').ToLowerInvariant()
  $content=(Get-Content ".env" -Raw).Replace("请生成高强度数据库密码",$password)
  [IO.File]::WriteAllText((Join-Path $ProjectDir ".env"),$content,(New-Object Text.UTF8Encoding($false)))
  Write-Host "已创建 .env 并生成独立数据库密码。" -ForegroundColor Green
  Write-Host "请填写 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL，然后再次运行本脚本。" -ForegroundColor Yellow
  return $false
}
function Assert-LlmConfig {
  $pairs=@{}
  Get-Content ".env" | ForEach-Object { if($_ -match '^([^#=]+)=(.*)$') { $pairs[$matches[1].Trim()]=$matches[2].Trim() } }
  foreach($name in @("POSTGRES_PASSWORD","LLM_BASE_URL","LLM_API_KEY","LLM_MODEL")){
    if((-not $pairs.ContainsKey($name)) -or [string]::IsNullOrWhiteSpace($pairs[$name]) -or ($pairs[$name] -match "你的|请生成")){throw ".env 中的 $name 尚未正确填写。"}
  }
}
Assert-DockerDesktop
switch($Action){
  "Install" {if(-not (New-LocalEnv)){exit 0};Assert-LlmConfig;New-Item -ItemType Directory -Force -Path "recordings","recordings\result" *> $null;docker build -t recording-agent:local .;if($LASTEXITCODE -ne 0){throw "镜像构建失败。"};docker compose up -d --no-build;if($LASTEXITCODE -ne 0){throw "服务启动失败。"};Write-Host "安装完成：http://127.0.0.1:8765" -ForegroundColor Green;Start-Process "http://127.0.0.1:8765"}
  "Start" {Assert-LlmConfig;docker compose up -d --no-build;Start-Process "http://127.0.0.1:8765"}
  "Stop" {docker compose stop}
  "Restart" {Assert-LlmConfig;docker compose up -d --no-build --force-recreate api worker}
  "Status" {docker compose ps}
  "Logs" {docker compose logs -f api worker}
}
