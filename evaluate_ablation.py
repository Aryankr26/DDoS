import argparse
from pathlib import Path

from evaluate_models import load_dataset, run_experiment


FLOW_FEATURES = {
    "flow_count",
    "total_packets",
    "total_bytes",
    "mean_flow_duration",
}
GRAPH_FEATURES = {
    "source_ip_count",
    "destination_ip_count",
    "node_count",
    "directed_edge_count",
    "max_out_degree",
    "max_in_degree",
    "max_edge_flow_count",
    "max_edge_flow_share",
    "max_edge_packet_share",
    "max_edge_byte_share",
    "max_destination_flow_count",
    "max_destination_flow_share",
}
FEATURE_GROUPS = {
    "flow_only": sorted(FLOW_FEATURES),
    "graph_only": sorted(GRAPH_FEATURES),
    "combined": sorted(FLOW_FEATURES | GRAPH_FEATURES),
}


def main():
    parser = argparse.ArgumentParser(
        description="Run flow-only, graph-only, and combined feature ablations."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("derived/graph_windows.csv"),
    )
    parser.add_argument(
        "--results",
        type=Path,
        default=Path("derived/ablation_results.csv"),
    )
    parser.add_argument(
        "--predictions",
        type=Path,
        default=Path("derived/ablation_predictions.csv"),
    )
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    if args.results.exists() or args.predictions.exists():
        parser.error("Choose output paths that do not already exist")

    data, captures = load_dataset(args.input)
    results, predictions = run_experiment(
        data, captures, args.random_state, FEATURE_GROUPS
    )
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.predictions.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(args.results, index=False)
    predictions.to_csv(args.predictions, index=False)
    print("Feature sets:")
    for name, columns in FEATURE_GROUPS.items():
        print("  %s (%d): %s" % (name, len(columns), ", ".join(columns)))
    print(results.to_string(index=False))
    print("Results: %s" % args.results)
    print("Predictions: %s" % args.predictions)


if __name__ == "__main__":
    main()

