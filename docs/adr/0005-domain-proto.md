# 0005. Domain gRPC contract: typed requests, τ²'s bytes in responses, a package of its own

- **Status:** accepted
- **Date:** 2026-12-20

## Context

Phase 2 puts τ²-bench's retail state and tools behind a gRPC service (platform mode,
[ADR 0002](0002-tau2-integration.md)). The MCP servers call it; τ² then scores the episode
by replaying the recorded tool calls. Three facts shape the contract:

1. **τ² records a tool result as a string:** `json.dumps(model_dump(result))` for a model,
   the plain string for a `str` result, or `"Error: <message>"` when the tool raises.
2. **Replay compares those strings.** In strict mode each re-executed write must give the
   exact recorded output (reads are skipped during replay, but they still feed the agent,
   so they must also match benchmark mode for A and B to agree).
3. **State is per episode.** Every episode starts from a fresh retail database, and the
   eval runner runs several episodes at once.

## Decision

- **Typed requests.** One request message per RPC, one field per τ² tool argument. The six
  flat address arguments become one `Address` message. buf's `STANDARD` lint rules apply,
  so every RPC has its own `<Rpc>Request` and `<Rpc>Response`, free to evolve apart.
- **Responses carry τ²'s output verbatim** in `string result_json = 1`. The service calls
  τ²'s own tool and passes its serialized output through untouched. A failed tool check
  becomes a non-OK gRPC status whose message is τ²'s error text; the MCP layer turns it
  back into `"Error: <message>"`.
- **`episode_id` is field 1 of every request.** The service keeps one database copy per
  episode; `EpisodeService.StartEpisode` / `EndEpisode` create and drop it.
- **Four services, split by who may call them:** `AccountService`, `OrderService`,
  `BillingService` (cancel and return, which refund, plus payment-method changes), and
  `EpisodeService`. A later phase guards each with its own scopes (`billing:refund`...).
- **τ²'s generic tools stay out** (`calculate`, `transfer_to_human_agents`): they touch no
  domain state.
- **The generated Python lives in its own workspace member, `packages/opsdesk-proto`**
  (top-level module `opsdesk`, because generated code imports itself as `opsdesk.v1`).
  It's committed, so `make install && make test` need no buf. `make proto` regenerates it;
  CI fails if it's stale.
- **A drift test** (`apps/domain_service/tests/test_proto_matches_tau2.py`) checks that
  every τ² READ/WRITE retail tool has exactly one RPC with the same arguments.

## Alternatives rejected

- **Fully typed responses** (`Order`, `User`, `Product` messages). The usual protobuf
  practice, and better for non-agent clients. But the MCP side would have to rebuild τ²'s
  exact JSON from them: key order, `null` for unset optional fields, float formatting.
  Any slip fails strict replay, and the only consumer (an agent) reads JSON anyway. If a
  typed client appears later, add typed fields beside `result_json` (a new field number,
  so old clients are unaffected).
- **Episode id in gRPC metadata** (a header, like a trace id). Keeps requests closer to the
  tool arguments, but hides a required input from the schema, from `grpcurl` and from the
  generated types.
- **Generated code inside `opsdesk-contracts`.** Keeps "one shared package" literally true,
  but every block, `agent-evals` included, would then install `grpcio` and `protobuf`.
- **Generate at install time.** Nothing generated in git, but `make install` and CI would
  need buf, and code review would never show what a proto change does to the stubs.

## Consequences

- `opsdesk-proto` is the second package other blocks may share; CLAUDE.md says so.
- The protobuf and gRPC runtimes are pinned at or above the generator versions in
  `buf.gen.yaml` (generated code checks this at import). Bump both together.
- CI runs `buf lint` and, once main has protos, `buf breaking` against main, so a
  renumbered or retyped field can't merge.
- The schema documents arguments, not results: a client learns a result's shape from τ²'s
  data models or the tool's docstring, not from the proto.
