$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root 'build\graph_processor.exe'
$dataDir = Join-Path $root 'data_prepared'
$refDir = Join-Path $root 'results_full'
$outDir = Join-Path $root 'results_local_scaling'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$benchCsv = Join-Path $outDir 'local_scaling_benchmark_results.csv'
if (Test-Path $benchCsv) { Remove-Item $benchCsv }
$metaCsv = Join-Path $outDir 'local_scaling_runs.csv'
"split,mode,threads,repetition,parity_status,max_abs_float_error" | Out-File -Encoding utf8 $metaCsv

$python = Join-Path $root '.venv\Scripts\python.exe'
$comparer = Join-Path $root 'python\compare_feature_outputs.py'

$configs = @(
    @{mode='sequential'; threads=1},
    @{mode='openmp'; threads=2},
    @{mode='openmp'; threads=4},
    @{mode='openmp'; threads=6},
    @{mode='openmp'; threads=8}
)

foreach ($split in @('train', 'test', 'external_validation')) {
    $inputBin = Join-Path $dataDir "$split.flows.bin"
    $manifest = Join-Path $dataDir "$split.windows.csv"
    $expected = Join-Path $refDir "$split.features.csv"
    foreach ($cfg in $configs) {
        for ($rep = 1; $rep -le 3; $rep++) {
            $tmpOut = Join-Path $outDir "${split}_$($cfg.mode)_t$($cfg.threads)_r${rep}.features.csv"
            Write-Host "Running split=$split mode=$($cfg.mode) threads=$($cfg.threads) rep=$rep..."
            & $exe --mode $cfg.mode --threads $cfg.threads --schedule static --input $inputBin --manifest $manifest --output $tmpOut --benchmark $benchCsv
            if ($LASTEXITCODE -ne 0) { throw "Failed $split $($cfg.mode) t=$($cfg.threads) r=$rep" }
            if ($rep -eq 1) {
                $parityJson = Join-Path $outDir "${split}_$($cfg.mode)_t$($cfg.threads).parity.json"
                & $python $comparer --expected $expected --actual $tmpOut --report $parityJson
                if ($LASTEXITCODE -ne 0) { throw "Parity failed $split $($cfg.mode) t=$($cfg.threads)" }
                $pj = Get-Content $parityJson | ConvertFrom-Json
                "$split,$($cfg.mode),$($cfg.threads),$rep,$($pj.status),$($pj.max_abs_float_error)" | Out-File -Append -Encoding utf8 $metaCsv
            } else {
                "$split,$($cfg.mode),$($cfg.threads),$rep,NOT_RECHECKED_REP1_VERIFIED," | Out-File -Append -Encoding utf8 $metaCsv
            }
            Remove-Item $tmpOut -Force
        }
    }
}
Write-Host "DONE local scaling benchmark"
