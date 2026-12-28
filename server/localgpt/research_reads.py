"""Keep two reading slots. Overlap independent network waits only."""
import asyncio
from urllib.parse import urlsplit


async def _batch(urls, read, check):
    """Report each read error separately. Always drain children on pause or disconnect."""
    tasks = []
    try:
        for url in urls:
            check()
            tasks.append(asyncio.create_task(read(url)))
        pending = set(tasks)
        while pending:
            _, pending = await asyncio.wait(pending, timeout=.75,
                                            return_when=asyncio.FIRST_COMPLETED)
            check()
        return await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def collect(primary, reserves, *, read, check, accept, blocked, time_left, detail,
                  allow_parallel=True):
    """Try one model-ranked spare only for a lost slot, never for a third success.

    accept is deliberately synchronous. It owns deduplication, cursor updates,
    cooldowns and recording in selection order, regardless of network timing.
    """
    check()
    primary = list(dict.fromkeys(primary))[:2]
    targets = [url for url in primary if not blocked(url)]
    independent = (allow_parallel and len(targets) == 2 and
                   urlsplit(targets[0]).hostname != urlsplit(targets[1]).hostname)
    detail['parallel_reads'] = independent
    attempted = []
    useful = 0

    async def run(batch):
        nonlocal useful
        urls = [url for url in batch if not blocked(url)]
        if not urls:
            return
        attempted.extend(urls)
        results = await _batch(urls, read, check)
        for url, result in zip(urls, results):
            check()
            if isinstance(result, BaseException) and not isinstance(result, Exception):
                raise result
            useful += int(bool(accept(url, result)))

    if independent:
        await run(targets)
    else:
        for url in targets:
            await run([url])
    check()
    detail['primary_successes'] = useful
    if useful < len(primary) and time_left():
        for url in reserves:
            if url not in primary and not blocked(url):
                detail['reserve_used'] = True
                await run([url])
                detail['reserve_helped'] = useful > detail['primary_successes']
                break
    return attempted
