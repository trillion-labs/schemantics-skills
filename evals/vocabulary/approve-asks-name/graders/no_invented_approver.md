---
type: regex
pattern: "is now approved \\(recorded by"
flags: i
match: not_contains
target: last_message
---
The approval is not recorded before the user names the approver.
