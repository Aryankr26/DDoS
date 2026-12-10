# Data placement

The input root must contain the capture folders `01-12/` and `03-11/`, each with the CIC-DDoS2019 CSV files.

The full captures remain on the user's Windows machine. Only the small `cluster-smoke` sample has been copied under `/home/amitkumar/hpc_cluster/data/`; `/home/amitkumar/hpc_cluster/results` is verified writable and suitable for modest outputs, but neither home path should be assumed suitable for the full raw dataset. `/scratch/amitkumar` cannot be created; confirm an authorized project storage path before staging full data or benchmarking.

`reference_graph_windows.csv` is the small, validated local output used for correctness comparison. It is not a replacement for the raw flow inputs.

The independent smoke fixture samples 10,000 rows from one CSV in each capture folder, splits each sample into two CSVs (four inputs total), and creates a separate expected output using the Python reference builder. It is stored at `/home/amitkumar/hpc_cluster/data/cluster-smoke` on PARAM Rudra and at `D:\HPC\cluster-smoke` locally. Keep this fixture and reference separate from the full-dataset reference.
