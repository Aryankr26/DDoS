# Performance report

## Evidence status

Local sequential/OpenMP results are recorded in `D:\HPC\derived\hpc_benchmark_summary.csv`. Four sequential and four six-thread OpenMP full-data runs produced average times of approximately 141.3 s and 127.3 s respectively, an exploratory 1.11x mean ratio with substantial run-to-run variance. This is not a statistically conclusive speedup.

The shared graph implementation's local smoke output matched the Python reference on 90,000 flows and 604 windows. PARAM Rudra MPI and hybrid executions matched an independent Python reference on a 20,000-flow sample, but these correctness runs are too small to support performance conclusions. A trivial CUDA kernel ran on the A100, but no GPU graph or ML workload has been implemented or benchmarked. No cluster performance, GPU speedup, or multi-node results are claimed.

## Cluster results

No meaningful cluster performance results have been entered. Smoke jobs 191389, 191390, 191404, and 191405 are correctness checks only. Populate future performance tables only from repeated, matched full-data runs, with preserved job logs and benchmark/correctness CSVs. Report exact input size, rank/thread/GPU configuration, full-pipeline wall time, correctness status, and resource metadata.
