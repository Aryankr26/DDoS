import argparse
import csv
import os
import sqlite3
import sys
from pathlib import Path

import pandas as pd


CAPTURE_FOLDERS = ("01-12", "03-11")
REQUIRED_COLUMNS = {
    "Timestamp",
    "Source IP",
    "Destination IP",
    "Label",
    "Flow Duration",
    "Total Fwd Packets",
    "Total Backward Packets",
    "Total Length of Fwd Packets",
    "Total Length of Bwd Packets",
}
NUMERIC_COLUMNS = (
    "Flow Duration",
    "Total Fwd Packets",
    "Total Backward Packets",
    "Total Length of Fwd Packets",
    "Total Length of Bwd Packets",
)
OUTPUT_COLUMNS = (
    "capture",
    "window_start",
    "label",
    "flow_count",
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
    "total_packets",
    "total_bytes",
    "mean_flow_duration",
)

WINDOW_UPSERT = """
INSERT INTO windows (
    capture, window_start, flow_count, ddos_flow_count, benign_flow_count,
    total_packets, total_bytes, total_duration
) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (capture, window_start) DO UPDATE SET
    flow_count = flow_count + excluded.flow_count,
    ddos_flow_count = ddos_flow_count + excluded.ddos_flow_count,
    benign_flow_count = benign_flow_count + excluded.benign_flow_count,
    total_packets = total_packets + excluded.total_packets,
    total_bytes = total_bytes + excluded.total_bytes,
    total_duration = total_duration + excluded.total_duration
"""

EDGE_UPSERT = """
INSERT INTO edges (
    capture, window_start, source_ip, destination_ip,
    flow_count, packet_weight, byte_weight
) VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (capture, window_start, source_ip, destination_ip) DO UPDATE SET
    flow_count = flow_count + excluded.flow_count,
    packet_weight = packet_weight + excluded.packet_weight,
    byte_weight = byte_weight + excluded.byte_weight
"""

SUMMARY_QUERY = """
WITH edge_stats AS (
    SELECT capture, window_start,
        COUNT(*) AS directed_edge_count,
        COUNT(DISTINCT source_ip) AS source_ip_count,
        COUNT(DISTINCT destination_ip) AS destination_ip_count,
        MAX(flow_count) AS max_edge_flow_count,
        MAX(packet_weight) AS max_edge_packets,
        MAX(byte_weight) AS max_edge_bytes
    FROM edges
    GROUP BY capture, window_start
),
node_stats AS (
    SELECT capture, window_start, COUNT(*) AS node_count
    FROM (
        SELECT capture, window_start, source_ip AS ip FROM edges
        UNION
        SELECT capture, window_start, destination_ip AS ip FROM edges
    )
    GROUP BY capture, window_start
),
out_degree_stats AS (
    SELECT capture, window_start, MAX(degree) AS max_out_degree
    FROM (
        SELECT capture, window_start, source_ip, COUNT(*) AS degree
        FROM edges
        GROUP BY capture, window_start, source_ip
    )
    GROUP BY capture, window_start
),
in_degree_stats AS (
    SELECT capture, window_start, MAX(degree) AS max_in_degree
    FROM (
        SELECT capture, window_start, destination_ip, COUNT(*) AS degree
        FROM edges
        GROUP BY capture, window_start, destination_ip
    )
    GROUP BY capture, window_start
),
destination_stats AS (
    SELECT capture, window_start, MAX(flow_count) AS max_destination_flow_count
    FROM (
        SELECT capture, window_start, destination_ip, SUM(flow_count) AS flow_count
        FROM edges
        GROUP BY capture, window_start, destination_ip
    )
    GROUP BY capture, window_start
)
SELECT
    w.capture, w.window_start, w.flow_count, w.ddos_flow_count,
    w.total_packets, w.total_bytes, w.total_duration,
    e.source_ip_count, e.destination_ip_count, n.node_count,
    e.directed_edge_count, o.max_out_degree, i.max_in_degree,
    e.max_edge_flow_count, e.max_edge_packets, e.max_edge_bytes,
    d.max_destination_flow_count
FROM windows AS w
JOIN edge_stats AS e USING (capture, window_start)
JOIN node_stats AS n USING (capture, window_start)
JOIN out_degree_stats AS o USING (capture, window_start)
JOIN in_degree_stats AS i USING (capture, window_start)
JOIN destination_stats AS d USING (capture, window_start)
ORDER BY w.capture, w.window_start
"""


def create_database(connection):
    connection.execute("PRAGMA journal_mode = OFF")
    connection.execute("PRAGMA synchronous = OFF")
    connection.execute("PRAGMA temp_store = FILE")
    connection.executescript(
        """
        CREATE TABLE windows (
            capture TEXT NOT NULL,
            window_start TEXT NOT NULL,
            flow_count INTEGER NOT NULL,
            ddos_flow_count INTEGER NOT NULL,
            benign_flow_count INTEGER NOT NULL,
            total_packets REAL NOT NULL,
            total_bytes REAL NOT NULL,
            total_duration REAL NOT NULL,
            PRIMARY KEY (capture, window_start)
        );
        CREATE TABLE edges (
            capture TEXT NOT NULL,
            window_start TEXT NOT NULL,
            source_ip TEXT NOT NULL,
            destination_ip TEXT NOT NULL,
            flow_count INTEGER NOT NULL,
            packet_weight REAL NOT NULL,
            byte_weight REAL NOT NULL,
            PRIMARY KEY (capture, window_start, source_ip, destination_ip)
        );
        CREATE INDEX edges_by_destination
            ON edges (capture, window_start, destination_ip);
        """
    )


def normalized_columns(columns):
    return [str(column).strip() for column in columns]


def aggregate_chunk(connection, capture, chunk, path):
    chunk.columns = normalized_columns(chunk.columns)
    missing_columns = REQUIRED_COLUMNS.difference(chunk.columns)
    if missing_columns:
        raise ValueError(
            "%s is missing required columns: %s"
            % (path, ", ".join(sorted(missing_columns)))
        )

    timestamps = pd.to_datetime(
        chunk["Timestamp"].str.strip(), format="mixed", errors="raise"
    )
    labels = chunk["Label"].str.strip().str.upper()
    sources = chunk["Source IP"].str.strip()
    destinations = chunk["Destination IP"].str.strip()
    if labels.eq("").any():
        raise ValueError("Encountered an empty Label value in %s" % path)
    if sources.eq("").any() or destinations.eq("").any():
        raise ValueError("Encountered an empty IP value in %s" % path)

    for column in NUMERIC_COLUMNS:
        values = pd.to_numeric(chunk[column].str.strip(), errors="raise")
        if not values.notna().all():
            raise ValueError("Missing numeric values in %s column %s" % (path, column))
        chunk[column] = values

    chunk["__window_start"] = timestamps.dt.floor("5s").dt.strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    chunk["__ddos"] = labels.ne("BENIGN").astype("int64")
    chunk["__benign"] = labels.eq("BENIGN").astype("int64")
    chunk["__packets"] = (
        chunk["Total Fwd Packets"] + chunk["Total Backward Packets"]
    )
    chunk["__bytes"] = (
        chunk["Total Length of Fwd Packets"]
        + chunk["Total Length of Bwd Packets"]
    )

    window_aggregates = chunk.groupby("__window_start", sort=False).agg(
        flow_count=("Label", "size"),
        ddos_flow_count=("__ddos", "sum"),
        benign_flow_count=("__benign", "sum"),
        total_packets=("__packets", "sum"),
        total_bytes=("__bytes", "sum"),
        total_duration=("Flow Duration", "sum"),
    )
    window_rows = (
        (
            capture,
            window,
            int(flow_count),
            int(ddos_count),
            int(benign_count),
            float(packets),
            float(byte_count),
            float(duration),
        )
        for window, flow_count, ddos_count, benign_count, packets, byte_count, duration
        in window_aggregates.itertuples(index=True, name=None)
    )
    connection.executemany(WINDOW_UPSERT, window_rows)

    edge_aggregates = (
        chunk.groupby(
            ["__window_start", "Source IP", "Destination IP"], sort=False
        )
        .agg(
            flow_count=("Label", "size"),
            packet_weight=("__packets", "sum"),
            byte_weight=("__bytes", "sum"),
        )
        .reset_index()
    )
    edge_rows = (
        (
            capture,
            window,
            source,
            destination,
            int(flow_count),
            float(packets),
            float(byte_count),
        )
        for window, source, destination, flow_count, packets, byte_count
        in edge_aggregates.itertuples(index=False, name=None)
    )
    connection.executemany(EDGE_UPSERT, edge_rows)
    connection.commit()


def process_file(connection, path, chunk_size, max_rows):
    rows_read = 0
    usecols = lambda name: str(name).strip() in REQUIRED_COLUMNS
    effective_chunk_size = (
        min(chunk_size, max_rows) if max_rows is not None else chunk_size
    )

    for chunk in pd.read_csv(
        path,
        encoding="utf-8-sig",
        skipinitialspace=True,
        dtype=str,
        keep_default_na=False,
        na_filter=False,
        usecols=usecols,
        chunksize=effective_chunk_size,
    ):
        if max_rows is not None:
            remaining = max_rows - rows_read
            if remaining <= 0:
                break
            chunk = chunk.iloc[:remaining].copy()

        aggregate_chunk(connection, path.parent.name, chunk, path)
        rows_read += len(chunk)

    if rows_read == 0:
        raise ValueError("No data rows in %s" % path)
    return rows_read


def write_output(connection, path):
    with path.open("w", newline="", encoding="utf-8") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        for row in connection.execute(SUMMARY_QUERY):
            (
                capture,
                window_start,
                flow_count,
                ddos_flow_count,
                total_packets,
                total_bytes,
                total_duration,
                source_count,
                destination_count,
                node_count,
                edge_count,
                max_out_degree,
                max_in_degree,
                max_edge_flows,
                max_edge_packets,
                max_edge_bytes,
                max_destination_flows,
            ) = row
            writer.writerow(
                {
                    "capture": capture,
                    "window_start": window_start,
                    "label": int(ddos_flow_count > 0),
                    "flow_count": flow_count,
                    "source_ip_count": source_count,
                    "destination_ip_count": destination_count,
                    "node_count": node_count,
                    "directed_edge_count": edge_count,
                    "max_out_degree": max_out_degree,
                    "max_in_degree": max_in_degree,
                    "max_edge_flow_count": max_edge_flows,
                    "max_edge_flow_share": max_edge_flows / flow_count,
                    "max_edge_packet_share": (
                        max_edge_packets / total_packets if total_packets else 0
                    ),
                    "max_edge_byte_share": (
                        max_edge_bytes / total_bytes if total_bytes else 0
                    ),
                    "max_destination_flow_count": max_destination_flows,
                    "max_destination_flow_share": (
                        max_destination_flows / flow_count
                    ),
                    "total_packets": total_packets,
                    "total_bytes": total_bytes,
                    "mean_flow_duration": total_duration / flow_count,
                }
            )


def main():
    parser = argparse.ArgumentParser(
        description="Build five-second graph-summary windows from CIC-DDoS2019 CSVs."
    )
    parser.add_argument("--input", type=Path, default=Path("."))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("derived/graph_windows.csv"),
    )
    parser.add_argument("--chunk-size", type=int, default=200000)
    parser.add_argument(
        "--max-rows-per-file",
        type=int,
        help="Process only the first N rows of each CSV (for smoke testing).",
    )
    args = parser.parse_args()

    if args.chunk_size < 1:
        parser.error("--chunk-size must be positive")
    if args.max_rows_per_file is not None and args.max_rows_per_file < 1:
        parser.error("--max-rows-per-file must be positive")

    files = sorted(
        path
        for folder in CAPTURE_FOLDERS
        for path in (args.input / folder).glob("*.csv")
        if not path.name.startswith(".~lock")
    )
    if not files:
        parser.error("No CSV files found under %s" % args.input)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = args.output.with_name(args.output.name + ".tmp")
    temporary_database = args.output.with_name(args.output.name + ".sqlite.tmp")
    if args.output.exists() or temporary_output.exists() or temporary_database.exists():
        parser.error(
            "Output already exists; choose a different --output path: %s"
            % args.output
        )

    connection = sqlite3.connect(str(temporary_database))
    success = False
    try:
        create_database(connection)
        total_rows = 0
        for path in files:
            print("Processing %s" % path, file=sys.stderr, flush=True)
            rows = process_file(
                connection, path, args.chunk_size, args.max_rows_per_file
            )
            total_rows += rows
            print("  rows processed: %d" % rows, file=sys.stderr, flush=True)

        write_output(connection, temporary_output)
        connection.close()
        os.replace(temporary_output, args.output)
        success = True
        print(
            "Wrote graph windows from %d flows to %s"
            % (total_rows, args.output)
        )
    finally:
        if connection:
            connection.close()
        if temporary_database.exists():
            temporary_database.unlink()
        if not success and temporary_output.exists():
            temporary_output.unlink()


if __name__ == "__main__":
    main()
