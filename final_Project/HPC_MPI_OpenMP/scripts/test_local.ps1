$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot 'build_local.ps1')
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
& (Join-Path $root 'build\test_graph_features.exe')
if ($LASTEXITCODE -ne 0) { throw "Graph feature tests failed ($LASTEXITCODE)" }

$venvPython = Join-Path $root '.venv\Scripts\python.exe'
$python = if (Test-Path $venvPython) { $venvPython } else { (Get-Command python -ErrorAction Stop).Source }
& $python -m py_compile `
  (Join-Path $root 'python\audit_dataset.py') `
  (Join-Path $root 'python\prepare_inputs.py') `
  (Join-Path $root 'python\validate_features.py') `
  (Join-Path $root 'python\compare_feature_outputs.py') `
  (Join-Path $root 'python\validate_cluster_matrix.py') `
  (Join-Path $root 'python\create_mpi_smoke_fixture.py') `
  (Join-Path $root 'python\export_representative_graphs.py') `
  (Join-Path $root 'python\summarize_cluster_benchmarks.py')
if ($LASTEXITCODE -ne 0) { throw 'Python syntax validation failed' }

$fixture = Join-Path $root 'data_prepared_synthetic'
& $python (Join-Path $root 'python\create_mpi_smoke_fixture.py') --output-dir $fixture
if ($LASTEXITCODE -ne 0) { throw 'Synthetic smoke fixture generation failed' }
$smokeOutput = Join-Path $root 'build\synthetic_smoke'
New-Item -ItemType Directory -Path $smokeOutput -Force | Out-Null
foreach ($mode in @('sequential', 'openmp')) {
  $threads = if ($mode -eq 'openmp') { '2' } else { '1' }
  $outputName = if ($mode -eq 'openmp') { 'openmp.features.csv' } else { 'train.features.csv' }
  $output = Join-Path $smokeOutput $outputName
  & (Join-Path $root 'build\graph_processor.exe') `
    --mode $mode `
    --threads $threads `
    --schedule static `
    --input (Join-Path $fixture 'train.flows.bin') `
    --manifest (Join-Path $fixture 'train.windows.csv') `
    --output $output
  if ($LASTEXITCODE -ne 0) { throw "Synthetic $mode smoke run failed" }
  if ($mode -eq 'sequential') { $reference = $output }
}
& $python (Join-Path $root 'python\validate_features.py') `
  --input-dir $fixture `
  --output-dir $smokeOutput `
  --splits train
if ($LASTEXITCODE -ne 0) { throw 'Synthetic independent reference validation failed' }
& $python (Join-Path $root 'python\compare_feature_outputs.py') `
  --expected $reference `
  --actual (Join-Path $smokeOutput 'openmp.features.csv')
if ($LASTEXITCODE -ne 0) { throw 'Synthetic OpenMP parity failed' }
