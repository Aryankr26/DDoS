#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
module load compiler/gcc/12.3 compiler/openmpi/4.1.5
mkdir -p "$root/bin"

g++ -O3 -std=c++17 -Wall -Wextra -Wpedantic -fopenmp \
  "$root/src/graph_features.cpp" "$root/src/graph_processor.cpp" \
  -o "$root/bin/graph_processor"

mpicxx -O3 -std=c++17 -Wall -Wextra -Wpedantic -fopenmp -DHPC_USE_MPI \
  "$root/src/graph_features.cpp" "$root/src/graph_processor.cpp" \
  -o "$root/bin/graph_processor_mpi"
