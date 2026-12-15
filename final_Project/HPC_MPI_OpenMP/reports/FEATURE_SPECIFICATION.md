# Feature specification

Each eligible five-second window has 30 numeric features: 12 flow statistics
and 18 sparse directed-graph statistics. Formulas use the flows assigned to
that window. The machine-readable definitions, units, data types, and external
compatibility notes are in `HPC_FINAL_HANDOVER/01_ML_READY_DATA/feature_dictionary.csv`.

## Flow features (12)

For each flow record, define packet total as forward plus backward packets,
byte total as forward plus backward bytes, and use duration in seconds.

1. `flow_count`: number of flow records.
2. `total_packets`, `total_bytes`: exact integer sums over records.
3. `mean_packets`, `std_packets`, `max_packets`: population statistics of
   per-record packet totals.
4. `mean_bytes`, `std_bytes`, `max_bytes`: population statistics of
   per-record byte totals.
5. `mean_duration`, `std_duration`, `max_duration`: population statistics of
   per-record duration.

## Graph features (18)

Each input record contributes one directed edge `src -> dst`. Its forward
packet/byte counters are accumulated on that edge. Nonzero backward packet or
byte counters are accumulated on `dst -> src`; they do not create an additional
flow-record count. Repeated edges are merged. The graph is sparse and no
dense adjacency matrix is constructed.

1. `num_nodes`: distinct source or destination identities.
2. `num_edges`: distinct directed edges, including self-loops.
3. `unique_src`, `unique_dst`: distinct source and destination identities in
   the original flow orientation.
4. `avg_in_degree`, `max_in_degree`, `std_in_degree`: population statistics
   over all graph nodes; self-loops count.
5. `avg_out_degree`, `max_out_degree`, `std_out_degree`: same for outgoing
   degree.
6. `graph_density`: number of non-self directed edges divided by
   `N * (N - 1)`; zero for fewer than two nodes.
7. `source_entropy`, `destination_entropy`: base-2 Shannon entropy of the
   original record source and destination distributions.
8. `source_concentration`, `destination_concentration`: largest source or
   destination record share.
9. `max_weighted_in_degree`, `max_weighted_out_degree`: largest sum of edge
   bytes incoming to or outgoing from any node; backward bytes are included
   on the reverse edge.
10. `src_dst_ratio`: `unique_src / unique_dst`, or zero when no destination
    exists.

All degree standard deviations are population standard deviations. Integer
counts and byte/packet sums are accumulated in unsigned 64-bit integers;
floating features use double precision.

## Metadata, labels, and splits

`label` is the binary target, not a feature. `window_uid`, dataset, capture,
split, timestamps, and `valid` are metadata and must not enter `X`. The
handover's `feature_columns.json` lists the exact feature columns for each
flow-only, graph-only, and combined variant.

External windows with more than 5% other-attack flows are excluded. Remaining
external non-DDoS windows are labeled 0 under the binary policy; this does not
guarantee they contain benign-only traffic. NF-CICIDS2018-v3 counters and
direction semantics are not guaranteed to match CIC forward/backward
semantics, so external validation should be interpreted with that caveat.
