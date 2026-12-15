# Feature Extraction Methodology

## 1. Input Format (`HPCFLOW1` Binary + Window Manifest)

The C++ feature engine reads sorted, fixed-width 48-byte little-endian flow records (`HPCFLOW1` version 1) paired with a zero-based contiguous CSV window manifest (`*.windows.csv`):

- **Binary header (32 bytes):** `magic="HPCFLOW1"`, `version=1`, `record_size=48`, `record_count`, `reserved[8]`.
- **Flow record (`FlowRecord`, 48 bytes):**
  - `src` (`uint32_t`): mapped integer source IPv4 identity
  - `dst` (`uint32_t`): mapped integer destination IPv4 identity
  - `fpk` (`uint64_t`): forward packet count
  - `bpk` (`uint64_t`): backward packet count
  - `fby` (`uint64_t`): forward byte count
  - `bby` (`uint64_t`): backward byte count
  - `duration_s` (`double`): flow duration normalized to seconds
- **Window manifest (`*.windows.csv`):** records `window_index`, `window_uid`, `dataset`, `capture_id`, `split`, `window_id`, `window_start_epoch_s`, `window_end_epoch_s`, `window_start_utc`, `window_end_utc`, `flow_offset`, `flow_count`, `valid`, and `label`. Only windows with `valid == 1` (`flow_count >= 10` and, for external validation, non-DDoS attack flow ratio `<= 0.05`) are processed and emitted.

## 2. Directed Weighted Communication Graph Representation

For each eligible 5-second temporal window (`[5*window_id, 5*window_id + 5)` seconds):
- **Nodes (`V`):** Unique `src` and `dst` IPv4 identities appearing in the window's flows (`num_nodes = |V|`).
- **Directed Edges (`E`):** Sparse `std::unordered_map<EdgeKey, MutableEdge>` aggregating repeated ordered pairs `(u, v)`:
  - Every flow `(src, dst)` adds `+1` to `flow_count`, `+fpk` to `packets`, and `+fby` to `bytes` on edge `src -> dst`.
  - If `bpk != 0 || bby != 0`, backward counters are accumulated onto the reverse edge `dst -> src` with `+0` `flow_count`, `+bpk` `packets`, and `+bby` `bytes`.
  - Self-loops (`src == dst`) are retained in `num_edges`, `in_degree`, and `out_degree`, but excluded from the `graph_density` numerator.

## 3. Extracted Features (30 Numeric Features + 11 Metadata/Label Columns = 41 Columns)

### 3.1 Conventional Flow-Level Features (12)
For each flow $i \in \{1, \dots, m\}$, total packets $p_i = \text{fpk}_i + \text{bpk}_i$, total bytes $b_i = \text{fby}_i + \text{bby}_i$, and duration $d_i = \text{duration\_s}_i$:
1. `flow_count`: $m$ (`uint64`)
2. `total_packets`: $\sum_i p_i$ (`uint64`, checked against overflow)
3. `total_bytes`: $\sum_i b_i$ (`uint64`, checked against overflow)
4. `mean_packets`: $\bar{p} = \frac{1}{m}\sum_i p_i$ (`float64`, Welford `long double`)
5. `std_packets`: $\sqrt{\frac{1}{m}\sum_i (p_i - \bar{p})^2}$ (`float64`, population std)
6. `max_packets`: $\max_i p_i$ (`uint64`)
7. `mean_bytes`: $\bar{b} = \frac{1}{m}\sum_i b_i$ (`float64`)
8. `std_bytes`: $\sqrt{\frac{1}{m}\sum_i (b_i - \bar{b})^2}$ (`float64`, population std)
9. `max_bytes`: $\max_i b_i$ (`uint64`)
10. `mean_duration`: $\bar{d} = \frac{1}{m}\sum_i d_i$ (`float64`)
11. `std_duration`: $\sqrt{\frac{1}{m}\sum_i (d_i - \bar{d})^2}$ (`float64`, population std)
12. `max_duration`: $\max_i d_i$ (`float64`)

### 3.2 Graph-Level Features (18)
13. `num_nodes`: $|V|$ (`uint64`)
14. `num_edges`: $|E|$ (`uint64`, distinct directed edges including self-loops)
15. `unique_src`: distinct flow `src` IPs (`uint64`)
16. `unique_dst`: distinct flow `dst` IPs (`uint64`)
17. `avg_in_degree`: $\frac{1}{|V|}\sum_{v \in V} d_{\text{in}}(v)$ (`float64`)
18. `max_in_degree`: $\max_{v \in V} d_{\text{in}}(v)$ (`uint64`)
19. `std_in_degree`: population std of $d_{\text{in}}(v)$ over all $v \in V$ (`float64`)
20. `avg_out_degree`: $\frac{1}{|V|}\sum_{v \in V} d_{\text{out}}(v)$ (`float64`)
21. `max_out_degree`: $\max_{v \in V} d_{\text{out}}(v)$ (`uint64`)
22. `std_out_degree`: population std of $d_{\text{out}}(v)$ over all $v \in V$ (`float64`)
23. `graph_density`: $\frac{|\{(u, v) \in E : u \neq v\}|}{|V|(|V|-1)}$ if $|V| > 1$, else `0.0` (`float64`)
24. `source_entropy`: $-\sum_s p_s \log_2 p_s$ where $p_s = \text{src\_flows}(s) / m$ (`float64`)
25. `destination_entropy`: $-\sum_d p_d \log_2 p_d$ where $p_d = \text{dst\_flows}(d) / m$ (`float64`)
26. `source_concentration`: $\max_s \text{src\_flows}(s) / m$ (`float64`)
27. `destination_concentration`: $\max_d \text{dst\_flows}(d) / m$ (`float64`)
28. `max_weighted_in_degree`: $\max_{v \in V} \sum_{u \to v} \text{edge\_bytes}(u, v)$ (`uint64`)
29. `max_weighted_out_degree`: $\max_{v \in V} \sum_{v \to u} \text{edge\_bytes}(v, u)$ (`uint64`)
30. `src_dst_ratio`: `unique_src / unique_dst` if `unique_dst > 0`, else `0.0` (`float64`)
