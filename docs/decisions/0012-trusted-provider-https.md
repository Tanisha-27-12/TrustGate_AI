# Decision 0012 — Trusted provider HTTPS transport

**Status** Implemented for offline TLS fixtures. Live provider acceptance
remains open.

Use `agent.runner.provider_https.send_https` as an explicit `HTTPSender`
in the trusted runner. Take the two allowed URLs from the existing adapters.
Validate the exact method, URL, and provider authentication header before
starting the worker. Use the system trust store with hostname verification
and send one HTTP/1.1 request over a fresh TLS connection. Attempt only the
resolver's first address. The sender uses a direct connection and returns
HTTP statuses for the adapters to apply Decision 0010's fallback policy.

A socket idle timeout can reset whenever response data arrives and cannot
bound blocking DNS. Give each invocation a trusted subprocess that exchanges
the request and response over private pipes. The runner supervises it using
the original monotonic deadline and kills and reaps it when necessary. The
worker receives a fixed environment and a constant command. Request JSON,
credentials, and response bodies move through the pipes. Errors leave the
worker as fixed codes. Use `http.client` for request encoding and require
unambiguous response lengths, chunk terminators, and a verified TLS EOF for
close-delimited bodies. Cap request JSON at 256 KiB, authentication values at
8 KiB, response framing lines at 32 KiB in aggregate, and response bodies at
1 MiB. Keep TLS, framing, and limit failures terminal.
[Python HTTP client](https://docs.python.org/3/library/http.client.html)
[Python TLS client](https://docs.python.org/3/library/ssl.html#client-side-operation)

The test harness substitutes localhost addresses and fixture roots inside
the worker, preserving the production URL and hostname checks. The runner
records **mocked-provider development evidence** and verifies the audit log
against its local anchor. Before any real keys are introduced, the owner must
select both model IDs, authorize the credentials, and decide how to address
the shared OS identity of the runner and agent. Live provider compatibility
requires a separate acceptance run after those decisions.
[Decision 0010](0010-hosted-backends-and-fallback.md)
[Decision 0011](0011-mocked-provider-trials.md)
[Runner](../../agent/runner/README.md)

## Verification

Before implementation, the Linux targeted suite passed 119 existing cases
and reported 45 setup errors for the missing sender module. After
implementation, the targeted suite passed all 164 cases. The full suite
passed 413 cases with two Docker skips and zero failures or setup errors.
The reported Phase 7 baseline was 368 passes with two Docker skips.

The configuration C TLS fixture completed through one eligible OpenRouter
attempt on the first proposal and verified all four audit rows against the
local anchor. Terminal TLS verification failures made no OpenRouter request.
The fixtures verified socket closure on deadline expiry, worker reaping, and
the absence of synthetic credential, raw body, and header markers from
diagnostics, summaries, and agent inputs.
[TLS and trial fixtures](../../tests/test_provider_https.py)
