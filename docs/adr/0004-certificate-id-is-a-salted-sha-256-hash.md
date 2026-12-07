---
status: proposed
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
