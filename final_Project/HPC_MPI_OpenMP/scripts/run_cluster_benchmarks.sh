#!/usr/bin/env bash
# =============================================================================
# Automated PARAM Rudra Staged Pre-ML HPC Benchmark Controller
# Safe sequential submitter with --test-only gating, resume state, parity checks,
# storage guards, and automatic 194062 / completed-job audit.
# NEVER run compute binaries on login nodes; submits only via sbatch.
# =============================================================================
set -euo pipefail

DRY_RUN_ONLY=0
INCLUDE_MULTINODE=0
FILTER_SUITE="all"
FORCE_CONFIG=""
REPETITIONS="${REPETITIONS:-3}"
POLL_INTERVAL="${POLL_INTERVAL:-5}"
MIN_FREE_MIB="${MIN_FREE_MIB:-50}"
VERIFY_CHECKSUMS_DIR=""

verify_staged_checksums() {
  local stage_dir="$1"
  local expected_count="${2:-12}"
  local manifest="$stage_dir/staged_checksums.sha256"
  if [[ ! -f "$manifest" ]]; then
    echo "ERROR: Missing checksum manifest: $manifest" >&2
    return 1
  fi
  local entry_count
  entry_count="$(sed 's/\r$//' "$manifest" | grep -c '[^[:space:]]' || true)"
  if [[ "$entry_count" -ne "$expected_count" ]]; then
    echo "ERROR: Expected $expected_count checksum entries in $manifest, found $entry_count" >&2
    return 1
  fi
  (
    set -o pipefail
    cd "$stage_dir"
    sed 's/\r$//' staged_checksums.sha256 | sha256sum -c -
  )
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run-only) DRY_RUN_ONLY=1; shift ;;
    --include-multinode) INCLUDE_MULTINODE=1; shift ;;
    --suite) FILTER_SUITE="${2:?Missing --suite value}"; shift 2 ;;
    --force) FORCE_CONFIG="${2:?Missing --force config_id}"; shift 2 ;;
    --repetitions) REPETITIONS="${2:?Missing --repetitions value}"; shift 2 ;;
    --verify-checksums-dir) VERIFY_CHECKSUMS_DIR="${2:?Missing --verify-checksums-dir value}"; shift 2 ;;
    -h|--help)
      cat << 'EOF'
Usage: bash scripts/run_cluster_benchmarks.sh [options]
  --dry-run-only             Preflight checks + 194062 diagnosis + sbatch --test-only on all pending configs (no submissions)
  --include-multinode        Include optional 2-node 8-CPU MPI & Hybrid configs (skipped gracefully if test-only rejects)
  --suite SUITE              all | correctness_500k | strong_10m | weak_scaling (default: all)
  --force CONFIG_ID          Force rerun of one config_id even if completed evidence exists
  --repetitions N            Repetitions per SLURM job (default: 3)
  --verify-checksums-dir DIR Verify all 12 CRLF/LF staged checksums under DIR and exit
EOF
      exit 0
      ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

if [[ -n "$VERIFY_CHECKSUMS_DIR" ]]; then
  verify_staged_checksums "$VERIFY_CHECKSUMS_DIR" 12
  exit $?
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"

if [[ -f "$ROOT/cluster_stage_minimal/strong_10m.flows.bin" ]]; then
  STAGE_DIR="$ROOT/cluster_stage_minimal"
elif [[ -f "$ROOT/strong_10m.flows.bin" ]]; then
  STAGE_DIR="$ROOT"
else
  echo "ERROR: Could not locate staged datasets (strong_10m.flows.bin) under $ROOT or $ROOT/cluster_stage_minimal" >&2
  exit 1
fi

SLURM_SCRIPT="$ROOT/slurm/run_staged_benchmark.slurm"
RESULTS_ROOT="$ROOT/results_cluster_staged"
STATE_FILE="$RESULTS_ROOT/controller_state.tsv"
DIAG_FILE="$RESULTS_ROOT/diagnosis_194062.txt"
FAILED_DIR="$RESULTS_ROOT/failed_jobs"
mkdir -p "$RESULTS_ROOT" "$FAILED_DIR"

echo "=== [1/5] Environment, Module & Binary Validation ==="
echo "ROOT=$ROOT"
echo "STAGE_DIR=$STAGE_DIR"
module load compiler/gcc/12.3 compiler/openmpi/4.1.5
for cmd in sbatch squeue sacct sha256sum sed awk grep; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: Required cluster command missing: $cmd" >&2
    exit 1
  fi
done
PYTHON_BIN="$(command -v python3 || command -v python || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "ERROR: python3/python interpreter not found" >&2
  exit 1
fi
for req_file in \
  "$SLURM_SCRIPT" \
  "$ROOT/bin/graph_processor" \
  "$ROOT/bin/graph_processor_mpi" \
  "$ROOT/python/compare_feature_outputs.py" \
  "$STAGE_DIR/staged_checksums.sha256"; do
  if [[ ! -e "$req_file" ]]; then
    echo "ERROR: Missing required file: $req_file" >&2
    exit 1
  fi
done
if [[ ! -x "$ROOT/bin/graph_processor" || ! -x "$ROOT/bin/graph_processor_mpi" ]]; then
  echo "ERROR: Binaries not executable under $ROOT/bin (run: bash scripts/compile_cluster.sh)" >&2
  exit 1
fi

echo "=== [2/5] Staged Workload SHA-256 & Disk Space Verification ==="
verify_staged_checksums "$STAGE_DIR" 12
FREE_MIB="$(df -Pm "$ROOT" | awk 'NR==2 {print $4}')"
echo "Available space at ROOT: ${FREE_MIB} MiB (minimum required: ${MIN_FREE_MIB} MiB)"
if [[ -z "$FREE_MIB" || "$FREE_MIB" -lt "$MIN_FREE_MIB" ]]; then
  echo "ERROR: Insufficient free storage (${FREE_MIB} MiB < ${MIN_FREE_MIB} MiB)" >&2
  exit 1
fi

echo "=== [3/5] Diagnosing Historical & Suspect Jobs (194041..194062) ==="
{
  echo "=== sacct preflight ($(date -Iseconds)) ==="
  sacct -j 194041,194045,194047,194049,194053,194055,194058,194061,194062 \
    -X -P -o JobID,JobName,Account,QOS,Partition,NNodes,AllocCPUS,Elapsed,MaxRSS,State,ExitCode 2>&1 || true
  echo ""
  echo "=== 194062 logs check ==="
  for candidate in \
    "$ROOT/graph-staged-194062.out" \
    "$ROOT/graph-staged-194062.err" \
    "$RESULTS_ROOT/strong_10m/openmp/nodes_1_ranks_1_threads_8/job_194062/env_hardware.txt" \
    "$RESULTS_ROOT/strong_10m/openmp/nodes_1_ranks_1_threads_6/job_194062/env_hardware.txt"; do
    if [[ -f "$candidate" ]]; then
      echo "--- $candidate ---"
      cat "$candidate"
    fi
  done
  echo ""
  echo "=== job_194062 directories matching ==="
  find "$RESULTS_ROOT" -maxdepth 6 -name "job_194062" -exec ls -la {} + 2>/dev/null || true
} > "$DIAG_FILE"
echo "Saved preflight/194062 diagnosis to $DIAG_FILE"

verify_job_dir() {
  local job_dir="$1"
  local expected_mode="$2"
  local reps="$3"
  "$PYTHON_BIN" - "$job_dir" "$expected_mode" "$reps" << 'PYEOF'
import csv, json, sys
from pathlib import Path

job_dir = Path(sys.argv[1])
mode = sys.argv[2]
reps = int(sys.argv[3])
if not job_dir.is_dir():
    sys.exit(1)
for r in range(1, reps + 1):
    run_f = job_dir / f"repetition_{r}.run.csv"
    met_f = job_dir / f"repetition_{r}.metrics.csv"
    par_f = job_dir / f"repetition_{r}.parity.json"
    if not (run_f.is_file() and met_f.is_file() and par_f.is_file()):
        sys.exit(2)
    with run_f.open(newline="", encoding="utf-8") as fh:
        rrows = list(csv.DictReader(fh))
    if len(rrows) != 1 or int(rrows[0]["exit_code"]) != 0:
        sys.exit(3)
    with met_f.open(newline="", encoding="utf-8") as fh:
        mrows = list(csv.DictReader(fh))
    if len(mrows) != 1 or mrows[0]["mode"] != mode:
        sys.exit(4)
    par = json.loads(par_f.read_text(encoding="utf-8"))
    if par.get("status") != "PASS":
        sys.exit(5)
sys.exit(0)
PYEOF
}

find_completed_job() {
  local tier="$1"
  local mode="$2"
  local nodes="$3"
  local ranks="$4"
  local threads="$5"
  local cfg_dir="$RESULTS_ROOT/${tier}/${mode}/nodes_${nodes}_ranks_${ranks}_threads_${threads}"
  if [[ ! -d "$cfg_dir" ]]; then
    return 1
  fi
  local d
  for d in $(ls -dt "$cfg_dir"/job_* 2>/dev/null || true); do
    if verify_job_dir "$d" "$mode" "$REPETITIONS"; then
      echo "$d"
      return 0
    fi
  done
  return 1
}

init_state_header() {
  if [[ ! -f "$STATE_FILE" ]]; then
    printf "timestamp\tconfig_id\tsuite\ttier\tmode\tnodes\tranks\tthreads\tcores\tjob_id\tstatus\tdetail\n" > "$STATE_FILE"
  fi
}

record_state() {
  init_state_header
  printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n" \
    "$(date -Iseconds)" "$1" "$2" "$3" "$4" "$5" "$6" "$7" "$8" "$9" "${10}" "${11}" >> "$STATE_FILE"
}

validate_allocation_policy() {
  local tier="$1" mode="$2" nodes="$3" ranks="$4" threads="$5" ntasks_per_node="$6"
  local cores=$((ranks * threads))
  if (( nodes < 1 || ranks < 1 || threads < 1 || cores < 1 || cores > 10 )); then
    echo "Invalid CPU allocation: nodes=$nodes ranks=$ranks threads=$threads cores=$cores (limit 10)" >&2
    return 1
  fi
  if [[ "$mode" == "sequential" && "$cores" -ne 1 ]]; then
    echo "Sequential requires 1 CPU" >&2; return 1
  fi
  if [[ "$mode" == "openmp" && "$ranks" -ne 1 ]]; then
    echo "OpenMP requires ranks=1" >&2; return 1
  fi
  if [[ "$mode" == "mpi" && "$threads" -ne 1 ]]; then
    echo "Pure MPI requires threads=1" >&2; return 1
  fi
  if [[ "$mode" == "hybrid" && ( "$ranks" -lt 2 || "$threads" -lt 2 ) ]]; then
    echo "Hybrid requires ranks>=2 and threads>=2" >&2; return 1
  fi
  if [[ "$tier" =~ ^weak_p([0-9]+)$ ]]; then
    local expected_p="${BASH_REMATCH[1]}"
    if (( cores != expected_p )); then
      echo "Weak tier $tier requires $expected_p CPUs, got $cores" >&2; return 1
    fi
  fi
  if (( nodes > 1 && ntasks_per_node * nodes != ranks )); then
    echo "Multi-node layout mismatch: nodes=$nodes * ntasks_per_node=$ntasks_per_node != ranks=$ranks" >&2; return 1
  fi
  return 0
}

# Benchmark matrix: config_id|suite|tier|mode|nodes|ranks|threads|ntasks_per_node|optional
CONFIGS=(
  # Suite 1: 500k correctness across all 4 modes
  "rep500k_seq_1x1|correctness_500k|rep_500k|sequential|1|1|1|1|0"
  "rep500k_omp_1x4|correctness_500k|rep_500k|openmp|1|1|4|1|0"
  "rep500k_mpi_4x1|correctness_500k|rep_500k|mpi|1|4|1|4|0"
  "rep500k_hyb_2x2|correctness_500k|rep_500k|hybrid|1|2|2|2|0"

  # Suite 2: Strong scaling on strong_10m (10,003,107 flows, 1,305 windows)
  "strong10m_seq_1x1|strong_10m|strong_10m|sequential|1|1|1|1|0"
  "strong10m_omp_1x2|strong_10m|strong_10m|openmp|1|1|2|1|0"
  "strong10m_omp_1x4|strong_10m|strong_10m|openmp|1|1|4|1|0"
  "strong10m_omp_1x6|strong_10m|strong_10m|openmp|1|1|6|1|0"
  "strong10m_omp_1x8|strong_10m|strong_10m|openmp|1|1|8|1|0"
  "strong10m_omp_1x10|strong_10m|strong_10m|openmp|1|1|10|1|0"
  "strong10m_mpi_2x1|strong_10m|strong_10m|mpi|1|2|1|2|0"
  "strong10m_mpi_4x1|strong_10m|strong_10m|mpi|1|4|1|4|0"
  "strong10m_mpi_8x1|strong_10m|strong_10m|mpi|1|8|1|8|0"
  "strong10m_mpi_10x1|strong_10m|strong_10m|mpi|1|10|1|10|0"
  "strong10m_hyb_2x2|strong_10m|strong_10m|hybrid|1|2|2|2|0"
  "strong10m_hyb_2x4|strong_10m|strong_10m|hybrid|1|2|4|2|0"
  "strong10m_hyb_4x2|strong_10m|strong_10m|hybrid|1|4|2|4|0"
  "strong10m_hyb_2x5|strong_10m|strong_10m|hybrid|1|2|5|2|0"

  # Suite 3: Weak scaling (OpenMP P=1,2,4,6,8,10 + Pure MPI P=2,4,8,10 + Hybrid P=4,8,10)
  "weak_seq_p1|weak_scaling|weak_p1|sequential|1|1|1|1|0"
  "weak_omp_p2|weak_scaling|weak_p2|openmp|1|1|2|1|0"
  "weak_omp_p4|weak_scaling|weak_p4|openmp|1|1|4|1|0"
  "weak_omp_p6|weak_scaling|weak_p6|openmp|1|1|6|1|0"
  "weak_omp_p8|weak_scaling|weak_p8|openmp|1|1|8|1|0"
  "weak_omp_p10|weak_scaling|weak_p10|openmp|1|1|10|1|0"
  "weak_mpi_p2|weak_scaling|weak_p2|mpi|1|2|1|2|0"
  "weak_mpi_p4|weak_scaling|weak_p4|mpi|1|4|1|4|0"
  "weak_mpi_p8|weak_scaling|weak_p8|mpi|1|8|1|8|0"
  "weak_mpi_p10|weak_scaling|weak_p10|mpi|1|10|1|10|0"
  "weak_hyb_p4_2x2|weak_scaling|weak_p4|hybrid|1|2|2|2|0"
  "weak_hyb_p8_2x4|weak_scaling|weak_p8|hybrid|1|2|4|2|0"
  "weak_hyb_p8_4x2|weak_scaling|weak_p8|hybrid|1|4|2|4|0"
  "weak_hyb_p10_2x5|weak_scaling|weak_p10|hybrid|1|2|5|2|0"
)

if (( INCLUDE_MULTINODE == 1 )); then
  CONFIGS+=(
    "strong10m_mpi_n2_8x1|strong_10m|strong_10m|mpi|2|8|1|4|1"
    "strong10m_hyb_n2_2x4|strong_10m|strong_10m|hybrid|2|2|4|1|1"
  )
fi

echo "=== [4/5] Scanning Planned Configurations (suite=$FILTER_SUITE dry_run=$DRY_RUN_ONLY) ==="
init_state_header
COMPLETED_COUNT=0
PENDING_COUNT=0

for entry in "${CONFIGS[@]}"; do
  IFS='|' read -r cfg_id suite tier mode nodes ranks threads ntasks_per_node optional <<< "$entry"
  if [[ "$FILTER_SUITE" != "all" && "$suite" != "$FILTER_SUITE" ]]; then
    continue
  fi
  cores=$((ranks * threads))
  validate_allocation_policy "$tier" "$mode" "$nodes" "$ranks" "$threads" "$ntasks_per_node"

  if [[ "$FORCE_CONFIG" != "$cfg_id" ]]; then
    if existing_dir="$(find_completed_job "$tier" "$mode" "$nodes" "$ranks" "$threads")"; then
      existing_job="${existing_dir##*job_}"
      echo "[SKIP_COMPLETED] $cfg_id -> $existing_dir (job_$existing_job, 3/3 parity PASS)"
      record_state "$cfg_id" "$suite" "$tier" "$mode" "$nodes" "$ranks" "$threads" "$cores" "$existing_job" "PRESERVED_COMPLETED" "$existing_dir"
      COMPLETED_COUNT=$((COMPLETED_COUNT + 1))
      continue
    fi
  fi

  PENDING_COUNT=$((PENDING_COUNT + 1))
  FREE_MIB="$(df -Pm "$ROOT" | awk 'NR==2 {print $4}')"
  if [[ -z "$FREE_MIB" || "$FREE_MIB" -lt "$MIN_FREE_MIB" ]]; then
    echo "ERROR: Stopping before $cfg_id; free storage ${FREE_MIB} MiB < ${MIN_FREE_MIB} MiB" >&2
    exit 1
  fi

  SBATCH_ARGS=(
    "--nodes=$nodes"
    "--ntasks=$ranks"
    "--cpus-per-task=$threads"
  )
  if (( nodes > 1 )); then
    SBATCH_ARGS+=("--ntasks-per-node=$ntasks_per_node")
  fi
  EXPORT_ARG="ALL,STAGE_DIR=$STAGE_DIR,WORKLOAD_TIER=$tier,BENCH_MODE=$mode,CORE_COUNT=$cores,REPETITIONS=$REPETITIONS,KEEP_OUTPUTS=0"

  echo "--- [$cfg_id] sbatch --test-only (tier=$tier mode=$mode nodes=$nodes ranks=$ranks threads=$threads cores=$cores) ---"
  set +e
  TEST_OUT="$(sbatch --test-only "${SBATCH_ARGS[@]}" --export="$EXPORT_ARG" "$SLURM_SCRIPT" 2>&1)"
  TEST_RC=$?
  set -e
  echo "$TEST_OUT"

  if (( TEST_RC != 0 )); then
    if (( optional == 1 )); then
      echo "[SKIP_OPTIONAL] $cfg_id rejected by sbatch --test-only (optional multi-node)"
      record_state "$cfg_id" "$suite" "$tier" "$mode" "$nodes" "$ranks" "$threads" "$cores" "NONE" "SKIPPED_TEST_ONLY" "$TEST_OUT"
      continue
    fi
    echo "ERROR: sbatch --test-only failed for mandatory config $cfg_id" >&2
    record_state "$cfg_id" "$suite" "$tier" "$mode" "$nodes" "$ranks" "$threads" "$cores" "NONE" "FAILED_TEST_ONLY" "$TEST_OUT"
    exit 1
  fi

  if (( DRY_RUN_ONLY == 1 )); then
    record_state "$cfg_id" "$suite" "$tier" "$mode" "$nodes" "$ranks" "$threads" "$cores" "DRYRUN" "TEST_ONLY_OK" "$TEST_OUT"
    continue
  fi

  JOB_ID="$(sbatch --parsable "${SBATCH_ARGS[@]}" --export="$EXPORT_ARG" "$SLURM_SCRIPT" | cut -d';' -f1)"
  if [[ ! "$JOB_ID" =~ ^[0-9]+$ ]]; then
    echo "ERROR: Invalid JOB_ID returned by sbatch --parsable: '$JOB_ID'" >&2
    exit 1
  fi
  echo "[SUBMITTED] $cfg_id -> Job ID $JOB_ID"
  record_state "$cfg_id" "$suite" "$tier" "$mode" "$nodes" "$ranks" "$threads" "$cores" "$JOB_ID" "SUBMITTED" "squeue polling started"

  while squeue -j "$JOB_ID" -h -o "%T" 2>/dev/null | grep -q .; do
    sleep "$POLL_INTERVAL"
  done

  SACCT_LINE=""
  for attempt in 1 2 3 4 5 6; do
    SACCT_LINE="$(sacct -j "$JOB_ID" -X -n -P -o JobID,State,ExitCode,Elapsed,MaxRSS,NNodes,AllocCPUS 2>/dev/null | head -n1 || true)"
    JOB_STATE="$(echo "$SACCT_LINE" | awk -F'|' '{print $2}' | awk '{print $1}')"
    if [[ -n "$JOB_STATE" && "$JOB_STATE" != "PENDING" && "$JOB_STATE" != "RUNNING" && "$JOB_STATE" != "COMPLETING" ]]; then
      break
    fi
    sleep 5
  done
  echo "[SACCT] $SACCT_LINE"

  JOB_STATE="$(echo "$SACCT_LINE" | awk -F'|' '{print $2}' | awk '{print $1}')"
  JOB_EXIT="$(echo "$SACCT_LINE" | awk -F'|' '{print $3}')"
  JOB_MAXRSS="$(echo "$SACCT_LINE" | awk -F'|' '{print $5}')"
  JOB_DIR="$RESULTS_ROOT/${tier}/${mode}/nodes_${nodes}_ranks_${ranks}_threads_${threads}/job_${JOB_ID}"
  mkdir -p "$JOB_DIR"
  echo "$SACCT_LINE" > "$JOB_DIR/sacct_record.txt"
  for logext in out err; do
    if [[ -f "$ROOT/graph-staged-${JOB_ID}.${logext}" ]]; then
      cp -f "$ROOT/graph-staged-${JOB_ID}.${logext}" "$JOB_DIR/"
    fi
  done

  if [[ "$JOB_STATE" != "COMPLETED" || "$JOB_EXIT" != "0:0" ]]; then
    echo "ERROR: Job $JOB_ID ($cfg_id) did not complete cleanly: state=$JOB_STATE exit=$JOB_EXIT" >&2
    cp -a "$JOB_DIR" "$FAILED_DIR/" || true
    record_state "$cfg_id" "$suite" "$tier" "$mode" "$nodes" "$ranks" "$threads" "$cores" "$JOB_ID" "FAILED_SLURM" "$SACCT_LINE"
    exit 1
  fi

  if ! verify_job_dir "$JOB_DIR" "$mode" "$REPETITIONS"; then
    echo "ERROR: Job $JOB_ID ($cfg_id) failed repetition/metrics/parity validation in $JOB_DIR" >&2
    cp -a "$JOB_DIR" "$FAILED_DIR/" || true
    record_state "$cfg_id" "$suite" "$tier" "$mode" "$nodes" "$ranks" "$threads" "$cores" "$JOB_ID" "FAILED_VALIDATION" "$JOB_DIR"
    exit 1
  fi

  echo "[VERIFIED_PASS] $cfg_id -> job_${JOB_ID} (MaxRSS=$JOB_MAXRSS, ${REPETITIONS}/${REPETITIONS} parity PASS)"
  record_state "$cfg_id" "$suite" "$tier" "$mode" "$nodes" "$ranks" "$threads" "$cores" "$JOB_ID" "COMPLETED" "MaxRSS=$JOB_MAXRSS"
  COMPLETED_COUNT=$((COMPLETED_COUNT + 1))
done

echo "=== [5/5] Summary ==="
echo "Preserved/Completed configs: $COMPLETED_COUNT | Pending/Processed this run: $PENDING_COUNT"
if (( DRY_RUN_ONLY == 1 )); then
  echo "Dry-run completed cleanly. Run without --dry-run-only to execute pending configurations."
else
  sacct -u "$USER" -S today -X -o JobID,JobName%14,Partition,NNodes,AllocCPUS,Elapsed,MaxRSS,State,ExitCode > "$RESULTS_ROOT/sacct_summary.txt" || true
  if "$PYTHON_BIN" "$ROOT/python/analyze_staged_cluster_results.py" --results-dir "$RESULTS_ROOT" --stage-dir "$STAGE_DIR" --out-dir "$RESULTS_ROOT/analysis" 2>/dev/null; then
    echo "Generated cluster analysis summaries under $RESULTS_ROOT/analysis"
  else
    echo "Raw metrics saved under $RESULTS_ROOT (transfer archive to Windows or run analyze_staged_cluster_results.py)"
  fi
fi
