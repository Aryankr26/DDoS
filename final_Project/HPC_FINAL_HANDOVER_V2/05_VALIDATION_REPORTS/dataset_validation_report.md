# Processed dataset audit

- Input: `D:\HPC\final_Project\DDoS_project_outputs\processed_full`
- Full flow Parquet files scanned in bounded batches: **19**
- Flow rows from Parquet metadata and scans: **89,431,605**
- Flow-file bytes: **1,231,189,827**
- Audit checks passed: **44/44**

## Split and window totals

| Dataset / split | Flows | Windows | Valid | Invalid | Valid benign | Valid DDoS | Window flow sum | Max files/window |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CIC-DDoS2019 / train | 50,063,112 | 5,482 | 3,176 | 2,306 | 896 | 2,280 | 50,063,112 | 2 |
| CIC-DDoS2019 / test | 19,881,726 | 4,873 | 1,780 | 3,093 | 904 | 876 | 19,881,726 | 2 |
| NF-CICIDS2018-v3 / external_validation | 19,486,767 | 72,170 | 57,344 | 14,826 | 56,070 | 1,274 | 19,486,767 | 1 |

## Data-quality findings

- CIC kept counts are checked against cleaning reports; observed flow labels and five-second `wid = floor(ts / 5)` are scanned from the actual Parquet files.
- The source CIC window Parquet files are not fully coalesced: 10 train and 6 test duplicate window rows each represent the same timestamp in two source files. The audit groups those rows by split/capture and `window_id`; corrected unique counts are shown above. The original processed files were not edited.
- The actual flow schemas use float64 for `fpk`, `bpk`, `fby`, and `bby`; the full scan checks every value is finite, nonnegative, and integral before converting to uint64.
- External timestamps flagged as far from the per-file median are **retained** by the preprocessing configuration. The report spans multiple capture dates, so the flag is not by itself evidence of corrupt timestamps.
- CIC flow totals are strongly DDoS-heavy; window-level class distributions are separately reported after merging same-capture windows. The external split contains genuine DDoS and other-attack labels, but windows with more than 5% other-attack flows are invalid.

## Schema note

The Parquet schemas are recorded per file in `dataset_schema.csv`. The flow counts (`fpk`, `bpk`, `fby`, `bby`) are stored as floating-point values in the actual files; the audit records whether they are integral and finite before any C++ conversion.
