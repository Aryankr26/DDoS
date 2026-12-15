# Known Limitations and Research Risks

1. **Extreme Flow-Level Class Imbalance in CIC-DDoS2019:**
   At the raw flow level, `CIC-DDoS2019` has 69,835,414 DDoS flows vs 109,424 benign flows (99.84% DDoS). Even after 5-second window aggregation, `train` is 71.79% DDoS (2,280/3,176 windows) whereas `external_validation` (`NF-CICIDS2018-v3`) is 2.22% DDoS (1,274/57,344 windows). Accuracy alone is misleading; precision-recall metrics and calibration are essential.

2. **Concentrated Laboratory Attack Topology:**
   In `NF-CICIDS2018-v3` (`ids2018__NF-CICIDS2018-v3.json`), DDoS traffic originates from only 10 distinct source IPs targeting 2 destination IPs (`172.31.69.28` and `172.31.69.25`). Similarly, `CIC-DDoS2019` reflects a controlled testbed topology. Graph structural features (`source_concentration`, `destination_concentration`, `max_in_degree`) may exploit testbed topology shortcuts if not validated carefully across datasets.

3. **External Dataset Distribution Shift and Counter Semantics:**
   `CIC-DDoS2019` uses CICFlowMeter bidirectional flow records (`fpk`/`bpk`, `fby`/`bby`, microseconds normalized to seconds). `NF-CICIDS2018-v3` uses NetFlow `IN`/`OUT` counters (milliseconds normalized to seconds). Direction and byte-counting definitions are not identical across exporters.

4. **External Non-DDoS Attack Contamination Policy:**
   External windows with `>5%` non-DDoS attacks (DoS, BruteForce, Bot, Infiltration, Web) are excluded as invalid (`14,826` windows excluded). Remaining `label=0` external windows (`56,070`) have `<50%` DDoS and `<=5%` other-attack flows—they are "non-DDoS" under the windowing policy, not guaranteed 100% pure benign.

5. **Capture-Day Separation vs Chronological Forecasting:**
   `train` (`01-12`) and `test` (`03-11`) are split by capture day, avoiding same-day temporal window leakage, though attack types partially differ between `01-12` and `03-11` (e.g., `TFTP`, `DrDoS_DNS` only in `01-12`; `Portmap` only in `03-11`).

6. **Label-Derived Leakage Risk (Mitigated in Handover):**
   Raw preprocessing window tables contain `n_ddos`, `n_other`, `attack_ratio`, and sensitivity labels (`label_10..label_90`). All such columns are stripped from `01_ML_READY_DATA`. Identifiers (`window_uid`, `capture_id`, `window_start_utc`) are kept as metadata and must never enter `X`.

7. **PARAM Rudra Storage & CPU Allocation Blockers:**
   - Account `amitkumar` (`cdacd` / `chuk_delhi`) is capped at `MaxTRESPerJob=cpu=10` and `12:00:00` wall time.
   - Shared `/home` (`172.11.0.2:/home`, 25 TiB) is at **100% capacity** (`1–5 MiB` free during live audit on 2026-12-15), and `/scratch` (`120 TiB` free) is `drwx--x--x root:root` (not user-writable).
   - Existing `/home/amitkumar/hpc_cluster/data/representative_subset` occupies ~15 GiB of legacy raw CSVs which are preserved untouched per user decision.
   - Consequently, full-data (4.35 GB) and representative-subset (18.87 MB) MPI/Hybrid cluster scaling runs on PARAM Rudra are **BLOCKED** until administrator-approved scratch/quota or approved cleanup is provided.

8. **Smoke Tests vs Full-Data Benchmarks & Legacy Separation:**
   - Verified PARAM Rudra jobs `192909`, `192910`, `192920–192925` executed the current 41-column pipeline on synthetic (14 flows / 4 valid windows) and real-smoke (605 flows / 14 valid windows) inputs for parity validation only; smoke timings are **not** scaling evidence.
   - Legacy raw-CSV 19-column jobs (`191389–191674` in `D:\HPC\hpc_cluster`) are a separate, incompatible pipeline and are strictly excluded from current-pipeline validation and performance claims.
   - Repeated full-data OpenMP scaling (1/2/4/6/8 threads x 3 reps) was measured on the local Windows workstation (Intel Core i5-11400, 6C/12T) and is clearly separated from PARAM Rudra cluster results.
