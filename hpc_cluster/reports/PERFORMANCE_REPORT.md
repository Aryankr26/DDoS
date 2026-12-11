# Performance report

## Scope and storage limitation

The complete CIC-DDoS2019 input contains 18 CSV files, 70,427,637 flows,
approximately 28.9 GiB uncompressed. The home filesystem was at 100% utilization
with less than 1 MiB and fewer than 600 free inodes; `/scratch/amitkumar` is not
writable and no alternate project storage was available. A representative
subset of 9 CSV files (5 from `01-12`, 4 from `03-11`) containing 36,062,303
flows (51.2% of full flow count) was staged. The largest TFTP file and eight
other CSVs were not included. Therefore these cluster measurements are
representative-subset results, not full-dataset results.

Staged files:

- `01-12/DrDoS_DNS.csv` — 5,074,413 flows
- `01-12/DrDoS_MSSQL.csv` — 4,524,498 flows
- `01-12/DrDoS_NetBIOS.csv` — 4,094,986 flows
- `01-12/DrDoS_SNMP.csv` — 5,161,377 flows
- `01-12/DrDoS_UDP.csv` — 3,136,802 flows
- `03-11/MSSQL.csv` — 5,775,786 flows
- `03-11/Portmap.csv` — 191,694 flows
- `03-11/Syn.csv` — 4,320,541 flows
- `03-11/UDP.csv` — 3,782,206 flows

The resulting graph has 5,530 capture-scoped windows and 29,171 unique directed
edges.

## First benchmark set

Jobs 191626-191629 ran concurrently on `rdcn20` for CPU/MPI/Hybrid and on
`rdgpu01` for GPU. They completed with exit code `0:0`.

| Implementation | Shape | Job | Wall time (s) | Throughput (flows/s) |
|---|---|---:|---:|---:|
| Sequential | 1 thread | 191626 | 32.08778762 | 1,123,863.802 |
| OpenMP | 8 threads | 191626 | 19.03731105 | 1,894,296.044 |
| MPI | 8 ranks | 191627 | 7.832867236 | 4,603,972.200 |
| Hybrid | 4 ranks x 2 threads | 191628 | 9.963023575 | 3,619,614.340 |
| CUDA A100 | 1 GPU, chunk 65536 | 191629 | 30.176437077 | 1,195,048.405 |

## Serially scheduled repeat

To reduce concurrent-resource contention, jobs 191670, 191672, 191673, and
191674 were subsequently run one at a time. Each completed with exit code
`0:0`.

| Implementation | Shape | Job | Wall time (s) | Throughput (flows/s) |
|---|---|---:|---:|---:|
| Sequential | 1 thread | 191670 | 32.60798683 | 1,105,934.665 |
| OpenMP | 8 threads | 191670 | 19.89018096 | 1,813,070.634 |
| MPI | 8 ranks | 191672 | 7.726175687 | 4,667,548.922 |
| Hybrid | 4 ranks x 2 threads | 191673 | 10.63840108 | 3,389,823.594 |
| CUDA A100 | 1 GPU, chunk 65536 | 191674 | 30.280616273 | 1,190,936.891 |

Observed end-to-end speedups in the serial repeat (sequential wall time divided
by implementation wall time) were 1.639x for OpenMP, 4.220x for MPI, 3.065x
for Hybrid, and 1.077x for CUDA. In elapsed-time terms, CUDA took 0.929x the
sequential time (30.281 s versus 32.608 s), an observed 7.7% reduction. These
are one serial repeat, not robust statistical speedup claims; the first
benchmark set was co-scheduled, and only one isolated repeat set could be run
before shared filesystem space and inodes were exhausted.

## CUDA phase profile

From serial repeat job 191674:

| Phase | Seconds |
|---|---:|
| CSV reading/parsing | 20.4202767296 |
| CPU preprocessing | 4.4261539612 |
| CUDA buffer setup | 1.972063273 |
| Host-to-device transfer | 0.123527487837 |
| CUDA kernel | 0.320725887656 |
| Device-to-host transfer | 0.007184767996 |
| Graph finalization | 0.084928104 |
| End-to-end | 30.280616273 |
| Peak tracked GPU work-buffer memory | 19,922,956 bytes |

The GPU comparison uses full end-to-end wall time, not kernel-only time.
Compared with the serial repeat's sequential result, GPU end-to-end was
30.281 s versus 32.608 s, or 1.077x speedup for this one subset run. Treat this
as an observed result, not a statistically robust or full-dataset claim.

## Correctness

For both benchmark sets, OpenMP, MPI, Hybrid, and CUDA outputs matched the
sequential output over 5,530 windows and 19 columns with maximum absolute float
error 0. The independent Python reference was used for the 20,000-flow CUDA
smoke test (job 191563), not as a full-subset oracle.

## Conclusion and next milestone

The graph implementations agree exactly on this representative subset. MPI
had the lowest observed wall time. CUDA was modestly faster than sequential
end-to-end in the single isolated repeat, but that result is not statistically
robust and must not be generalized to the full dataset. Obtain an authorized
project/scratch allocation, stage all 18 files, validate all methods against
the full independent reference, and run repeated serially scheduled
comparisons before making final scaling claims.
