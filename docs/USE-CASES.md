# Use cases: what benchsane covers, by workload and hardware

**Covered** means the design or a check handles it today. **Partial** means it works with a caveat. **Not
covered** means use something else, named in the row. Machine-level details are in [MACHINE-STATE.md](MACHINE-STATE.md).

## Libraries and microbenchmarks in CI

| Workload | Hardware | Main risks | Status |
|---|---|---|---|
| Rust, criterion / `cargo bench` | Hosted runners, laptops | Runner speed varies; stored baselines | Covered (`tool: cargo`; criterion needs `-- --output-format bencher`) |
| Go, `go test -bench` | Hosted runners | GC and scheduler noise | Covered (`tool: go`) |
| Python, pytest-benchmark | Hosted runners | GC, imports | Covered (`tool: pytest`) |
| NumPy / SciPy kernels | x86 AVX-512, Apple Silicon | BLAS threads, vector downclocking, hybrid cores | Covered: thread env vars and hybrid cores recorded; pin with `--cpus` |
| C++, Google Benchmark | CI, bare metal | Frequency scaling | Covered (`tool: googlecpp`) |
| C++, Catch2 | CI | Same | Covered (`tool: catch2`) |
| JavaScript, benchmark.js | Hosted runners | JIT warm-up | Covered (`tool: benchmarkjs`, ops/sec) |
| JVM, JMH | Bare metal, cloud | JIT tiers, GC, bimodal steady states | Covered via custom JSON; bimodality and order effects are flagged. Let JMH handle forks and warm-up |
| .NET, BenchmarkDotNet | Linux runners | Tiered JIT | Partial: custom JSON today, a parser is planned; Windows isn't supported |
| WASM runtimes (CLI) | Runners | JIT tiers | Covered via custom JSON |
| Regex and parser engines | Any | Input-dependent bimodality | Covered; bimodality flagged |
| Crypto and hashing | x86, ARM | Vector downclocking | Covered: hits both sides; kb card `cpu.vector-frequency` |
| Sub-microsecond microbenchmarks | Tuned bare metal | Timer resolution, dead-code elimination | Covered: harness batches iterations; `doctor` measures the timer; results under 0.5 ns flagged |
| Memory allocators | Bare metal | Layout, fragmentation, THP | Partial: THP checked; use `ab --env-pad` for layout |
| CLI startup time | Any | Page cache, dynamic linking | Covered by `ab` (fresh processes) |

## Systems and services

| Workload | Hardware | Main risks | Status |
|---|---|---|---|
| Low-latency trading, matching engines | Isolated cores, nohz_full, tuned NICs | SMT siblings, IRQs, tails in ns | Partial: isolation, SMT and governor checked, `--cpus` pinning; tails not covered yet |
| Database engines (OLTP) | NVMe, cloud disks | Page cache, buffer pool, fsync | Partial: major faults flagged; warm or drop caches in `setup` |
| Analytical queries | Big-memory, NUMA | NUMA placement, bandwidth | Covered: NUMA and THP checked; bind with `numactl` in `run` |
| Storage and filesystems | NVMe, cloud block storage | Cache vs disk, burst credits | Partial: faults and steal flagged; kb cards `storage.traps`, `cloud.burst` |
| Compilers (rustc, LLVM, GCC) | CI, bare metal | Long runs, layout | Covered: `--max-minutes`; layout via `ab --env-pad` |
| RPC and network services, latency SLOs | Cloud, bare metal | Jitter, p99 | Not covered: tails and load. Use an open-loop load generator, then compare its summary numbers |
| Kernel-bypass networking (DPDK) | Tuned NICs | IRQ affinity, polling | Partial: isolation checked; NIC tuning is yours |
| Multi-threaded scaling | Many-core servers | SMT, NUMA, turbo by active cores | Covered: checks plus `--cpus` |

## GPUs and accelerators

| Workload | Hardware | Main risks | Status |
|---|---|---|---|
| PyTorch / CUDA inference | NVIDIA A100, H100, L4, consumer | Async kernels, boost, thermal and power limits | Partial: clocks, temperature, power and limit reasons recorded before/after; the harness must synchronize |
| ROCm inference | AMD MI300, Radeon | Same | Partial: `rocm-smi` state recorded |
| LLM serving (tokens/s, time to first token) | GPU servers | Batching, KV cache, load | Not covered: needs a load generator; compare its summary numbers |
| Training step time | Multi-GPU nodes | NCCL, interconnect | Not covered (multi-node) |
| TPU, Trainium, FPGA | Cloud accelerators | Vendor clocks | Not covered: custom JSON only |

## Where it runs

| Environment | Main risks | Status |
|---|---|---|
| GitHub hosted runners | 1.8x–2.3x speed spread, neighbours | Covered: the calibrated case |
| GitLab, Jenkins, Forgejo, Gitea | Same | Covered: component, Jenkinsfile, workflow ([CI.md](CI.md)) |
| Self-hosted bare metal | Other jobs, turbo, C-states | Covered: checks plus pairing |
| Kubernetes runners | CPU quota throttling, neighbours | Covered: quota throttling and pause time flagged |
| Cloud VMs (EC2, GCE, Azure) | Steal, burst credits | Covered: steal flagged |
| Graviton, Ampere ARM | Different PMUs | Covered: no x86 assumptions in the statistics |
| ARM boards (Raspberry Pi, Jetson) | big.LITTLE, passive cooling | Covered: core capacities and throttling flagged |
| Apple Silicon | P/E cores, no pinning, thermal limits | Partial: split and speed limit reported; only paired results are meaningful |
| macOS hosted runners | Very noisy | Partial: works, but small changes aren't detectable |
| Air-gapped and regulated networks | No network, audits | Covered: no network calls, stdlib only, signed releases with SBOM |
| Windows, mobile, browsers | | Not covered |

## For agents

| Workload | Status |
|---|---|
| Checking a speed claim in a PR description | Covered: `check`, Action `mode: claim` |
| An agent measuring before it quotes a number | Covered: Skill and read-only MCP server |
