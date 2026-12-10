# Review a paused Qwen4 benchmark offline

Keep Qwen4-35B-A3B experimental and opt-in. A historical run is useful when reviewing the same setup. Current admission, defaults and authorization are separate decisions. PatterOS records the handoff. The reviewed benchmark harness owns execution and its original attempt journal.

## Historical evidence boundaries

The [machine-readable summary](model-tests/qwen4-summary-v1.json) and
[version 1 schema](model-tests/qwen4-summary-v1.schema.json) describe only the
public observations below. Each case has one evidence type. The context label
identifies the case. Loaded slots and planned slots are distinct fields. Fit
records describe token capacity, correctness records describe a task outcome,
and throughput would require timed tokens for the exact case. This summary
includes no timing or power measurements. Unattempted cases have no result.
Use the separately verified inputs below for offline resume review.

| Backend and case | Evidence available | Open question |
| --- | --- | --- |
| AMD Vulkan, 32K slot | Synthetic protocol fit. The two reviewed cases processed 32,000 input tokens plus 128 output tokens in 32,768 slots, with zero reported cache reuse and no truncation. | Useful retrieval, formatting, power and production context remain separate. |
| AMD Vulkan, 24K slot | Practical correctness was observed on a separately reviewed compact evidence-selection case. Full-ledger retrieval and response formatting had different outcomes. | Repeat quality scoring with pinned fixtures and an independent scorer. The fit result alone gives no quality or speed conclusion. |
| AMD Vulkan, 36K and 40K | No attempts in this evidence. | Both remain open. |
| NVIDIA CUDA, 2K case | Measured fixed-length run with 2,048 input, 128 output and a 2,304-token loaded slot. | Natural-output quality and longer context remain open. |
| NVIDIA CUDA, 3K and 8K | No-allocation estimates only, with 3,072 and 8,448 slots respectively. | There is no measured inference, retrieval, memory use or speed for these cases. |

Weight revision and ordered shards, runtime build and libraries, backend, context, cache format, placement, batch settings, reserve floors, grader and case must match before comparing results. Keep estimated demand and sampled physical memory separate. Record latency and decode rate for exact cases. Compare power only with comparable under-load instrumentation. The underlying runner sources, raw receipts and host details stay in the approved private handoff. [Qwen model card](https://huggingface.co/Qwen/Qwen4-35B-A3B) · [GGUF distribution](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF)

## Preserve the paused case

1. Retain the exact approved archive hashes and member inventories in the private operator record. Resolve the selected source tier and verify its runtime, libraries, ordered model artifacts, estimator inputs, fixture and scorer against independently reviewed pins. The recovery archive is a source and evidence snapshot. The CUDA companion records results and estimates. Restore their missing prerequisites separately. The member digests verify the retained bytes. Review licensing and release audience independently before reuse or redistribution.
2. Check the original authoritative attempt journal. If the prior attempt is unresolved after a disconnect, disposition it there before retrying. Require independent evidence of child exit and listener closure for that exact scoped attempt. Review a saved completed receipt before considering any repeat. Preserve the paused state when the original scope or result is uncertain.
3. Carry the case and setup digests forward. On any future separately approved live run, require current resource and owner availability observations, the original reserve floors and the exact placement and runtime verification. Any setup change requires a newly reviewed case. Keep estimators separate from workload tests and never promote local inference to a default from these receipts.
4. After a repeat, retain the original and new receipts separately. Record
   loaded slots, token counts, truncation and cache reuse for a fit case.
   For a quality case record scorer and output-format outcomes separately.
   For throughput, retain the exact input/output counts and timing boundaries
   for prefill and decode. Require comparable instrumentation for a power
   comparison. Hold any comparison whose workload or setup differs.

## Version 1 review input

The optional offline checker compares two separately pinned local JSON files on Linux. It consumes only a deliberately constructed review record. Archived runner or result receipts need a separately reviewed mapping. Use independently obtained SHA-256 pins for both files.

- **Plan** has exactly `schema: 1`, `kind: benchmark-resume-plan`, `backend` (`cuda` or `vulkan`), `case_sha256` and `setup_sha256`. The case digest identifies the exact fixture and scoring contract. The setup digest identifies the complete reviewed runtime, weights, placement, parameters and admission floor. Keep those inputs private.
- **Checkpoint** has exactly `schema: 1`, `kind: benchmark-resume-checkpoint`, `plan_sha256`, `state`, `closure` and `result_sha256`. Bind it to the exact plan bytes. State is `not-attempted`, `held`, `in-progress`, `complete` or `unknown`. Closure is `clear`, `busy` or `unknown`. An archived report cannot certify current process state. Use a reception or reconciliation receipt from the actual authority before recording clear. A complete checkpoint requires a result receipt digest. Other states use null.

```bash
python3 -I -B scripts/benchmark_resume_review.py --plan PLAN.json --plan-sha256 PLAN_SHA256 \
  --checkpoint CHECKPOINT.json --checkpoint-sha256 CHECKPOINT_SHA256
```

Exit 0 means `check-receipt` or `attended-review`. Exit 1 means `hold` for different plan bytes or `reconcile` for unresolved work or closure. Exit 2 means invalid or unreadable input. All output leaves current readiness unverified and grants no authority. The checker starts no process, checks no device and runs no benchmark. Run the [synthetic CLI fixtures](../tests/test_benchmark_resume_review.py) to review the contract offline.
