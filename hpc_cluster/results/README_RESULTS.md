# Results

Store cluster-generated benchmark CSVs, correctness summaries, and environment metadata here only after selecting a verified writable location.

No PARAM Rudra benchmark results have been produced or claimed yet. Preserve scheduler output and failed-run logs, and distinguish smoke tests from full-data runs. Compare candidate graph output with the established reference using `src/graph_reference_validation.py` before reporting performance.

The benchmark schema used by new MPI/hybrid programs is:

`mode,mpi_ranks,omp_threads_per_rank,flows,windows,unique_edges,wall_seconds,flows_per_second`
