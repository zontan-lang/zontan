from inside import aggregate, parse_cpu_stat, tls_numbers

CPU_STAT = """usage_usec 2500000
user_usec 2000000
system_usec 500000
nr_periods 0
"""


def test_cpu_stat_is_parsed_in_seconds():
    stat = parse_cpu_stat(CPU_STAT)
    assert stat == {"usage_usec": 2.5, "user_usec": 2.0, "system_usec": 0.5}


def test_aggregate_keeps_best_time_and_worst_memory_and_drops_failed_runs():
    samples = [
        {"ok": True, "wall": 0.5, "cpu": 0.6, "maxrss": 10, "peak": 12},
        {"ok": True, "wall": 0.4, "cpu": 0.7, "maxrss": 20, "peak": 11},
        {"ok": False, "failure": "exit 1"},
    ]
    assert aggregate(samples) == {"ok": True, "wall": 0.4, "cpu": 0.6, "maxrss": 20, "peak": 12, "runs": 2}
    assert aggregate([{"ok": False, "failure": "fails (memory.max)"}]) == {"ok": False, "failure": "fails (memory.max)"}


def test_tls_numbers_reads_both_bench_outputs():
    zontan = "aes-128-gcm 256 MB: seal 48.1 ms, open 38.1 ms\nx25519: 160 us per call\n"
    go = "aes-128-gcm 256 MB in place: open 23.8 ms\nchacha20-poly1305 256 MB: seal 205.4 ms, open 186.1 ms\n"
    assert tls_numbers(zontan) == {"aes-128-gcm seal": 48.1, "aes-128-gcm open": 38.1, "x25519 us": 160.0}
    assert tls_numbers(go) == {"aes-128-gcm open in place": 23.8, "chacha20-poly1305 seal": 205.4,
                               "chacha20-poly1305 open": 186.1}
    signatures = "rsa-2048 pss verify: 50 us per call, first call 53 us\necdsa p-384 verify: 359 us per call, first call 1280 us\n"
    assert tls_numbers(signatures) == {"rsa-2048 pss verify us": 50.0, "ecdsa p-384 verify us": 359.0,
                                       "ecdsa p-384 first call us": 1280.0}


if __name__ == "__main__":
    test_cpu_stat_is_parsed_in_seconds()
    test_aggregate_keeps_best_time_and_worst_memory_and_drops_failed_runs()
    test_tls_numbers_reads_both_bench_outputs()
    print("ok")
