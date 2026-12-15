$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$build = Join-Path $root 'build'
New-Item -ItemType Directory -Path $build -Force | Out-Null
$cxx = Get-Command g++ -ErrorAction Stop
$common = @('-std=c++17', '-O2', '-Wall', '-Wextra', '-Wpedantic', '-fopenmp')
$engine = @(
  (Join-Path $root 'src\graph_features.cpp'),
  (Join-Path $root 'src\graph_processor.cpp')
)
$processor = Join-Path $build 'graph_processor.exe'
& $cxx.Source @common $engine '-lpsapi' '-o' $processor
if ($LASTEXITCODE -ne 0) { throw "Local graph processor build failed ($LASTEXITCODE)" }

$test = Join-Path $build 'test_graph_features.exe'
& $cxx.Source @common `
  (Join-Path $root 'src\graph_features.cpp') `
  (Join-Path $root 'tests\test_graph_features.cpp') `
  '-lpsapi' '-o' $test
if ($LASTEXITCODE -ne 0) { throw "Graph feature test build failed ($LASTEXITCODE)" }
Write-Output "Built $processor"
Write-Output "Built $test"
