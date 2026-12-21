"""压测 /health，输出 p50 / p95 延迟——第1课的量化数字来源。

用法：docker compose exec backend python scripts/bench_health.py
"""
import asyncio
import statistics
import time

import httpx

URL = "http://localhost:8000/health"
N = 100


async def main() -> None:
    latencies: list[float] = []
    async with httpx.AsyncClient() as client:
        for _ in range(N):
            t = time.perf_counter()
            r = await client.get(URL)
            r.raise_for_status()
            latencies.append((time.perf_counter() - t) * 1000)
    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[int(N * 0.95) - 1]
    print(f"/health  n={N}  p50={p50:.2f}ms  p95={p95:.2f}ms")


if __name__ == "__main__":
    asyncio.run(main())
