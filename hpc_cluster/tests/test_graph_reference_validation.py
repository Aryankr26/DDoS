import csv
import tempfile
import unittest
from pathlib import Path

from src.graph_reference_validation import validate


HEADER = [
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
]
ROW = [
    "01-12",
    "2019-01-01 00:00:00",
    "1",
    "2",
    "1",
    "2",
    "2",
    "2",
    "1",
    "1",
    "1",
    "0.5",
    "0.25",
    "0.25",
    "1",
    "0.5",
    "4",
    "8",
    "10.5",
]


class GraphReferenceValidationTests(unittest.TestCase):
    def write_csv(self, path, rows):
        with path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(HEADER)
            writer.writerows(rows)

    def test_accepts_matching_output_without_data_science_packages(self):
        with tempfile.TemporaryDirectory() as directory:
            reference = Path(directory) / "reference.csv"
            candidate = Path(directory) / "candidate.csv"
            self.write_csv(reference, [ROW])
            self.write_csv(candidate, [ROW])

            result = validate(reference, candidate)

            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["windows"], 1)

    def test_rejects_mismatched_label(self):
        with tempfile.TemporaryDirectory() as directory:
            reference = Path(directory) / "reference.csv"
            candidate = Path(directory) / "candidate.csv"
            self.write_csv(reference, [ROW])
            changed_row = list(ROW)
            changed_row[2] = "0"
            self.write_csv(candidate, [changed_row])

            with self.assertRaisesRegex(ValueError, "Candidate values differ in label"):
                validate(reference, candidate)


if __name__ == "__main__":
    unittest.main()
