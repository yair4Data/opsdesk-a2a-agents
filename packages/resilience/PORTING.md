# Porting resilience

- **Implement:** a `retry_on(error) -> bool` for your client library, and pass the `timeout`
  each attempt receives on to that library.
- **Settings:** `RetryPolicy` (attempts, backoff, per-attempt timeout) and a `Deadline`.
- **Known coupling:** none. Async only (asyncio's `sleep`; pass another as `sleep=`).
