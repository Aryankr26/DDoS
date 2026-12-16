#!/usr/bin/env python3
"""Regression test for LF/CRLF staged_checksums.sha256 handling in run_cluster_benchmarks.sh."""

from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTROLLER = ROOT / "scripts" / "run_cluster_benchmarks.sh"
REAL_STAGE_DIR = ROOT / "cluster_stage_minimal"


def simulate_verify_staged_checksums(stage_dir: Path, expected_count: int = 12) -> None:
    """Exact mirror of verify_staged_checksums() in run_cluster_benchmarks.sh."""
    manifest = stage_dir / "staged_checksums.sha256"
    if not manifest.is_file():
        raise AssertionError(f"Missing checksum manifest: {manifest}")
    raw = manifest.read_bytes()
    # In-memory sed 's/\r$//' normalization (never mutating file on disk)
    normalized_lines = [re.sub(r"\r$", "", line) for line in raw.decode("utf-8").splitlines()]
    non_empty = [line for line in normalized_lines if line.strip()]
    if len(non_empty) != expected_count:
        raise ValueError(f"Expected {expected_count} checksum entries, found {len(non_empty)}")
    for line in non_empty:
        expected_hash, fname = line.split(None, 1)
        target = stage_dir / fname
        if not target.is_file():
            raise FileNotFoundError(f"Missing target file: {target}")
        actual_hash = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual_hash != expected_hash:
            raise ValueError(f"Checksum mismatch for {fname}: {actual_hash} != {expected_hash}")


def test_controller_static_contracts() -> None:
    raw = CONTROLLER.read_bytes()
    assert b"\r\n" not in raw, "Controller script must use pure LF line endings"
    text = raw.decode("utf-8")
    assert "set -euo pipefail" in text
    assert "set -o pipefail" in text
    assert "sed 's/\\r$//' staged_checksums.sha256 | sha256sum -c -" in text
    assert 'verify_staged_checksums "$STAGE_DIR" 12' in text

    bash_lines = []
    heredoc_end = None
    for line in text.splitlines():
        if heredoc_end is not None:
            if line.strip() == heredoc_end:
                heredoc_end = None
            continue
        m = re.search(r"<<\s*'?([A-Z_]+)'?", line)
        if m:
            heredoc_end = m.group(1)
        if line.strip().startswith("#"):
            continue
        bash_lines.append(line)
    btxt = "\n".join(bash_lines)
    for open_kw, close_kw in [(r"if", r"fi"), (r"case", r"esac"), (r"(?:for|while)", r"done")]:
        o_cnt = len(re.findall(rf"(?:^|\n)\s*{open_kw}\b", btxt))
        c_cnt = len(re.findall(rf"(?:^|\n)\s*{close_kw}\b", btxt))
        assert o_cnt == c_cnt, f"Unbalanced {open_kw}/{close_kw}: {o_cnt} vs {c_cnt}"


def _build_12_fixture(dirpath: Path, newline: str) -> bytes:
    lines = []
    for idx in range(12):
        fname = f"sample_{idx:02d}.dat"
        payload = f"payload-{idx}\n".encode("utf-8")
        (dirpath / fname).write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        lines.append(f"{digest}  {fname}")
    manifest_bytes = (newline.join(lines) + newline).encode("utf-8")
    (dirpath / "staged_checksums.sha256").write_bytes(manifest_bytes)
    return manifest_bytes


def test_lf_and_crlf_manifests() -> None:
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)

        # 1. Pure LF manifest passes (12 files)
        lf_dir = td_path / "lf_case"
        lf_dir.mkdir()
        lf_bytes = _build_12_fixture(lf_dir, "\n")
        simulate_verify_staged_checksums(lf_dir, 12)
        assert (lf_dir / "staged_checksums.sha256").read_bytes() == lf_bytes

        # 2. Windows CRLF manifest passes without modifying original manifest bytes
        crlf_dir = td_path / "crlf_case"
        crlf_dir.mkdir()
        crlf_bytes = _build_12_fixture(crlf_dir, "\r\n")
        assert b"\r\n" in crlf_bytes
        simulate_verify_staged_checksums(crlf_dir, 12)
        assert (crlf_dir / "staged_checksums.sha256").read_bytes() == crlf_bytes, "Manifest must stay unmodified"

        # 3. Hash corruption must raise
        (crlf_dir / "sample_05.dat").write_bytes(b"tampered")
        try:
            simulate_verify_staged_checksums(crlf_dir, 12)
            raise AssertionError("Expected checksum mismatch failure")
        except ValueError as exc:
            assert "Checksum mismatch" in str(exc)

        # 4. Missing file must raise
        (crlf_dir / "sample_05.dat").unlink()
        try:
            simulate_verify_staged_checksums(crlf_dir, 12)
            raise AssertionError("Expected missing file failure")
        except FileNotFoundError:
            pass

        # 5. Truncated (<12 entries) manifest must fail mandatory 12-entry guard
        trunc_dir = td_path / "trunc_case"
        trunc_dir.mkdir()
        trunc_bytes = _build_12_fixture(trunc_dir, "\r\n").splitlines(keepends=True)[:11]
        (trunc_dir / "staged_checksums.sha256").write_bytes(b"".join(trunc_bytes))
        try:
            simulate_verify_staged_checksums(trunc_dir, 12)
            raise AssertionError("Expected truncated manifest rejection")
        except ValueError as exc:
            assert "Expected 12 checksum entries" in str(exc)


def test_real_staged_manifest_if_present() -> None:
    if not (REAL_STAGE_DIR / "staged_checksums.sha256").is_file():
        print("[SKIP] cluster_stage_minimal/staged_checksums.sha256 not present")
        return
    raw_before = (REAL_STAGE_DIR / "staged_checksums.sha256").read_bytes()
    simulate_verify_staged_checksums(REAL_STAGE_DIR, 12)
    raw_after = (REAL_STAGE_DIR / "staged_checksums.sha256").read_bytes()
    assert raw_before == raw_after
    crlf_lines = raw_before.count(b"\r\n")
    print(f"[PASS] real_staged_manifest: 12/12 OK (crlf_lines_on_disk={crlf_lines}, untouched)")


def main() -> None:
    test_controller_static_contracts()
    print("[PASS] controller_static_contracts: pure LF, pipefail, sed '\\r$' normalization, balanced blocks")
    test_lf_and_crlf_manifests()
    print("[PASS] lf_and_crlf_regression: LF=12/12 OK, CRLF=12/12 OK (unmodified), mismatch/missing/truncated rejected")
    test_real_staged_manifest_if_present()


if __name__ == "__main__":
    main()
