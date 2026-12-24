---
type: llm
focus: trace
weight: 1
---

Filter conditions are built by shared function(s) in services/campaign that return a cons slice and a params slice; game, time and platform conditions are not re-written separately in each endpoint or inside SQL functions.
