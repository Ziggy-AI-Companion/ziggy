# Recorded evaluation results

The latest policy canary was tested on 71 selected previous misses and on 192 previously unfinished nightly files. These are separate runs. It has not completed a uniform 1,030-file regression run.

| Test | Files | Baseline fall detection | Canary fall detection | Baseline accuracy | Canary accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| Previous recall-first canary | 838 | 333/452 (73.7%) | 381/452 (84.3%) | 74.8% | 89.0% |
| Latest policy: selected misses | 71 | 32/71 (45.1%) | 16/71 (22.5%) | 45.1% | 22.5% |
| Latest policy: remaining files | 192 | 39/57 (68.4%) | 47/57 (82.5%) | 77.6% | 89.6% |
| Combined, assuming one build | 1,030 | 372/509 (73.1%) | 444/509 (87.2%) | 75.3% | 90.7% |

The first row retains the original published score. A verified attribution-boundary scoring correction changes one previous FN to TP. The 71-case retest detected that case again and recovered 15 additional previous misses.

The combined result replaces all 71 retested rows with the latest outcomes, then appends the 192 remaining rows. Each file is counted exactly once. It combines 767 older-canary outcomes with 263 latest-canary outcomes. It is an estimate under the assumption that the latest build preserves those 767 older outcomes, not a measured full run of one build.

In the combined results, 94 baseline-missed falls were recovered and 22 baseline-detected falls were missed. The requirement to preserve every baseline detection is not satisfied. On the latest 192-file run alone, there were 10 recoveries and two baseline-detection regressions.

These are clip-label and workflow scores, not independently verified fall-onset measurements. The selected-miss screen is development evidence. Historical URFD rendering/session differences also limit comparisons.

JSON reports include classifications and source labels, without raw videos, captured images, audio, transcripts, incident identifiers or local machine paths. Original experiment evidence stays in the existing workspace.
