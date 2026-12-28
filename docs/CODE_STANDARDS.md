# Coding standards

These standards govern engineering decisions in the Python backend and the TypeScript frontend. They do not settle product behavior, who may authorize an action or cross-process structure. Do not decide those inside an implementation choice; return a conflict to its decision owner. Claim mechanical enforcement only for a check whose scan scope and execution point have been verified.

"Prefer" marks a default that permits a local choice. Other wording marks a convention a reviewer should require, subject to the stated exceptions.

## Contracts and types

- Regenerate the TypeScript API types with the change that alters a Pydantic model. A hand-written copy drifts silently.
- Declare each product-owned closed vocabulary once, such as error kinds and reply states. Consumers import it and handle it exhaustively. Translate Optimus vocabulary at its adapter using the current caller contract.
- Validate HTTP bodies, Trellis's own stored data and agent tool arguments at the receiving boundary. Report malformed input to the caller. Trust those guarantees downstream. Read sibling replies and file paths as supplied under their contracts.
- Model absence and in-progress states as discriminated variants. Keep unavailable answers distinct from zero, false and empty text.
- Use `unknown` for undecoded values in TypeScript and narrow rather than assert. In Python, take `object` at foreign boundaries and narrow. Store and transmit instants as timezone-aware values.
- Use opaque Optimus identifiers for iterations, explorations and runs. Give conversations their own Trellis identifiers because branch names can be reused.
- Scope any type or lint suppression to the single line or dependency boundary that needs it and state why. Do not loosen a checker or suppress a module to get a change through.

## Failure, absence and cancellation

- Keep failure, absence and cancellation distinct in each owning module's vocabulary. Translate driver, process and transport failures where the caller can act on the domain outcome.
- Do not turn a failed read into an empty result, and do not swallow an error, log and continue. A fallback exists only where the product asks for one. For example, a store that cannot read a project must not present it as an empty project.
- Take project activity and outcomes from Optimus. For processes Trellis owns, derive liveness from the running process and limit recovery to those processes.
- Validate required process configuration at startup and name the missing or malformed setting. Keep seed data and placeholder successes out of ordinary behavior.
- Put retry and timeout policy with the operation that understands the dependency. A command that starts work must not start it twice, so a retry cannot launch a second run.

## Concurrency and state

- Give every task an owner that observes its completion, failure and cancellation. Release listeners, streams, subscriptions and timers on every exit, including client disconnect on the event stream.
- In asyncio, propagate `CancelledError`. Run blocking work off the event loop, including subprocess calls, media file I/O and blocking SDK calls.
- Serialize competing edits at their writer, including edits to the same draft. Optimus coordinates project operations. When a newer operation supersedes an older one, carry identity so a late reply cannot overwrite current state.
- Cancellation requests are asynchronous. Model Stopping as a state that persists until the outcome is known, and do not report completion on request.

## Persistence and HTTP

- Write durable files so that an interruption leaves either the old or the new content.
- Translate requests and responses at the route boundary and keep FastAPI request and exception types local to it. The command and event interface is an architecture decision, so changing its semantics is not an incidental edit.
- Contain Optimus behind an adapter that exposes Trellis's own types. Keep limitations visible as typed outcomes and raise missing capabilities with Optimus.

## Studio Agent and model integration

- Contain Claude Agent SDK message, tool and option types in the agent package. Expose only the outcomes callers need, including cancellation and interruption by Stop.
- Enforce project scope, file integrity and operator permissions at the operation boundary of the Studio Agent. Use the project’s existing identifiers to request specific records and media. If a response has a size limit, give the caller a way to read the rest.
- Treat prompts as product artifacts. Keep substantial prompt text with its owning module, render it with typed inputs, and derive requested output fields from the schema that validates the response.

## Frontend

- Decode network data once, at the generated client. Use the generated types directly where a query would only rename their fields, and add a query-side decoder only where it computes something the wire does not carry. Update request types and test fixtures together when a contract changes. Components keep pending, missing and failed as separate states.
- Reflect the actions Optimus offers on each branch, iteration and exploration. Use its stop availability for active work.
- Use Material UI's public components, props and theme tokens. Do not style library internals with deep selectors.
- Prefer TanStack Query for server state and local component state for transient state. Share state at the narrowest boundary that owns its lifetime. Reserve effects for synchronizing with external systems, and clean up what they start.
- Use semantic controls, accessible names for icon-only actions, keyboard operation and focus return for overlays and drawers. Convey status in words as well as color. Selection, scroll position and the subject of a draft message must not change when background activity arrives.

## Modules, comments and logging

- Prefer deep interfaces that absorb sequencing and domain complexity. If deleting a layer would remove all of its complexity, delete the layer. Look for an existing helper, type or constant that owns a meaning before adding another.
- Remove a superseded path in the same change unless a real consumer or approved requirement needs it.
- Introduce a substitution point where behavior varies or a boundary carries a guarantee: the sibling commands and the agent runtime. Wire external dependencies at the composition root. Do not swap globals or select behavior through dynamic imports.
- Before adopting a package, check the installed version exposes the API and what it adds to bundle size and maintenance. Use the project's lockfile and registry configuration.
- Log an operation’s start, failure and completion once at its owning boundary, with identifiers, outcome and duration. Include the actual cause from Optimus or the agent runtime in logs and operator messages, including useful stderr. Keep credentials out of both. Omit unrelated project payloads and prompts from logs and stack traces from operator messages.
- Keep a comment only when removing it would leave a competent reader with a materially wrong conclusion the code cannot correct, such as an invisible ordering guarantee. Omit signature inventories, banners, commented-out code, speculative TODOs and narration of edits. Prompt and display text is product content.
