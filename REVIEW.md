# REVIEW.md

- Plant data integrity first: any path that can write a half-changed plant, change a uid, or alter a `*.dexpi-source.xml` is a blocker.
- Local server: any route reachable without the session cookie, or accepting a foreign Origin/Host, is a blocker.
- DEXPI export must validate before it is written; an unchanged round trip must be byte-equivalent (C14N).
- Engineer-facing strings: flag git vocabulary.
