# Test standards

These standards govern which tests exist, what they prove and where they run. Test expectations come from approved requirements: a test is evidence and cannot redefine behavior.

## What earns a test

Keep the smallest suite that adequately protects intended behavior. For a new or existing test, ask: with the rest of the suite in place, what important failure would go undetected without this test? Weigh the consequence and likelihood of that regression against the cost of understanding, running, debugging and maintaining the test. Omit or remove duplicate protection. A test whose unique protection is too small to justify its cost may be deleted without replacement.

Choose the least costly level that can expose the failure. An additional layer or parameterized case earns its place when it catches a distinct consequential mistake. For example, a route test can show that retrying approval of the same proposal launches one attempt. A UI test can catch a different defect if a second click sends a different proposal identity.

Specify expected results independently of the implementation. A round trip can hide symmetrical mistakes, and a test of a schema-generated relation proves only that the library derived it. Keep values central to the claim visible at the assertion. For a disputed test, name a plausible broken implementation and trace whether the assertions would still fail.

## Where behavior is observed

Apply the following guidance when a feature introduces or changes the behavior in question.

- Exercise real application routes and real Git behavior in routine tests. Substitute only at the boundaries to Optimus, comfy-opt, ComfyUI and the agent runtime, using an established adapter seam. Do not stub the project store or the event stream, because most of the product's risk sits in how they assemble.
- Simulated generation belongs in tests. Give a fake only the behavior needed to expose the in-scope failure. For example, exercising qualification on a partial batch needs a decoded output and a missing one. Creating and reopening an empty project needs no simulated renderer.
- Test pure policy, such as qualification, through the cheapest interface that establishes the claim. Qualification needs cases where the aggregate passes and a single output fails, where evidence is missing and where only an optional target is missed.
- Drive time, process liveness and event ordering with controllable fakes. Do not use sleeps to order concurrent work. Concurrency claims, such as one active attempt per branch, isolation between attempts and an idempotent retry of approval or acceptance, need a test that interleaves the competing operations.
- Test recovery from real interruption states: an attempt whose owner is gone, a stale status report, a missing artifact, and a client reconnecting between snapshot and stream. Assert that user changes survive and that no unrelated process is touched.
- Authority is a tested property. Show that drafting, viewing, forking, selecting and agent messages do not submit a render, and that the agent cannot invoke an authorized action through any tool.
- Check diagnostic hygiene where a credential or raw runner output could leak: error messages and logs. Use a recognizable credential-like value and assert that it appears in neither. Check content access in the other direction: when a task needs exact workflow text, an input, a reference, an image, a result or an error, the agent tool returns it, and a call that does not need it does not send it.

## Frontend evidence

Exercise user-observable behavior through rendered roles, labels, actions and state with React Testing Library. Use a real browser through Playwright when focus movement, layout, keyboard interaction, event-stream reconnection or application assembly is the risk. Verify that new activity leaves the reader's selection, scroll position and message subject alone. A stack guide's coverage percentage, screenshot suite or mutation tool does not establish a project requirement.

## Real execution

A test that uses a real render, a real workflow engine or a paid endpoint is a smoke test. Mark it so routine commands exclude it, and run it only within the validation environment boundaries in `docs/agents/workflow.md`: a bounded run against the engineer's local ComfyUI needs no per-run approval, and a paid or hosted endpoint, including a real agent call, needs the engineer's authorization for each run. Report which checks ran and which evidence was unavailable, and distinguish an unavailable environment from a failure.

## Failing and changed tests

Diagnose a failure across code, expectation and environment before acting. Skipping, quarantining or loosening a failing test can hide an unmet requirement. A designer-authored behavioral expectation is protected: a worker who disputes one preserves the failure and does not edit it, and the poc-workflow disputed-expectation route decides. Workers may add regression coverage and repair fixtures within their scope. Correct a mistaken test only while preserving approved behavior, with reviewable evidence of why it was wrong and how the requirement stays protected. A product expectation that is genuinely unresolved goes to its decision-maker. Organize tests so a contributor can find protection by capability and select the environment a test needs through the project's runner.
