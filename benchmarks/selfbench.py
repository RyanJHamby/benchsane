"""benchsane's own benchmark suite, run on every PR by benchsane itself (docs/maintainers/selfbench.workflow.yml).

Times the code that decides verdicts, using the checkout it runs in (PYTHONPATH=src), and writes
github-action-benchmark's customSmallerIsBetter format to the path given as the first argument.
"""

import json
import random
import sys
import time

from benchsane import bench, stats, suites


def best_of(fn, repeat: int = 5, number: int = 10) -> float:
    best = float("inf")
    for _ in range(repeat):
        t = time.perf_counter()
        for _ in range(number):
            fn()
        best = min(best, (time.perf_counter() - t) / number)
    return best


def main(out: str) -> None:
    rng = random.Random(1)
    logs = [rng.gauss(0.01, 0.05) for _ in range(500)]
    pvalues = [rng.random() for _ in range(300)]
    go_output = "\n".join(f"BenchmarkF{i}-8   \t 1000000\t {1000 + i} ns/op" for i in range(300))
    cases = {
        "stats.sign_ci n=500": lambda: stats.sign_ci(logs),
        "bench.sign_p n=500": lambda: bench.sign_p(logs),
        "bench.holm m=300": lambda: bench.holm(pvalues),
        "suites.parse go, 300 benchmarks": lambda: suites.parse("go", go_output),
    }
    rows = [{"name": name, "unit": "s", "value": best_of(fn)} for name, fn in cases.items()]
    with open(out, "w") as f:
        json.dump(rows, f, indent=1)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "selfbench.json")
