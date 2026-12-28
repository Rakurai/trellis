# Test standards

These standards govern which tests exist, what they prove and where they run. Test expectations come from approved requirements: a test is evidence and cannot redefine behavior.

## What earns a test

Keep the smallest suite that adequately protects intended behavior. For a new or existing test, ask: with the rest of the suite in place, what important failure would go undetected without this test? Weigh the consequence and likelihood of that regression against the cost of understanding, running, debugging and maintaining the test. Omit or remove duplicate protection. A test whose unique protection is too small to justify its cost may be deleted without replacement. A test that pins behavior no requirement intends becomes an unintended specification and a bad example. When in doubt, prefer missing coverage to an extra test.

Choose the least costly level that can expose the failure. An additional layer or parameterized case earns its place when it catches a distinct consequential mistake.

Specify expected results independently of the implementation. A round trip can hide symmetrical mistakes, and a test of a schema-generated relation proves only that the library derived it. Keep values central to the claim visible at the assertion. For a disputed test, name a plausible broken implementation and trace whether the assertions would still fail.

## Where behavior is observed

Apply the following guidance when a feature introduces or changes the behavior in question.

- Exercise real application routes in routine tests. Substitute only at the configured Optimus command and the agent runtime. Do not stub the project store or the event stream.
- Simulated generation belongs in tests. Give a fake only the behavior needed to expose the in-scope failure. For example, exercising a missing image needs one available image and one missing file. Creating and reopening an empty project needs no simulated renderer.
- Test pure parsing and validation, such as decoding a conversation entry, through the cheapest interface that establishes the claim.
- Drive time, process liveness and event ordering with controllable fakes. Do not use sleeps to order concurrent work. Test competing operations by interleaving them, for example when Optimus becomes busy during submission.
- Test recovery from real interruption states, including reopening during active work, Optimus reporting stopped work, a missing image and a client reconnecting between snapshot and stream. Assert that user changes survive and that no unrelated process is touched.
- Authority is a tested property. Show that drafting, viewing, branching and agent messages do not start a run, and that the agent has no tool that submits.
- Exercise project reads with distinctive synthetic text and media. Compare the requested data with the original input and verify the selected project and iteration. Check that the useful error text reaches logs and the operator and that credentials stay out of both. Keep unrelated project payloads out of operational logs.

## Frontend evidence

Exercise user-observable behavior through rendered roles, labels, actions and state with React Testing Library. Use a real browser through Playwright when focus movement, layout, keyboard interaction, event-stream reconnection or application assembly is the risk. Verify that new activity leaves the reader's selection, scroll position and message subject alone. A stack guide's coverage percentage, screenshot suite or mutation tool does not establish a project requirement.

## Real execution

A test that uses a real render, a real workflow engine or a paid endpoint is a smoke test. Mark it so routine commands exclude it. Report which checks ran and which evidence was unavailable, and distinguish an unavailable environment from a failure.

## Failing and changed tests

Diagnose a failure across code, expectation and environment before acting. Skipping, quarantining or loosening a failing test can hide an unmet requirement. A designer-authored behavioral expectation is protected: a worker who disputes one preserves the failure and does not edit it, and the poc-workflow disputed-expectation route decides. Workers may add regression coverage and repair fixtures within their scope. Correct a mistaken test only while preserving approved behavior, with reviewable evidence of why it was wrong and how the requirement stays protected. A product expectation that is genuinely unresolved goes to its decision-maker. Organize tests so a contributor can find protection by capability and select the environment a test needs through the project's runner.
