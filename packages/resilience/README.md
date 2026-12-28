# resilience

Deadline budgets and retries with exponential backoff and full jitter. Standard library only.

```python
from resilience import Deadline, RetryPolicy, retry

reply = await retry(
    lambda timeout: stub.GetOrder(request, timeout=timeout),
    policy=RetryPolicy(attempts=3, attempt_timeout=5),
    deadline=Deadline.after(15),  # all attempts and waits together
    retry_on=lambda e: isinstance(e, grpc.aio.AioRpcError) and e.code() is UNAVAILABLE,
)
```

`retry_on` is yours: the block knows no protocol. Retry only what is safe to run twice.
Details: [docs/components/resilience.md](../../docs/components/resilience.md).
