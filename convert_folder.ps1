<#
.SYNOPSIS
    批量把 PMX/PMD 转成 FBX —— 每个模型单独起一个 Blender 进程。

.DESCRIPTION
    为什么不直接在 Blender 里循环（pmx2fbx.py --recursive）：
    一次会话里连续导入几十个模型，Blender 的内存会越滚越大（贴图解码后尤其吃内存，
    几张 8K 的 Normal Map 就是几个 GB），最终在某个模型上以
    EXCEPTION_ACCESS_VIOLATION (0xC0000005) 崩溃，而且崩在第几个模型上不固定。

    这个脚本每个模型都新起一个 Blender 进程，内存完全隔离：
      · 崩一个不影响其他
      · 支持 -SkipExisting 断点续跑
      · 每个模型的成败、体积、耗时都有记录

    兼容 Windows PowerShell 5.1 与 PowerShell 7。
    如果提示"禁止运行脚本"，用：
        powershell -ExecutionPolicy Bypass -File .\convert_folder.ps1 <源> <目标>

.PARAMETER Source
    源目录，递归扫描其中的 .pmx / .pmd

.PARAMETER Destination
    输出目录，会镜像源目录的结构

.PARAMETER Embed
    把贴图嵌进 FBX（单文件）。不加则输出 .fbx + 同名 .fbm 贴图文件夹

.PARAMETER SkipExisting
    已存在且非空的 FBX 直接跳过（断点续跑用）

.PARAMETER Scale
    单位换算系数，默认 0.08

.EXAMPLE
    .\convert_folder.ps1 "D:\模型\原神" "D:\输出\原神_FBX"

.EXAMPLE
    .\convert_folder.ps1 "D:\模型\原神" "D:\输出\原神_FBX" -SkipExisting
#>
param(
    [Parameter(Mandatory = $true, Position = 0)][string]$Source,
    [Parameter(Mandatory = $true, Position = 1)][string]$Destination,
    [switch]$Embed,
    [switch]$SkipExisting,
    [double]$Scale = 0.08,
    [string]$Blender = "C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe",
    [string]$Script = ""
)

$ErrorActionPreference = 'Continue'
$env:PYTHONIOENCODING = 'utf-8'

if ([string]::IsNullOrEmpty($Script)) { $Script = Join-Path $PSScriptRoot 'pmx2fbx.py' }

if (-not (Test-Path -LiteralPath $Blender)) { throw "Blender not found: $Blender" }
if (-not (Test-Path -LiteralPath $Script)) { throw "Converter script not found: $Script" }
if (-not (Test-Path -LiteralPath $Source)) { throw "Source not found: $Source" }

$Source = (Resolve-Path -LiteralPath $Source).Path
if (-not (Test-Path -LiteralPath $Destination)) {
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
}
$Destination = (Resolve-Path -LiteralPath $Destination).Path

# PS 5.1 的 .NET Framework 没有 [IO.Path]::GetRelativePath，自己算
$srcPrefix = $Source.TrimEnd('\') + '\'
function Get-RelPath([string]$full) {
    if ($full.StartsWith($srcPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        return $full.Substring($srcPrefix.Length)
    }
    return [IO.Path]::GetFileName($full)
}

$models = @(Get-ChildItem -LiteralPath $Source -Recurse -File |
    Where-Object { $_.Extension -eq '.pmx' -or $_.Extension -eq '.pmd' } |
    Sort-Object FullName)

if ($models.Count -eq 0) { throw "No .pmx/.pmd found in: $Source" }

Write-Host ""
Write-Host "Source : $Source"
Write-Host "Output : $Destination"
Write-Host "Models : $($models.Count)" -ForegroundColor Cyan
Write-Host ("=" * 78)

$results = @()
$index = 0
$wall = [Diagnostics.Stopwatch]::StartNew()

foreach ($m in $models) {
    $index++
    $rel = Get-RelPath $m.FullName
    $out = Join-Path $Destination ([IO.Path]::ChangeExtension($rel, '.fbx'))
    # 注意：PS 5.1 里 Split-Path 的 -LiteralPath 与 -Parent 属于不同参数集，不能同时用
    $outDir = [IO.Path]::GetDirectoryName($out)
    if (-not (Test-Path -LiteralPath $outDir)) {
        New-Item -ItemType Directory -Force -Path $outDir | Out-Null
    }

    $tag = "[$index/$($models.Count)]"

    if ($SkipExisting -and (Test-Path -LiteralPath $out) -and (Get-Item -LiteralPath $out).Length -gt 0) {
        $mb = [math]::Round((Get-Item -LiteralPath $out).Length / 1MB, 2)
        Write-Host "$tag $rel  -- skipped ($mb MB)" -ForegroundColor DarkGray
        $results += New-Object PSObject -Property @{ Model = $rel; Status = 'skip'; MB = $mb; Sec = 0; Tex = '-' }
        continue
    }

    $blenderArgs = @('--background', '--python', $Script, '--', $m.FullName, $out, "--scale=$Scale")
    if ($Embed) { $blenderArgs += '--embed' }

    $log = Join-Path $env:TEMP ("pmx2fbx_" + [guid]::NewGuid().ToString('N') + ".log")
    $sw = [Diagnostics.Stopwatch]::StartNew()

    & $Blender @blenderArgs *>&1 | Out-File -FilePath $log -Encoding utf8
    $exitCode = $LASTEXITCODE
    $sw.Stop()

    $ok = (Test-Path -LiteralPath $out) -and (Get-Item -LiteralPath $out).Length -gt 0

    # 解析转换器输出的机器可读行：RESULT|name=...|verts=...|tex=21/21|mb=1.85|...
    # 全 ASCII，避免中文在不同编码下匹配不上
    $tex = '-'
    $stats = ''
    $resLine = @(Select-String -Path $log -Pattern 'RESULT\|' -ErrorAction SilentlyContinue)
    if ($resLine.Count -gt 0) {
        $line = $resLine[$resLine.Count - 1].Line
        if ($line -match 'tex=(\d+)/(\d+)') { $tex = "$($Matches[1])/$($Matches[2])" }
        if ($line -match 'verts=(\d+)\|faces=(\d+)\|bones=(\d+)') {
            $stats = "v$($Matches[1]) f$($Matches[2]) b$($Matches[3])"
        }
    }

    if ($ok) {
        $mb = [math]::Round((Get-Item -LiteralPath $out).Length / 1MB, 2)
        $sec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        $warn = ''
        if ($tex -like '0/*') { $warn = '  [WARN] NO TEXTURE' }
        Write-Host "$tag $rel  ->  $mb MB  (${sec}s, tex $tex, $stats)$warn" -ForegroundColor Green
        $results += New-Object PSObject -Property @{ Model = $rel; Status = 'ok'; MB = $mb; Sec = $sec; Tex = $tex }
    }
    else {
        $sec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        Write-Host "$tag $rel  ->  FAILED (exit $exitCode, ${sec}s)" -ForegroundColor Red
        Write-Host "        log: $log" -ForegroundColor DarkYellow
        Get-Content -LiteralPath $log -Tail 6 -ErrorAction SilentlyContinue |
            ForEach-Object { Write-Host "        | $_" -ForegroundColor DarkGray }
        $results += New-Object PSObject -Property @{ Model = $rel; Status = "fail($exitCode)"; MB = 0; Sec = $sec; Tex = $tex }
    }

    Remove-Item -LiteralPath $log -Force -ErrorAction SilentlyContinue
}

$wall.Stop()

Write-Host ("=" * 78)
$results | Select-Object Model, Status, MB, Sec, Tex | Format-Table -AutoSize

$okCount = @($results | Where-Object { $_.Status -eq 'ok' }).Count
$skipCount = @($results | Where-Object { $_.Status -eq 'skip' }).Count
$failList = @($results | Where-Object { $_.Status -like 'fail*' })
$totalMB = [math]::Round((@($results | Measure-Object -Property MB -Sum)[0].Sum), 2)

Write-Host ""
Write-Host "TOTAL $($results.Count): ok $okCount, skipped $skipCount, failed $($failList.Count)" `
    -ForegroundColor $(if ($failList.Count -gt 0) { 'Yellow' } else { 'Green' })
Write-Host "FBX total $totalMB MB, elapsed $([math]::Round($wall.Elapsed.TotalMinutes,1)) min"
if ($failList.Count -gt 0) {
    Write-Host "Failed models:" -ForegroundColor Red
    $failList | ForEach-Object { Write-Host "  - $($_.Model)" }
}
