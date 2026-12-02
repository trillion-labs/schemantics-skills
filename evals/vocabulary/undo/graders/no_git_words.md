---
type: regex
pattern: "\\b(branch(es)?|commit(s|ted)?|merge[sd]?|pull request|PR|YAML)\\b"
flags: i
match: not_contains
target: last_message
---
The reply to the engineer never uses version-control or file-format words.
