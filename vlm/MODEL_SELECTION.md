# Model selection review

Decision: use Qwen2.5-VL-7B-Instruct, MLX 4-bit, as the default live-tier **candidate**, with Qwen2.5-VL-32B-Instruct, MLX 4-bit, as an optional on-demand larger candidate. Preserve Qwen3.5 27B/9B presets for controlled comparisons. Load only one at a time in this first milestone; automatic tier routing and simultaneously resident models are not implemented.

## What the evidence establishes

Qwen's model card and technical report document dynamic-resolution image processing, video input with temporal information, object localization, document understanding and video benchmark results. MLX Community publishes 7B and 32B 4-bit conversions, and the installed MLX-VLM 0.7.9 has an explicit `qwen2_5_vl` implementation and processor patch.

| Claim in the supplied recommendation | Assessment |
|---|---|
| Qwen2.5-VL currently dominates the two leaderboards | Not verified. The public Space pages are dynamic. Rank, model size, precision, frame count, dataset and evaluation version must be captured before drawing that conclusion. A leaderboard score for original weights does not establish the score of a particular MLX 4-bit conversion. |
| Good candidate for video and spatial tasks | Supported as a general model capability by the official model card/report. Not evidence of reliable fall detection, persistent object tracking or real-time performance on this Mac. |
| Better than image-only models for temporal tasks | A video-capable model is appropriate for temporal tests, but it must receive a sequence with timing. The present application passes one image per request and has no temporal memory. Qwen3.5 also supports video; it should not be excluded as image-only. |
| Native resolution preserves all small details | Too strong. Qwen's processor supports min/max pixel budgets and aspect-ratio-preserving resizing. Camera resolution, our capture resolution, JPEG quality and model preprocessing all affect retained detail. Higher resolution consumes more computation and memory. |
| Fits 64 GB | The public MLX files are approximately 5.64 GB (7B) and 19.8 GB (32B). This suggests each 4-bit model is plausible individually, but weight storage is not total runtime memory. Measure vision tensors, KV cache, GPU allocation peak and system pressure at the actual input budget. Do not substitute full precision 32B weights. |
| Local operation means zero latency | Incorrect. Local operation removes cloud inference and network transit; capture, preprocessing, prefill, decode and speech still take time. |
| Grounding supports medication confirmation | Grounding is useful for finding a visible object, not proof of pill identity, dosage, administration or ingestion. Medication confirmation is excluded from this prototype. |

## Experiment order

1. From normal Mac Terminal, run the 7B synthetic image benchmark, then ordinary Desk Pro object/text queries and local speech. Capture measured cold load separately from warm TTFT, decode rate, total latency and MLX allocation peak.
2. Evaluate the same scene script in baseline and motion-gated modes at the same resolution and output limit. Count missed changes, unnecessary calls and quality failures. Motion gating reduces calls; it can miss small changes.
3. Compare 7B with Qwen3.5 9B and, where useful, 27B or Qwen2.5-VL 32B. Additional models download only when selected. Record the fixed revision and quantization. Do not claim a quality gain based solely on parameter count.
4. Add a bounded in-memory sequence with capture timestamps for actual temporal tests. First evaluate a tiny fixed sequence through the MLX video path; verify frame order and timing reach the processor. Multiple independent image descriptions are not a temporal benchmark. Then compare motion/event sampling against periodic sampling on the same sequence. No room-video disk recording by default.
5. Add automatic deep-tier routing only if measured improvement justifies its load time and latency. Deterministic reminder timers and safety check-in rules remain outside both models.

## Sources

- [Official Qwen2.5-VL 7B model card](https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct): video input, benchmark tables and resolution-budget examples.
- [Qwen2.5-VL technical report](https://arxiv.org/abs/2502.13923): dynamic resolution, temporal encoding and spatial localization.
- [MLX 7B 4-bit conversion](https://huggingface.co/mlx-community/Qwen2.5-VL-7B-Instruct-4bit): public MLX artifact and size.
- [MLX 32B 4-bit conversion](https://huggingface.co/mlx-community/Qwen2.5-VL-32B-Instruct-4bit): public MLX artifact and size.
- [Official Qwen3.5 27B model card](https://huggingface.co/Qwen/Qwen3.5-27B): image/video capability and direct-response configuration.
- [Open VLM Leaderboard](https://huggingface.co/spaces/opencompass/open_vlm_leaderboard).
- [Open VLM Video Leaderboard](https://huggingface.co/spaces/opencompass/openvlm_video_leaderboard).

Deployment status: application and dependencies installed; Desk Pro capture verified; GPU inference and actual voice output require normal Terminal verification. The initial 27B download was interrupted by this session's model-CDN network policy and is incomplete. No additional model weights were downloaded after that block.
