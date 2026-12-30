# First pilot review

All three models performed local GPU inference. Qwen 7B attempted 55 clips (52 valid responses), Qwen 32B attempted 7 (2 valid), Cosmos attempted 5 (1 valid). The latter two were stopped by an overly broad three-error circuit breaker after JSON-format failures. This is not a GPU compatibility or out-of-memory failure. No positive system swap delta was recorded.

Qwen 7B correctly classified the target label on 20/20 fire clips and 15/15 smoke clips in this small development set. These are visible-phenomenon labels, not emergency judgments. Fall results: 7 valid positives among 10 fall clips, 3 malformed responses, and 6 false positives among 10 normal-activity clips. Strict fall accuracy is 11/20. Its explanations repeatedly confuse lying/sitting/bending with falling. This is not sufficiently reliable for unattended fall alerts. A blinded visual evidence review has not yet been completed.

Benchmark-only corrections: an explicit JSON template, immutable per-run prompt record, separate format/runtime failures, and a circuit breaker restricted to repeated runtime failures. Category parsing remains strict; descriptions are not silently converted into correct labels. The fall definition and input sampling remain unchanged, so this repeat tests the formatting correction without simultaneously tuning temporal prompts. All models must be rerun under the same new protocol.

Run from normal Terminal:

```sh
zsh "./vlm/safety_benchmark/Run-Pilot.command" --archive-previous
```

After GPU preflight succeeds, prior results and judging files are preserved under archives/run-<timestamp>, with prior model logs. Original benchmark code was preserved under archives/pilot-v1-code. Nothing is deleted. The app is unchanged. Six benchmark unit tests pass; the revised GPU run is not yet executed.

This is still a development pilot: no aggression/sparks evaluation, frozen evaluation, continuous-replay false-alert rate, or event-onset delay is established. Eight uniformly sampled images per whole clip may miss fast actions; they are not native continuous video processing.

Cleanup reminder: after evaluation and retention of reports/raw outputs, review the cleanup inventory and remove only benchmark downloads, Cosmos weights, caches and the benchmark environment as desired. Keep the application and its existing Qwen models.
