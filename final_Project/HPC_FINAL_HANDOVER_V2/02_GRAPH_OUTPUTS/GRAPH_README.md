# Graph Outputs Guide (`02_GRAPH_OUTPUTS`)

## 1. How the C++ Pipeline Constructs Communication Graphs

The C++ feature engine (`04_SOURCE_CODE/cpp/graph_features.cpp`) builds a **sparse directed weighted communication graph** $G_w = (V_w, E_w)$ independently in memory for each eligible 5-second temporal window $w$:
- **Nodes ($V_w$):** Unique source and destination IPv4 identities appearing in the flows of window $w$.
- **Directed Edges ($E_w$):** Repeated ordered pairs $(u, v)$ are aggregated via `std::unordered_map<EdgeKey, MutableEdge>`:
  - Forward flow counters (`1` flow record, `fpk` packets, `fby` bytes) accumulate on directed edge $\text{src} \to \text{dst}$.
  - Nonzero backward counters (`bpk != 0 || bby != 0`) accumulate on the reverse edge $\text{dst} \to \text{src}$ with `0` added to `flow_count`.
  - Self-loops ($\text{src} = \text{dst}$) are retained in `num_edges`, `in_degree`, and `out_degree`, but excluded from the `graph_density` numerator.

**Important Architectural Distinction:** For production throughput (86.6M+ eligible flows across 62,300 valid windows), the C++ processor builds each window's graph in memory, extracts the 18 graph features + 12 flow features, and does **not** persist 62,300 separate raw edge-list files by default. Instead, this directory preserves representative anonymized graph exports and aggregate graph statistics across all three dataset splits.

---

## 2. Contents of `02_GRAPH_OUTPUTS`

- `representative_benign_graphs/`: PNG and PDF visualizations (`{train,test,external_validation}_benign_graph.{png,pdf}`) for the median-flow-count valid benign/non-DDoS window of each split.
- `representative_ddos_graphs/`: PNG and PDF visualizations (`{train,test,external_validation}_ddos_graph.{png,pdf}`) for the median-flow-count valid DDoS window of each split.
- `node_edge_samples/`: Complete anonymized weighted edge lists (`*_edges.csv`) and node degree/byte-weight tables (`*_nodes.csv`) for all 6 representative windows. Every table reconciles exactly with the validated sequential feature CSVs (`flow_count`, `num_nodes`, `num_edges`, `total_packets`, `total_bytes`).
- `graph_statistics/`: Split- and class-stratified summary statistics (mean, std, min, p25, median, p75, p95, max) across all 62,300 valid windows in CSV and JSON.
- `representative_graphs_manifest.json`: Machine-readable metadata for the 6 representative windows (`window_uid`, `label`, `flow_count`, `unique_nodes`, `unique_directed_edges`, and feature reconciliation checks).

---

## 3. Representative Window Summary & Visualization Rules

For readability, network diagrams render up to the **top 40 directed edges ranked by total bytes** (`top_edges = 40`), with node IDs anonymized as `n001`, `n002`, etc., while the CSV files in `node_edge_samples/` contain **100% of the edges and nodes** in each window.

| Split | Class | `window_uid` | Flows | Nodes | Directed Edges | Plotted Edges |
|---|---|---|---:|---:|---:|---:|
| `train` | Benign (`0`) | `CIC-DDoS2019:CIC-DDoS2019-2018-12-01:308734694` | 26 | 7 | 12 | 12 |
| `train` | DDoS (`1`) | `CIC-DDoS2019:CIC-DDoS2019-2018-12-01:308732190` | 12,752 | 11 | 12 | 12 |
| `test` | Benign (`0`) | `CIC-DDoS2019:CIC-DDoS2019-2018-11-03:308252704` | 27 | 9 | 14 | 14 |
| `test` | DDoS (`1`) | `CIC-DDoS2019:CIC-DDoS2019-2018-11-03:308248186` | 20,237 | 25 | 41 | 40 |
| `external_validation` | Non-DDoS (`0`) | `NF-CICIDS2018-v3:NF-CICIDS2018-v3:303744144` | 240 | 100 | 158 | 40 |
| `external_validation` | DDoS (`1`) | `NF-CICIDS2018-v3:NF-CICIDS2018-v3:303827772` | 809 | 164 | 262 | 40 |
