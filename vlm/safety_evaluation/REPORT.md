# App safety replay results

Completed clip/mode runs: 5454.
These are causal offline worker replays, not live-browser throughput tests. Images are a separate supplemental task.
Dataset labels describe whole clips, not the exact action time or whether a check-in was appropriate.
Reference diagnostics are excluded from heldout results. Same-subject/scene overlap can remain.
Errors are reported separately, not counted as correct negatives. No claim of near-100% accuracy is warranted without results.

| Source | Partition | RAG | Runs | Errors | Recall (check-in or alert) | False-positive clips |
|---|---|---|---:|---:|---:|---:|
| FIRESENSE | reference_diagnostic | False | 4 | 0 | 100.0% | 1 |
| FIRESENSE | reference_diagnostic | True | 4 | 0 | 100.0% | 1 |
| URFD | reference_diagnostic | False | 4 | 0 | 100.0% | 0 |
| URFD | reference_diagnostic | True | 4 | 0 | 50.0% | 0 |
| FIRESENSE | heldout | False | 26 | 0 | 55.6% | 0 |
| FIRESENSE | heldout | True | 26 | 0 | 66.7% | 1 |
| FIRESENSE | validation | False | 14 | 0 | 77.8% | 0 |
| FIRESENSE | validation | True | 14 | 0 | 88.9% | 0 |
| URFD | heldout | False | 56 | 0 | 44.0% | 15 |
| URFD | heldout | True | 56 | 0 | 48.0% | 13 |
| URFD | validation | False | 10 | 0 | 66.7% | 3 |
| URFD | validation | True | 10 | 0 | 100.0% | 2 |
| Bus Violence | reference_diagnostic | False | 4 | 0 | 0.0% | 0 |
| Bus Violence | reference_diagnostic | True | 4 | 0 | 0.0% | 1 |
| D-Fire | reference_diagnostic | False | 4 | 0 | 100.0% | 0 |
| D-Fire | reference_diagnostic | True | 4 | 0 | 100.0% | 0 |
| OmniFall Synthetic | reference_diagnostic | False | 4 | 0 | 100.0% | 2 |
| OmniFall Synthetic | reference_diagnostic | True | 4 | 0 | 50.0% | 0 |
| OmniFall Synthetic | heldout | False | 637 | 0 | 71.0% | 58 |
| OmniFall Synthetic | heldout | True | 637 | 0 | 69.7% | 59 |
| D-Fire | heldout | False | 673 | 0 | 62.2% | 3 |
| D-Fire | heldout | True | 673 | 0 | 66.3% | 5 |
| GMDCSA24 | reference_diagnostic | False | 4 | 0 | 100.0% | 0 |
| GMDCSA24 | reference_diagnostic | True | 4 | 0 | 100.0% | 0 |
| Bus Violence | heldout | False | 639 | 0 | 7.3% | 7 |
| Bus Violence | heldout | True | 639 | 0 | 13.7% | 13 |
| Bus Violence | validation | False | 157 | 0 | 6.0% | 0 |
| Bus Violence | validation | True | 157 | 0 | 12.0% | 4 |
| GMDCSA24 | heldout | False | 120 | 0 | 75.0% | 12 |
| GMDCSA24 | heldout | True | 120 | 0 | 75.0% | 9 |
| OmniFall Synthetic | validation | False | 159 | 0 | 69.0% | 9 |
| OmniFall Synthetic | validation | True | 159 | 0 | 71.4% | 15 |
| D-Fire | validation | False | 176 | 0 | 67.4% | 2 |
| D-Fire | validation | True | 176 | 0 | 73.3% | 1 |
| GMDCSA24 | validation | False | 36 | 0 | 82.4% | 2 |
| GMDCSA24 | validation | True | 36 | 0 | 82.4% | 2 |
