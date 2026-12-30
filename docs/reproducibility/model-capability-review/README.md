# Model capability review

## Assay context

The per-reading MIC base model encodes sequence descriptors, organism, organism class,
and target statistics computed from training readings. `TargetEncoding.features_for`
does not explicitly encode strain, culture medium or salt concentration. Retaining a
strain in an observation record is not the same as using it as a prediction feature.

Reference readings adapt a study-level predictive distribution. They do not identify
separate causal effects for salt, medium or strain and cannot establish general transfer
to an unmeasured high-salt environment. The API now returns this scope in `context_scope`,
and the measurement UI shows it beside the estimates. No new environmental feature or
retrained model is claimed by this change.

High-salt use should be described as evidence gathering and experiment planning. A
quantitative salt-specific MIC claim needs condition-matched measurements and evaluation.
A useful next study would preserve strain, medium, salt identity/concentration, pH,
inoculum and assay protocol; freeze the model and comparison plan before evaluating
held-out studies. Merely adding empty columns would not provide that capability.

## Evidence vocabulary

| Evidence | What it supports | What it does not establish |
| --- | --- | --- |
| H1/H2/H3 internal comparisons | Development comparisons under the documented corrected splits and controls | A restored independent confirmation set |
| APEXgo published panel | External-panel evaluation on another study's measured peptides; the checked training catalogue had no neighbour at the reported ≥80% identity threshold | A wet-lab test of newly generated AMPilot candidates; absence from every third-party pretraining source |
| QMAP protocol | Evaluation under an externally defined benchmark and its training-homology mask | Fully independent database provenance: both data collections draw from DBAASP |
| Generated candidates | Computational candidates and independently checked formal constraints where applicable | Experimentally verified activity, salt tolerance, safety or target specificity |

The team has not completed prospective wet-lab validation of its generated candidates.
A computational performance benchmark cannot fill that biological-validation gap.

## Performance protocol

`tools/benchmark_local_generator.py` times the installed CPU subprocess entry point with
local assets in offline mode. Batch sizes are 1 and 4, with 20 measured requests per
batch size and one excluded warmup each. Seeds are 0–19, guidance is 4 and the prompt is
fixed. Every request starts a fresh Python process and includes imports, model loading,
inference and file output. OS caches are not flushed. This is neither boot-cold timing
nor a persistent, already-loaded model benchmark.

p50/p95 are descriptive sample quantiles (linear interpolation); with n=20 per batch,
p95 is a coarse tail estimate. Throughput divides returned sequences by total measured
request time and includes startup overhead. It is not concurrent serving capacity.

Generator maximum RSS comes from macOS `time -l`. An additional 0.2-second sample sums
RSS for the generator process tree and the running application server tree. Samples can
miss peaks and RSS can double-count shared pages. Browser, external LLM infrastructure,
and other desktop processes are excluded. This is a server-side generation workload,
not a complete multi-step Agent session or total workstation memory measurement.

An initial pilot failed before model loading because macOS's timing utility did not
preserve the required expat library override. The corrected command passes
`DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib` explicitly through `/usr/bin/env`.
The pilot failure is retained separately and is not counted as an inference success.

The benchmark's `valid` flag means a successful request with the requested number of
sequences and EMA weights. It does not mean those sequences satisfy the prompt or have
biological activity. Per-sequence outputs retain their actual property-match flags.

Source: [target feature encoding](../../../backend/amp/measure/baselines.py),
[measurement response](../../../backend/amp/measure/service.py), and
[measurement interface](../../../frontend/studio/components/MeasurementPlanner.vue).

To repeat on a Mac with the installed generator and its Python environment:

```bash
DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib python3 tools/benchmark_local_generator.py \
  --workdir /absolute/path/to/prot_flow \
  --python /absolute/path/to/generator-environment/bin/python \
  --checkpoint /absolute/path/to/tc_srf_amp_finetune_last_.pth \
  --output /absolute/path/to/new-result-directory \
  --repeats 20 --batches 1 4
```

The library override is specific to the observed installation; record any different
installation setting. To sample the application server's process-tree RSS alongside
generation, additionally pass `--service-pid PID`. Otherwise the combined measurement
contains the generator process tree only. Run sequentially when the machine is idle;
this protocol does not evaluate concurrent serving or thermal steady-state capacity.

The host remained a shared desktop/service machine; other applications were not stopped,
and OS-wide background load was not controlled. The timing includes the monitoring
loop's observation overhead. The measured entry point is the unconstrained strict-text
path, not the separate hard-constraint decoder. Do not transfer these latency or
throughput numbers to every generation mode, prompt, batch size or Agent workflow.

## Observed results

All 40 measured requests and both warmups completed with EMA weights. The 16 assets
listed in the pinned asset lock matched their SHA-256 hashes; all recorded generator
Python sources were unchanged at the post-run check. Individual output hashes match
the retained candidate files. Log copies replace local application/output paths with
placeholders; candidate JSON and timing records are unchanged.

| Batch | Measured requests | p50 (s) | p95 (s) | Returned sequences/s | Maximum generator RSS (GiB) | Sampled server + generator peak RSS (GiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 20 | 6.21 | 6.83 | 0.159 | 2.69 | 2.48 |
| 4 | 20 | 8.67 | 8.96 | 0.464 | 2.51 | 2.42 |

Observed host: Apple M4, 16 GiB installed memory, macOS 26.0. These are measurements for this fixed workload, not minimum system requirements. The historical 6.92 s and 18.00 s records are not pooled with this standardized series.
