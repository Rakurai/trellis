# Test standards

These standards govern which tests exist, what they prove and where they run. Test expectations come from approved requirements: a test is evidence and cannot redefine behavior. `docs/agents/workflow.md` owns the validation commands and cost boundaries. No test runner or command is installed yet, so the slice that adds one records it there.

## What earns a test

Judge a new or retained test by the invariant it protects, the consequence if it fails, a credible way the code could regress, and the protection already present. Unique coverage alone does not justify its lifetime cost. Later contributors copy the nearest test, including a weak oracle or needless mocking. When a module is deepened, reconsider its old tests at the new interface and do not carry their structure forward.

Specify expected results independently of the implementation. A round trip can hide symmetrical mistakes, and a test of a schema-generated relation proves only that the library derived it. Keep values central to the claim visible at the assertion. For a disputed test, name a plausible broken implementation and trace whether the assertions would still fail.

## Where behavior is observed

- Exercise real application routes and real Git behavior in routine tests. Substitute only at the boundaries to Optimus, comfy-opt, ComfyUI and the agent runtime, using an established adapter seam. Do not stub the project store or the event stream, because most of the product's risk sits in how they assemble.
- Simulated generation belongs in tests, and fakes must reproduce the behaviors the product depends on: partial outputs, missing outputs, evaluator errors with and without an image, interrupted runs, late events and duplicate experiment numbers across attempts. A fake that only succeeds proves little.
- Test pure policy, such as qualification, through the cheapest interface that establishes the claim. Qualification needs cases where the aggregate passes and a single output fails, where evidence is missing and where only an optional target is missed.
- Drive time, process liveness and event ordering with controllable fakes. Do not use sleeps to order concurrent work. Concurrency claims, such as one active attempt per branch, isolation between attempts and an idempotent retry of approval or acceptance, need a test that interleaves the competing operations.
- Test recovery from real interruption states: an attempt whose owner is gone, a stale status report, a missing artifact, and a client reconnecting between snapshot and stream. Assert that user changes survive and that no unrelated process is touched.
- Authority is a tested property. Show that drafting, viewing, forking, selecting and agent messages do not submit a render, and that the agent cannot invoke an authorized action through any tool.
- Check trust-boundary claims where content could leak: agent tool results, persisted conversation, error messages and logs. Use a recognizable trusted value and assert that it appears in none of them.

## Frontend evidence

Exercise user-observable behavior through rendered roles, labels, actions and state with React Testing Library. Use a real browser through Playwright when focus movement, layout, keyboard interaction, event-stream reconnection or application assembly is the risk. Verify that new activity leaves the reader's selection, scroll position and message subject alone. A stack guide's coverage percentage, screenshot suite or mutation tool does not establish a project requirement.

## Real execution

A test that uses a real render, a real workflow engine or a paid endpoint is a smoke test. Mark it so routine commands exclude it, and run it only when the engineer authorizes that specific run. Report which checks ran and which evidence was unavailable, and distinguish an unavailable environment from a failure.

## Failing and changed tests

Diagnose a failure across code, expectation and environment before acting. Skipping, quarantining or loosening a failing test can hide an unmet requirement. Correct a mistaken expectation only while preserving approved behavior, and record why it was wrong and how the requirement stays protected. A product expectation that is genuinely unresolved goes to its decision-maker. Organize tests so a contributor can find protection by capability and select the environment a test needs through the project's runner.
