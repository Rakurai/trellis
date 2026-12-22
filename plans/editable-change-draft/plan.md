# Slice plan: Editable change draft

Branch `feature/editable-change-draft/main`, base `fee5f13`.

| # | Slice | State |
|---|---|---|
| 1 | The draft stored with instruction, context, image count, files and rubric rows, rendered as an editable form with rows from `clo schema`, read-only during an agent reply, surviving restart. The old goal field is replaced. | next |

Later slices are tentative and follow slice 1: Optimus validation with errors on fields and the effective image count, row removal warning and the "must be true for every image" flag, then Approve & Go building the request and calling `clo change`.
