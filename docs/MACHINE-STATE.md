# What changes a machine between runs, and what benchsane does about each

Benchmarks lie when the machine changes under them. This page lists every source of change we know of,
and for each says one of four things:

- **Cancelled:** the design makes it hit base and PR equally, so it can't produce a verdict.
- **Detected:** benchsane measures it and says so in `doctor` or in the verdict notes.
- **Yours:** benchsane can't control it; the fix is listed.
- **Out of scope:** not benchsane's job; what to use instead.

Most items are both cancelled and detected: pairing protects the verdict, and the note tells you the
noise floor rose. Corrections with a source are welcome.

## The design, in one paragraph

`bench` runs base and PR on the same machine, in blocks. Blocks come in counterbalanced pairs (one
base-first, one PR-first, in random order), after a discarded warm-up round. Each benchmark gets an exact
sign-test interval on the median of the paired log-ratios, Holm-corrected across the suite. Before and
after the run it snapshots machine state, and it tests for order effects, drift and bimodality. See
[METHODOLOGY.md](METHODOLOGY.md).

## Clocks and timers

| Source | Status | What benchsane does |
|---|---|---|
| Slow clock source (hpet, acpi_pm, xen) | Detected | `doctor` warns; the clock source is recorded before and after each `bench` run, and a switch mid-run is called out (the kernel does this when it judges the TSC unstable) |
| TSC not invariant (no `constant_tsc` / `nonstop_tsc`) | Detected | `doctor` warns: the TSC may tick with frequency or stop in deep idle |
| Timer resolution and read cost | Detected | `doctor` measures both. `ab` warns when runs are under 5 ms. In-process harnesses (criterion, Google Benchmark, JMH) time batches of iterations, which is what makes sub-microsecond numbers meaningful |
| Wall clock jumps (NTP) | Cancelled | `ab` uses the monotonic `perf_counter_ns`; `bench` uses the harness's own timer |
| Work optimized away | Detected | `bench` notes results under 0.5 ns per iteration. Fix: `black_box`, `DoNotOptimize`, JMH `Blackhole` |
| Clocks differing between machines | Cancelled | Base and PR always run on one machine |

## CPU frequency, power and heat

| Source | Status | What benchsane does |
|---|---|---|
| Turbo / boost | Cancelled, detected | Both sides see the same boost behaviour; `doctor` warns; state before/after notes a change. Disable for tight comparisons, keep for production-like numbers |
| Governor and P-states (powersave, schedutil ramp-up) | Cancelled, detected | `doctor` warns; the governor is recorded before/after |
| C-states (wake-up latency) | Detected | `doctor` lists idle states. Yours: limit them for latency work |
| Thermal throttling | Cancelled, detected | Counterbalanced order; throttle count, hottest sensor and mean frequency before/after; drift between halves is noted |
| Power limits (RAPL, laptop power plans) | Detected in part | `doctor` fails on battery and on macOS Low Power Mode; macOS speed limit reported. RAPL limits: not read yet |
| AVX-512 / wide-vector downclocking | Cancelled | Hits both sides when both use the instructions; the kb card `cpu.vector-frequency` explains when it doesn't |

## Cores and scheduling

| Source | Status | What benchsane does |
|---|---|---|
| SMT siblings | Detected | `doctor` warns; pin with `bench --cpus` |
| Intel hybrid P/E cores | Detected | `doctor` warns and prints the performance cores; `bench --cpus <P-cores>` pins the suite |
| ARM big.LITTLE | Detected | `doctor` reads `cpu_capacity` and prints the biggest cores to pin |
| Apple Silicon P/E cores | Detected | `doctor` reports the split. macOS can't pin, so only paired results are meaningful there |
| NUMA placement | Detected | `doctor` reports nodes; yours: `numactl --cpunodebind --membind` in `run` |
| Isolated cores (isolcpus, nohz_full) | Detected | `doctor` reports isolation |
| Background load | Cancelled, detected | `doctor` checks load; load recorded before/after |

## Virtual machines and containers

| Source | Status | What benchsane does |
|---|---|---|
| Runner-to-runner speed (1.81x and 2.34x on ubuntu-latest, two runs) | Cancelled | The reason benchsane exists: both sides run in the same job. [Data](calibration/threshold-vs-paired.md) |
| Steal time (noisy neighbours) | Detected | Steal share during the run is noted when it reaches 2% |
| CPU credits (t3, t4g burstable) | Detected in part | Shows up as steal and drift; kb card `cloud.burst` |
| Container CPU quota (CFS throttling) | Detected | `doctor` reports the limit; throttle count and paused time during the run are noted |
| Memory pressure, swap | Detected | `doctor` checks swap; swap-ins during the run are noted |

## Warm-up and carryover

| Source | Status | What benchsane does |
|---|---|---|
| JIT tiers, class loading | Cancelled, detected | Warm-up round discarded; counterbalanced order; order-effect test notes a benchmark that changes when it runs second |
| GC heap state | Cancelled, detected | Same; the median and sign test are robust to individual pauses |
| CPU caches, branch predictors | Cancelled | Each side runs its own process; counterbalancing evens out what the previous run left behind |
| Page cache (files, binaries) | Cancelled, detected | Warm-up round; major page faults during the run are noted. Yours: warm or drop caches in `setup` |
| Bimodal steady states | Detected | `bench` notes benchmarks whose runs fall into two clusters |

## The code's surroundings

| Source | Status | What benchsane does |
|---|---|---|
| Memory layout, ASLR, environment size | Detected in `ab` | `ab --env-pad` varies the environment size; `examples/layout-bias` shows the effect. Not yet in `bench` |
| Builds that differ for reasons other than the code | Yours | Build both refs the same way with `setup` |
| Different toolchains | Detected | Toolchain versions are in the environment capture |
| Thread counts (OMP, MKL, OpenBLAS, GOMAXPROCS) | Detected | Recorded in the environment capture in `bench.json` |

## GPUs

benchsane times whatever your harness reports. It doesn't launch kernels, synchronize the device or lock
clocks, so the harness must do those. What it adds:

- `doctor` checks NVIDIA persistence mode, current clock-limit reasons and PCIe link width.
- `bench` records SM and memory clocks, temperature, power and clock-limit reasons before and after
  (NVIDIA via `nvidia-smi`, AMD via `rocm-smi`), and notes power, thermal or sync-boost limits at the end of a run.
- Base and PR share the GPU and its thermal state, alternately, so slow changes cancel as they do on CPUs.

Yours: synchronize before reading a timer (CUDA events or `torch.cuda.synchronize()`), lock clocks for tight
comparisons (`nvidia-smi -lgc <min>,<max>`), and warm up kernels and allocators. Out of scope: multi-GPU and
multi-node training, TPUs, Trainium and FPGAs (custom JSON still works).

## Out of scope today

- **Tail latency (p99, p999).** Verdicts are about the median. A change that only moves rare events can pass
  unseen. A quantile test is planned.
- **Throughput under load** (servers, LLM serving). Use an open-loop load generator, then give benchsane its
  summary numbers as custom JSON.
- **Windows, mobile and browsers.**
