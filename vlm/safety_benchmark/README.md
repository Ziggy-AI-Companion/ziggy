# Isolated VLM safety benchmark

User-authorized local benchmark. App source, prompts, settings, environment and existing model weights are not modified. Existing Qwen checkpoints are opened read-only. Dataset/Cosmos downloads and the separate environment are under this directory.

## Current execution limit

The chat shell cannot initialize Metal. Actual model inference requires running `Run-Pilot.command` from normal macOS Terminal. This is not a CPU benchmark and there is no CPU fallback. The launcher refuses to run while the app server is listening on port 8765. It never stops that server automatically.

## Pilot versus full evaluation

This first runnable stage is a development/compatibility pilot using official URFD RGB clips and FIRESENSE media after label verification. It is NOT the final frozen 600-example benchmark. Aggression/sparks, cross-dataset generalization, continuous replay, false alerts/hour, event-onset latency and ChatGPT qualitative judging remain pending. See DATASET_CATALOG.csv for source access status. Do not interpret pilot success as completed safety validation.

All models receive identical frames (up to eight evenly spaced per whole clip, longest edge 640), the same task and a 256-token output budget. This is offline whole-clip classification, not causal replay. Fire/smoke labels refer to visible phenomena, not automatically dangerous uncontrolled fires. No labels or descriptive file paths enter the prompt. Private reasoning is omitted from saved final answers. Unknowns/errors remain in denominators and count against positive-event recall. Output generation is sequential after a separate warm-up, one model per process.

Model weights: current app-pinned Qwen2.5-VL 7B/32B 4-bit; Cosmos Reason1 7B MLX 4-bit revision 9921dabe46e862b71f299cc6948fa78ae8a0261e. Cosmos compatibility and its output format are unverified until the actual Metal pilot runs. It has a two-hour per-model timeout and stops a model after three consecutive sample failures. A reasoning-budget failure is recorded, never treated as a correct answer.

## Running

Wait for preparation and media verification to finish. Then run in Terminal:

    ./Run-Pilot.command

It prevents idle sleep for the duration of the run. It does not configure the system permanently. Results are saved after every sample. Per-model progress is in logs/qwen7b.log, logs/qwen32b.log and logs/cosmos7b.log. Results are in results/REPORT.md, summary.json and run_status.json. A second invocation refuses to overwrite existing results.

A completed pilot leaves the full benchmark stages pending for follow-up. No real alerts, API billing, cloud GPU, live camera capture, automatic dataset registrations or email requests are enabled.

## Cleanup reminder

The scheduled reminder tool failed, so no scheduled notification is active. The launcher and report display a cleanup reminder when the pilot ends. After results are reviewed, run:

    .venv/bin/python cleanup_inventory.py

This only inventories space; it never deletes files. Preserve results and manifests, then review removing data/, models/ (benchmark Cosmos only), .hf-cache/, .uv-cache/, and .venv/. Do not remove ../models/ or the app environment. URFD is CC BY-NC-SA 4.0 for noncommercial academic use; FIRESENSE metadata specifies CC BY 4.0. Dataset terms and source attribution are retained in manifests.
