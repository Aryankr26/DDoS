#!/bin/bash
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
module load compiler/gcc/12.3
mkdir -p "$project_root/bin"

g++ -O3 -std=c++17 -fopenmp \
  "$project_root/src/benchmark_graph_openmp.cpp" \
  -o "$project_root/bin/benchmark_graph_openmp"
