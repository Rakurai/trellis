# Notes

- Open: how the current web card views map onto the contract's card kinds (`project_setup`, `change`, `adoption`). Settled in slice design.
- Open: the contract fixtures hold one record per kind; paging has only the shape in `history-cards.json`.

## Slice 2 (exploration cards, issue #358)

- Settled: slice 1's open point. `adoption`, `optimization_start` and `optimization_end` history entries are exploration cards titled by `optimization_id`. The contract gives one card per optimization, so a page that lists two entries for one ID shows the latest one, a repeat by identity and not a choice of best.
- Settled: an exploration opens through `GET /api/project/explorations/{optimization_id}`, one `clo show <optimization_id>` call with the ID and never `optimize/<id>`, so a gone branch needs nothing from Trellis. Members are listed in the document's order. A member that does not validate is an unreadable member and the others still show. A record without `start` or `members` is refused for that exploration alone.
- Settled: a completed try opens the same record detail as a change (`/records/{commit}`, three `clo show` calls). An abandoned try's stage, reason, diagnostic and lesson come from its member record, with no further call.
- Settled: PRD U6 follows its recommendation. The card of an `applied` exploration is collapsed to its goal and merged result on every branch. The others are expanded.
- Gap: Optimus's fixtures hold single records, and the contract has no assembled optimization record, no `finished_unapplied` candidates example and no `second_parent` example. `tests/fixtures/caller/optimization-record.json` is hand-assembled from the six exploration fixtures (README says how), and tests derive the unfinished, branch-gone and malformed variants from it.
- Carried to slice 3: "Branch from here" and "Integrate" on any record card, exploration cards included, still go through the trailer reader (`cards.one`) and refuse a commit it does not recognise. The menu shows on exploration cards; a try inside one has none.
