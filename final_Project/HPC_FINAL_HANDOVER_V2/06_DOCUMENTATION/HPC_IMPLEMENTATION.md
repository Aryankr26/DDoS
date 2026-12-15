# HPC Implementation Architecture (`MPI + OpenMP`)

## 1. Design Philosophy

The current C++ engine (`04_SOURCE_CODE/cpp/graph_processor.cpp` and `graph_features.cpp`) avoids raw CSV parsing overhead during parallel execution by consuming sorted, 48-byte fixed-width `HPCFLOW1` binary records paired with a zero-based contiguous CSV window manifest.

Because temporal windows are independent once flows are bucketed by `window_id`, the parallelization architecture cleanly separates inter-process distribution (MPI) from intra-process thread parallelism (OpenMP):

```text
           [ Window Manifest + HPCFLOW1 Binary ]
                            |
     (MPI mode / Hybrid mode: LPT greedy partitioning by flow_count)
         /                  |                  \
     Rank 0              Rank 1     ...      Rank R-1
   (OpenMP threads)    (OpenMP threads)     (OpenMP threads)
   Thread-local ifstream + per-window sparse graph + Welford stats
         \                  |                  /
     write .rankX.part -> MPI_Barrier -> MPI_Reduce (timings/RSS)
                            |
            Rank 0 merges & sorts by window_index
```

## 2. Verification of MPI Implementation (`run_mpi`)

1. **Thread-Support Initialization:** Calls `MPI_Init_thread(&argc, &argv, MPI_THREAD_FUNNELED, &provided)` and aborts if `< MPI_THREAD_FUNNELED`. All MPI calls (`MPI_Barrier`, `MPI_Reduce`, `MPI_Finalize`) occur strictly outside `#pragma omp parallel` regions on the main thread.
2. **Deterministic Load-Balanced Partitioning (`assign_by_flow_count`):** Every rank parses the manifest and validates the binary header (`HPCFLOW1` v1, 48 bytes/record, file size match). Valid windows are sorted by descending `flow_count` (tie-broken by ascending `window_index`) using `std::stable_sort`, and greedily assigned via Longest Processing Time (LPT) to the rank with the smallest cumulative `flow_loads[rank]`. This guarantees disjoint complete windows with no `MPI_Scatter` overhead for window metadata.
3. **Zero-Window Edge Case:** When `ranks > valid_windows`, idle ranks safely write header-only `.rankX.part` files.
4. **Deterministic Merge & Integrity Check (`merge_rank_parts`):** Rank 0 reads all `.rank*.part` files, parses `window_index`, verifies exact row count equality against `valid_indices(windows).size()`, sorts by `window_index`, rejects duplicate windows, writes the deterministic final CSV, and deletes temporary `.part` files.
5. **Telemetry:** Uses `MPI_Wtime()` and `MPI_Reduce(..., MPI_MAX, 0, MPI_COMM_WORLD)` to record `max_rank_wall_seconds`, barrier/reduction `mpi_communication_seconds`, worker-summed I/O & compute phases, and max `/proc/self/status` `VmHWM` (`peak_rss_bytes`), plus `.rank_workload.csv`.

## 3. Verification of OpenMP & Hybrid Implementation (`process_indices`)

1. **Thread Configuration:** Enforces `omp_set_dynamic(0)`, `omp_set_num_threads(threads)`, and `omp_set_schedule(selected_schedule, schedule_chunk)`. In `sequential` and pure `mpi` modes, `threads` is forced to `1`.
2. **Race-Free Thread-Local I/O & Graph State:** Inside `#pragma omp parallel`, each thread opens its own `std::ifstream` to the `HPCFLOW1` file, seeks to `32 + meta.offset * 48`, reads `meta.flow_count` records into a thread-local `std::vector<FlowRecord>`, and invokes `compute_window()`.
3. **Pre-Allocated Output Slots:** `result.lines` and `result.timings` are pre-sized to `windows.size()` before the parallel region; each iteration writes only to its own unique `index`, eliminating mutex locks on the hot path.
4. **Exception Safety:** Worker exceptions are captured via a mutex-guarded `std::exception_ptr` + atomic `failed` flag and rethrown cleanly after the parallel region.

## 4. Computational Complexity per Window

For a window $w$ with $m_w$ flows, $V_w$ unique IP nodes, and $E_w$ unique directed edges:
- **Time Complexity:** $O(m_w + |V_w| + |E_w|)$ average-case using hash maps (`std::unordered_map` pre-reserved to $2m_w + 1$) and Welford online variance in `long double` (avoiding two-pass variance). Sorting edges is only enabled when `--edge-export-dir` is passed ($O(|E_w| \log |E_w|)$).
- **Space Complexity:** $O(m_w + |V_w| + |E_w|)$ per active thread (no dense $O(|V_w|^2)$ adjacency matrix). Peak memory remains $< 105\text{ MiB}$ even across 8 OpenMP threads on 50M-flow inputs.
