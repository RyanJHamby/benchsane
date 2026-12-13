"""Counterbalanced order, order-effect detection and machine-state warnings in `bench`."""

import math
import random

from benchsane import bench, doctor


def _rows(order_log, carry, effect=0.0, noise=0.002, seed=1):
    rng = random.Random(seed)
    base, head = [], []
    for o in order_log:
        b = 1.0 * math.exp(rng.gauss(0, noise))
        h = math.exp(effect) * math.exp(rng.gauss(0, noise))
        if o[1] == "head":
            h *= math.exp(carry)
        else:
            b *= math.exp(carry)
        base.append(b)
        head.append(h)
    return {"x": {"unit": "s", "bigger_is_better": False, "base": base, "head": head}}


def _balanced(n, seed=3):
    rng, log = random.Random(seed), []
    for i in range(n):
        if i % 2 == 0:
            o = ["base", "head"]
            rng.shuffle(o)
        else:
            o = log[-1][::-1]
        log.append(o)
    return log


def test_order_effect_is_found_and_signed():
    log = _balanced(16)
    fx = bench.order_effects(_rows(log, carry=0.05), log)["x"]
    assert fx["flagged"]
    assert fx["effect"] > 0.04  # slower when it runs second


def test_no_order_effect_is_not_flagged():
    log = _balanced(16)
    assert not bench.order_effects(_rows(log, carry=0.0, effect=0.1), log)["x"]["flagged"]


def test_counterbalanced_order_cancels_carryover_in_the_estimate():
    log = _balanced(16)
    res = bench.analyse(_rows(log, carry=0.08, effect=0.0, noise=0.0005))
    assert abs(res[0]["ratio"] - 1) < 0.08  # the median sits between +c and -c, never at +c on both sides


def test_state_changes_reports_throttle_heat_and_settings():
    before = {"governors": ["performance"], "turbo": False, "throttle_events": 0, "max_temp_c": 50.0, "gpus": None}
    after = {"governors": ["powersave"], "turbo": True, "throttle_events": 4, "max_temp_c": 80.0, "gpus": None}
    w = " ".join(doctor.state_changes(before, after))
    for word in ("governor", "Turbo", "4 thermal throttle", "rose 30 C"):
        assert word in w
    assert doctor.state_changes(before, before) == []


def test_machine_state_is_read_only_and_well_formed():
    s = doctor.machine_state()
    assert set(s) >= {"cpu_mhz_mean", "max_temp_c", "governors", "turbo", "throttle_events", "load_1m", "gpus"}


def test_cpu_list_parsing():
    assert doctor._cpu_list("0-3,8,10-11") == [0, 1, 2, 3, 8, 10, 11]


def test_interference_warnings():
    before = {"clocksource": "tsc", "cpu_jiffies": 1000, "steal_jiffies": 0, "cgroup_throttled": 0,
              "cgroup_throttled_usec": 0, "major_faults": 0, "swap_ins": 0}
    after = {"clocksource": "hpet", "cpu_jiffies": 2000, "steal_jiffies": 100, "cgroup_throttled": 12,
             "cgroup_throttled_usec": 3_000_000, "major_faults": 5000, "swap_ins": 3}
    w = " ".join(doctor.state_changes(before, after))
    for word in ("clock source", "10% of CPU time", "quota 12 times", "3.0 s paused", "5000 major page faults", "3 pages swapped"):
        assert word in w


def test_timer_floor_is_measured():
    res, cost = doctor.timer_floor()
    assert 0 < res < 1 and 0 <= cost < 1


def test_seconds_per_unit():
    assert bench._seconds("ns/iter") == 1e-9
    assert bench._seconds("µs") == 1e-6
    assert bench._seconds("ops/s") is None


def test_bimodal_split():
    from benchsane.stats import bimodal_split
    assert bimodal_split([1.0, 1.01, 0.99, 1.0, 1.02, 1.5, 1.51, 1.49, 1.5, 1.52]) is not None
    rng = random.Random(5)
    assert bimodal_split([rng.gauss(1.0, 0.01) for _ in range(30)]) is None
    assert bimodal_split([1.0] * 9 + [2.0]) is None  # one outlier isn't a mode


def test_arm_big_little_detection(monkeypatch):
    caps = {"/sys/devices/system/cpu/cpu0/cpu_capacity": "446", "/sys/devices/system/cpu/cpu1/cpu_capacity": "446",
            "/sys/devices/system/cpu/cpu4/cpu_capacity": "1024", "/sys/devices/system/cpu/cpu5/cpu_capacity": "1024"}
    monkeypatch.setattr(doctor, "hybrid_cores", lambda: None)
    monkeypatch.setattr(doctor.glob, "glob", lambda pat: list(caps) if pat.endswith("cpu_capacity") else [])
    monkeypatch.setattr(doctor, "read", lambda path, default=None: caps.get(path, default))
    c = doctor._hybrid()
    assert c.level == doctor.WARN and "4,5" in c.fix
