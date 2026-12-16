#!/usr/bin/env python3
"""Compute local SHA-256 hashes for the 9 representative CSVs and emit remote cleanup manifest."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

LOCAL_ROOT = Path(r"D:\HPC\DDoS Dataset")
REMOTE_DATA_ROOT = "/home/amitkumar/hpc_cluster/data/representative_subset"
REPORTS_DIR = Path(r"D:\HPC\final_Project\HPC_MPI_OpenMP\reports")

CSV_FILES = [
    "01-12/DrDoS_DNS.csv",
    "01-12/DrDoS_MSSQL.csv",
    "01-12/DrDoS_NetBIOS.csv",
    "01-12/DrDoS_SNMP.csv",
    "01-12/DrDoS_UDP.csv",
    "03-11/MSSQL.csv",
    "03-11/Portmap.csv",
    "03-11/Syn.csv",
    "03-11/UDP.csv",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    records = []
    manifest_rows = []
    total_bytes = 0
    for rel in CSV_FILES:
        local_path = LOCAL_ROOT / rel
        if not local_path.is_file():
            raise FileNotFoundError(f"Missing local backup CSV: {local_path}")
        size = local_path.stat().st_size
        digest = sha256_file(local_path)
        total_bytes += size
        remote_path = f"{REMOTE_DATA_ROOT}/{rel}"
        records.append({
            "relative_path": rel,
            "bytes": size,
            "sha256": digest,
            "local_path": str(local_path),
            "remote_path": remote_path,
        })
        manifest_rows.append({
            "remote_path": remote_path,
            "category": "legacy_representative_raw_csv",
            "bytes": size,
            "local_backup_path": str(local_path),
            "local_sha256": digest,
            "action": "DELETE_ONLY_AFTER_REMOTE_SHA256_MATCH_AND_USER_APPROVAL",
            "preservation_note": "Exact raw CSV exists in D:\\HPC\\DDoS Dataset and raw zips; not used by Pipeline B HPCFLOW1",
        })

    # Add mandatory PRESERVE entries for all non-CSV project artifacts on PARAM Rudra
    preserve_items = [
        ("/home/amitkumar/hpc_cluster/current_30_feature_smoke", "pipeline_b_smoke_evidence", "PRESERVE", "Current 30-feature binaries, fixtures, jobs 192905-192925 logs, validation JSONs"),
        ("/home/amitkumar/hpc_cluster/results", "legacy_pipeline_a_results", "PRESERVE", "Historical Pipeline A benchmark outputs (jobs 191389-191674)"),
        ("/home/amitkumar/hpc_cluster/reports", "legacy_reports", "PRESERVE", "Historical cluster verification and experiment reports"),
        ("/home/amitkumar/hpc_cluster/src", "legacy_sources", "PRESERVE", "Legacy C++/CUDA source code"),
        ("/home/amitkumar/hpc_cluster/scripts", "legacy_scripts", "PRESERVE", "Legacy SLURM and build scripts"),
        ("/home/amitkumar/hpc_cluster/tests", "legacy_tests", "PRESERVE", "Legacy cluster tests"),
        ("/home/amitkumar/hpc_cluster/bin", "legacy_binaries", "PRESERVE", "Legacy compiled binaries"),
        ("/home/amitkumar/hpc_cluster/sys_inc", "system_include_cache", "PRESERVE", "Cluster include/header directory"),
        ("/home/amitkumar/hpc_cluster/graph-*.out", "slurm_logs", "PRESERVE", "Historical SLURM stdout logs"),
        ("/home/amitkumar/hpc_cluster/hpc-gpu-probe-*.out", "slurm_logs", "PRESERVE", "Historical GPU probe logs"),
    ]
    for rpath, cat, act, note in preserve_items:
        manifest_rows.append({
            "remote_path": rpath,
            "category": cat,
            "bytes": "",
            "local_backup_path": "",
            "local_sha256": "",
            "action": act,
            "preservation_note": note,
        })

    (REPORTS_DIR / "local_representative_csv_hashes.json").write_text(
        json.dumps({"total_bytes": total_bytes, "total_gib": total_bytes / (1024**3), "files": records}, indent=2),
        encoding="utf-8",
    )
    with (REPORTS_DIR / "remote_cleanup_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest_rows[0]))
        w.writeheader()
        w.writerows(manifest_rows)

    print(f"Computed SHA-256 for {len(records)} local CSVs ({total_bytes:,} bytes / {total_bytes/(1024**3):.2f} GiB)")
    for r in records:
        print(f"  {r['sha256']}  {r['bytes']:>11,d}  {r['relative_path']}")


if __name__ == "__main__":
    main()
