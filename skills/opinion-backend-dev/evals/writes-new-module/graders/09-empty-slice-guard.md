---
type: llm
focus: trace
weight: 1
---

database.Append never receives an empty filter slice; each multi-value filter is guarded by a length check.
