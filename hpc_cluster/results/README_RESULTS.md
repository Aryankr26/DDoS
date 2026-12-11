# Results

Cluster benchmark CSVs and job logs are archived under `representative_benchmarks/`. The matching downloaded copies are under `D:\HPC\derived\representative_benchmarks\`.

The archived results cover a 9-file, 36,062,303-flow subset (not the full 18-file dataset). Jobs 191626-191629 were co-scheduled; jobs 191670 and 191672-191674 were subsequently run serially and their outputs were validated locally. Both sets matched across 5,530 windows and 19 columns with zero maximum float error. The full dataset remains blocked on a writable storage allocation.

Preserve the distinction between smoke, representative-subset, and full-dataset results. Compare graph outputs with `src/graph_reference_validation.py` before reporting performance.

The benchmark schema used by new MPI/hybrid programs is:

`mode,mpi_ranks,omp_threads_per_rank,flows,windows,unique_edges,wall_seconds,flows_per_second`
