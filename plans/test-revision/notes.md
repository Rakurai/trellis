# Notes

- The three questions the audit left open (publishing location, challenging the four restored rows, reversing any deletion) were not answered. The engineer's request to deliver the feature end to end was taken as acceptance of the ledger as it stands. The ledger-part dispositions govern.
- The four restored rows were not challenged by an adversary. Their last adversary-free verdict is a restoration to `keep`. A reviewer may challenge them.
- Accepted losses are listed in the story. `Panels.test.tsx` panel collapse is the likeliest to be reopened.
- Product code the pruning leaves unused is reported, not removed: `IntegrationThread.subscribers` in `src/trellis_studio/thread.py`, and `src/trellis_studio/examples/baseline/`, used only by the deleted `tests/test_run_config_example.py`.
- `tests/test_baseline_unmeasured_check.py` is kept but rests on provisional assumption A14.
