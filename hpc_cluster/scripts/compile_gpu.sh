#!/bin/bash
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
module load compiler/gcc/12.3 cuda/12.3

cuda_extra_include="${CUDA_EXTRA_INCLUDE:-$project_root/sys_inc}"
if [[ ! -d "$cuda_extra_include" ]]; then
  echo "ERROR: expected site workaround include directory at $cuda_extra_include" >&2
  echo 'Set CUDA_EXTRA_INCLUDE to the verified include directory, or stage sys_inc as described in ENVIRONMENT_VERIFICATION.md.' >&2
  exit 1
fi

mkdir -p "$project_root/bin"
nvcc -O3 -std=c++17 -arch=sm_80 -lineinfo \
  -Xcompiler "-idirafter $cuda_extra_include" \
  -I"$project_root/src" \
  "$project_root/src/benchmark_graph_gpu.cu" \
  -o "$project_root/bin/benchmark_graph_gpu"
