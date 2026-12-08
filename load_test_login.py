import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

AUTH_URL = "https://the-internet.herokuapp.com/authenticate"
TOTAL_REQUESTS = 30
CONCURRENCY = 10


def single_login_attempt(idx: int) -> tuple[int, float, bool]:
    payload = urlencode({"username": "tomsmith", "password": "SuperSecretPassword!"}).encode("utf-8")
    req = Request(
        AUTH_URL,
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    start = time.perf_counter()
    try:
        with urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            elapsed_ms = (time.perf_counter() - start) * 1000
            ok = resp.status == 200 and "You logged into a secure area!" in body
            return resp.status, elapsed_ms, ok
    except HTTPError as e:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return e.code, elapsed_ms, False
    except URLError:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return 0, elapsed_ms, False


def run_load_test() -> None:
    latencies = []
    successes = 0
    statuses = {}

    wall_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
        futures = [pool.submit(single_login_attempt, i) for i in range(TOTAL_REQUESTS)]
        for fut in as_completed(futures):
            code, ms, ok = fut.result()
            latencies.append(ms)
            statuses[code] = statuses.get(code, 0) + 1
            if ok:
                successes += 1

    total_sec = time.perf_counter() - wall_start
    latencies.sort()
    p95_index = max(0, min(len(latencies) - 1, int(0.95 * len(latencies)) - 1))

    print(f"Requests: {TOTAL_REQUESTS} | Concurrency: {CONCURRENCY} | Duration: {total_sec:.2f}s")
    print(f"Throughput: {TOTAL_REQUESTS / total_sec:.2f} req/s | Successes: {successes}/{TOTAL_REQUESTS}")
    print(f"Status breakdown: {statuses}")
    print(
        f"Latency (ms): min={min(latencies):.1f}, avg={statistics.mean(latencies):.1f}, "
        f"p95={latencies[p95_index]:.1f}, max={max(latencies):.1f}"
    )


if __name__ == "__main__":
    run_load_test()