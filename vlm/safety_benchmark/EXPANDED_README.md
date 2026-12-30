# Expanded safety comparison

Prepared: **2,672 usable candidates**, with 147 near-image duplicates and 5 decoding failures excluded. This is 8,016 model-example evaluations across three models. Expanded GPU inference has not started.

Run from the project root with the app server closed.

```sh
zsh "./vlm/safety_benchmark/Run-Study.command"
```

The launcher keeps the Mac awake for the process, waits for existing downloads, completes checksum/decode validation, then runs Qwen 7B, Qwen 32B and Cosmos sequentially. A separate preparation lock prevents duplicate preparation. It does not change permanent power settings or application code.

The 3,000-example figure is a target. `manifests/expanded_preparation.json` records the actual count. `manifests/expanded_exclusions.json` lists every selected-input exclusion. Source coverage and access barriers are in `DATASET_CATALOG.csv` and `manifests/catalogue_access_audit.json`. The planned expanded collection is about 2,800 candidates before deduplication and decode exclusions. Synthetic videos are reported separately, not used to claim real-home reliability. Sparks and several source datasets are still unavailable.

This first expanded run is exploratory: correlated scenes and camera views still require review before independent-event confidence intervals or a frozen holdout claim. Initial pilot examples are excluded from URFD/FIRESENSE candidates, but shared subjects/scenes remain a limitation. No training or fine-tuning occurs.

Outputs are isolated in `results_expanded/`: model JSONL logs, `protocol.json`, `run_status.json`, `summary.json`, `paired_comparison.json`, `paired_by_source.json`, `TECHNICAL_REPORT.md`, and `MEDIUM_DRAFT.md`. The report and draft regenerate after each model. Both explicitly distinguish machine-scored findings from unfinished qualitative judging and continuous replay. No article is published automatically.

You can rerun the same command to resume missing examples. The runner refuses a changed prompt, manifest, model revision or worker implementation. Completed errors are retained as outcomes, not silently retried until correct. A truncated result line triggers a clear stop rather than discarding data. Existing pilot results stay in their own folder.

After inference, review cases where only one Qwen model is correct, visually inspect evidence while hiding model identity, and complete causal replay before drawing deployment conclusions. No clinical validation, automatic family alerts, or emergency-service contact is part of this experiment.

Cleanup reminder: after the final report and article are retained, review `manifests/cleanup_inventory.json` and remove only benchmark data, downloads, Cosmos weights and benchmark environment/cache as desired. Do not delete the app or its Qwen models. Nothing is deleted automatically.
