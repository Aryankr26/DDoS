#!/bin/bash
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
module load compiler/gcc/12.3 compiler/openmpi/4.1.5
mkdir -p "$project_root/bin"

mpicxx -O3 -std=c++17 -Wall -Wextra -Wpedantic -fopenmp \
  -I"$project_root/src" \
  "$project_root/src/benchmark_graph_hybrid.cpp" \
  -o "$project_root/bin/benchmark_graph_hybrid"
