---
status: accepted
date: 2026-12-07
type: software
---

# ADR 0004: The certificate is identified by a salted SHA-256 hash of its record

## Context

The recruiter checks a certificate through a public link or QR Code (BR-008, BR-009). The identifier in that link must not be guessable (or someone lists every certificate), must be unique, and must let us detect a record changed after issue.

The obvious option, SHA-256 of the content alone (name, track, date, scores), is guessable: with a name and a date anyone can recompute the hash and find other people's certificates.

## Decision

- On issue, the server builds the canonical certificate record (fixed fields in a fixed order) and draws a 32-byte random salt from a cryptographic generator.
- The certificate hash is SHA-256 of canonical record + salt, in hex; it is the public id used in the link and the QR Code.
- On verification, the server looks the hash up, recomputes it from the stored record and shows "valid" only if it matches.
- Lives in `apps/api/src/infrastructure/cryptography/`; the hash column has a unique constraint in the database.

## Alternatives

- **Digital signature (Ed25519) of the record.** Verifiable outside the site and protects against someone with write access to the database. Switch when a certificate must be valid without the site online or against insider changes; cost: private key management and one new field per certificate.

## Rejected alternatives

- **Sequential id or UUID.** Simple, but a sequential id is enumerable and neither detects a changed record.
- **SHA-256 without salt.** Detects changes, but is guessable from the candidate's public data.

## Consequences

- The hash proves integrity against accidental changes or changes by someone without database access. Someone with write access can change the record and the salt and recompute the hash: a quiet failure in that case. Acceptable for the PoC; the digital signature above fixes it.
- The link carries 64 hex characters; the QR Code is slightly denser.
- Removing a certificate (BR-009) makes the link answer 404, including QR Codes already printed.

## Amendment (2026-12-08: accepted, salt per certificate, authenticity layer after the MVP)

Accepted by the team for the MVP, as decided above.

- **The salt is per certificate,** drawn at issue and stored with the record. There is no global hash salt in the environment; AGENTS.md listed one by mistake and no longer does. A global secret would let whoever leaks it recompute every hash, and adds nothing the per-certificate salt does not.
- **The certificate belongs to the account that took the assessment:** the certificate row references the assessment, which references the account. Only that account can request it; the account comes from the login session, never from the request, and another account's assessment answers 404.
- **Issued once, stored, never regenerated:** the certificate is written to the database once, at issue. A second request for the same assessment returns that stored certificate (same hash, same salt); nothing is recomputed into a new one. A unique constraint on the assessment in the certificates table backs it, so two requests at the same moment still produce one row.
- **An authenticity layer comes only after the MVP flow works end to end:** an Ed25519 signature, anchoring the hash on a public blockchain, or both. It is open decision D-10 in the PRD. Until then the pitch claims integrity checked by the site, not proof that survives an insider or the site going offline.

### Rejected in this amendment

- **Blockchain in the MVP.** Tempting as the strongest public proof, but it needs a new tool or a wallet and fees, and Bitcoin confirmation takes hours, all inside the 2026-12-13 deadline, before the flow it would protect exists.

### Consequences of the amendment

- The canonical record (field order, encoding, date format, number precision, a version field) must be fixed before the first certificate is issued: changing it later invalidates every hash already issued.
- Removing the salt from the environment leaves one secret fewer to configure.
