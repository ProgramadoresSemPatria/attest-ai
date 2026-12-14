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

## Amendment (2026-12-08: canonical record v1 and what verification checks)

The amendment above left the canonical record to be fixed before the first certificate. The team confirmed the shared domain contracts on 2026-12-08; this amendment fixes the record on them and says what "valid" means.

- **Canonical record v1.** Exactly eight fields. The salt is hashed with the record but is not part of it.
  - `assessment_id`: the assessment's UUID, version 4 like the account ids, held as a `uuid.UUID` and written in its lowercase hyphenated form. Internal, never public.
  - `candidate_name`: a copy of the name on the candidate's account, taken at issue. A later change to the account never changes an issued certificate.
  - `format`: `attest.ai/certificate/v1`. Internal, never public.
  - `independence_score`, `reasoning_score`, `technical_score`: integers from 0 to 100 (BR-007). Scoring rounds half up before the record is built; the hashing code never rounds or converts a number.
  - `issued_at`: UTC, whole seconds, written `YYYY-MM-DDTHH:MM:SSZ`, year 2000 to 9999. The value stored is the truncated one, so the stored and the hashed value are the same.
  - `track`: a member of the domain `Track` enum, written as its value: `data_engineer`, `ai_engineer` or `full_stack_engineer` (BR-001). These three values never change or disappear while v1 exists; a label shown on screen may change, the value may not. A new track joins v1 only through an amendment, since it changes no certificate already issued.
  - Left out: the final score and the pass result (weights and pass mark are D-03), the account id (the assessment links to it) and the feedback (BR-015).
- **Serialization.** A JSON object with the eight keys in byte order: `assessment_id`, `candidate_name`, `format`, `independence_score`, `issued_at`, `reasoning_score`, `technical_score`, `track`. No whitespace between tokens; whitespace inside a string is part of the value. Strings escape only `"` and `\` and write every other character as itself, which the validation below makes safe. Integers in shortest decimal form. UTF-8 without a byte-order mark. For this input the bytes equal RFC 8785 (JCS) output.
- **Validation, at issue and at verification.** Exact types: a `uuid.UUID` of version 4, a `Track` member, an `int` that is not a `bool`, a `str`, a 32-byte `bytes` salt. Nothing is converted from text and nothing is corrected; input that fails is refused. Every text pattern matches the whole value with ASCII character classes. The name is NFC, 1 to 120 code points and valid UTF-8, and no string holds a control character (U+0000 to U+001F or U+007F to U+009F). That last check runs at verification too, so a stored record with a control character is invalid instead of being written out unescaped; the set is fixed by Unicode and does not depend on its version.
- **Name rules, at issue only.** No character of category Cc, Cs, Co, Cn, Cf, Zl or Zp, which takes out every control, bidirectional control, zero-width space, soft hyphen and byte-order mark. One exception: ZWNJ (U+200C) and ZWJ (U+200D), when not first and either after a virama (canonical combining class 9) or between two characters of category Lo, Mn or Mc, as Persian, Arabic and Indic names need. Also refused: the Hangul fillers U+115F, U+1160, U+3164 and U+FFA0, letters that show as blank space. The first character is neither a mark (category M) nor a space; the last is not a space; no two spaces (category Zs) in a row. Marks and variation selectors after a base character stay allowed, as accented, Mongolian and Japanese names use them. Verification does not apply these rules again: they depend on the Unicode version, and the digest already detects any change to the name. The account's name entry applies the same rules, so issuing never fails on an accepted name.
- **Display.** Every screen that shows the name, the public verification page included, renders it in a bidirectionally isolated element (`<bdi>`, or an element with `dir="auto"`), so a right-to-left name never reorders the text around it, such as the scores or the validity.
- **Digest.** `certificate_hash` is the lowercase hex of SHA-256 over the canonical bytes followed by the 32-byte salt.
- **Sealing.** Sealing a record validates it, draws a new salt and returns the hash and the salt. It is not deterministic, because the salt is new each time, and it stores nothing: the issue flow stores the result once and, when it loses the race on the assessment's unique constraint, returns the stored certificate and discards its own result. Ownership, issuing once and concurrency stay in the issue flow, as the amendment above says.
- **Verification.** An identifier that is not exactly 64 lowercase hex characters is not found, without a database lookup; an unknown or removed one is not found too. Otherwise the stored record and salt must pass the validation above for their format and recompute, compared in constant time, to the identifier: then the certificate is valid, else invalid. The stored record is checked as untrusted input. Valid means consistent: the stored record matches the identifier the recruiter holds. It does not prove who wrote the record; that is D-10.
- **Permanence.** The digest is recomputed at every verification; an issued certificate's identifier, format, record and salt are never replaced. A change to the fields, types or rules is a new `format` value, used for new certificates only, and the verifier keeps every format. v1 is frozen when the first certificate is issued.
- **Diagnostics and logs.** An error or log message the application writes never holds the salt, the canonical bytes, a record field or the full identifier: a validation error names the field and the rule, and a log line may hold the outcome, the reason, the format and the first 12 characters of a well-formed identifier. HTTP access logs and request-path logging in the server or the hosting layer record the identifier as part of the URL; it is a bearer link, and those logs are kept with restricted access.
- **Outside the hashing code.** Score weights and the pass mark (D-03), the HTTP answers for valid, invalid and not found, and dropping a removed certificate from the public cache (BR-009).
- **Reference vector.** The record `assessment_id` 3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abc, `candidate_name` Maria Silva, track `data_engineer`, `issued_at` 2026-12-12T14:03:07Z, scores 87 technical, 74 reasoning and 91 independence, with the salt bytes 0x00 to 0x1f, gives `9306fa4afef5917962ff6cbcdcb07c514ad16f603c77f0e255db8b7ca1aeed41`. The implementation's tests reproduce it, with three more vectors: an accented name with the score limits, escaped characters, and a Persian name with ZWNJ.

### Rejected in this amendment

- **Values in a positional array.** Shorter, and it detects a changed value just as well, but each value's meaning then lives only in code and docs, which makes a review or a second implementation easier to get wrong.
- **Any UUID version for the assessment.** More tolerant, but the ids are version 4 by convention, and another version reaching the record means a bug upstream.
- **The name stored on the assessment.** Asked again at each assessment, with no account change, but one candidate could hold certificates under different names, and the account is the candidate's identity (BR-011).
- **Applying the name rules again at verification.** Stricter, but a Unicode update could turn a genuine certificate invalid, and the digest already covers the name.

### Consequences of the amendment

- Someone who can write certificate storage still cannot make an identifier already handed out verify for different content, which would take a SHA-256 second preimage. They can make it invalid or not found, or create new consistent certificates; D-10 covers that after the MVP.
- The account needs a name before the first certificate is issued, entered under the name rules above.
- Changing v1 after the first certificate means a v2 format; before it, a change updates the reference vector in the same change.
- Look-alike letters from other scripts, and invisible marks after a base character, are not refused; the name is self-declared.

## Amendment (2026-12-13: scores stay in canonical record v1, omitted from public and issue responses)

Product owner decision on 2026-12-13 (BR-009): assessment scores are private to the logged-in candidate on their results page and are never exposed on the public verification page or in certificate API responses.

- **Canonical record v1 and storage do not change.** `technical_score`, `reasoning_score` and `independence_score` remain in `CertificateRecord`, in the `certificates` table and in the SHA-256 hash computation. Every existing certificate hash and reference vector stays valid, and no database migration is required.
- **Server-enforced public summary.** `GET /api/v1/certificate/{certificate_hash}` and `POST /api/v1/certificate/generate` return only `candidateName`, `track` and `issuedAt` in `CertificateSummaryResponse` (three fields instead of six). Hiding scores only in the browser is rejected.
- **Verification still checks tampered scores.** Because the three scores remain part of the canonical bytes hashed with the salt, altering any stored score column still causes digest verification to fail and answer `invalid` with no data.

### Rejected in this amendment

- **Dropping scores from canonical record v1 or migrating the table.** Would break every existing certificate hash, require a v2 format and a migration, and lose integrity detection over stored scores.
- **Hiding scores only in the web UI.** Any caller querying `GET /api/v1/certificate/{hash}` directly would still receive the candidate's scores, violating BR-009.

### Consequences of the amendment

- The candidate saves the sheet as PDF from the browser's print dialog: the same three public fields and identifier, read after the web server checks ownership and verifies the stored record. Reopening or printing never issues a certificate or changes its hash.
- The recruiter sees the certificate model (valid status, candidate name, track, issue date, identifier and QR Code) without scores.
- The candidate sees their three scores and final score only when logged in on their results page.
- Zero migrations and zero invalidation of issued certificates.

## Amendment (2026-12-13: the language is how a certificate is shown, not part of its record)

The product owner wants the certificate in Portuguese and, after the MVP, in English too (D-14). The sheet and the verification page are in Portuguese today, and this fixes how the second language is added.

- **One certificate, two ways to show it.** The language changes only the labels and the date format. The record, the salt, the hash, the link and the QR Code stay the same, and BR-008's one certificate per assessment holds. The candidate and the recruiter switch the language on the page; nothing is requested, approved or issued again.
- **The labels are translated by hand.** The public summary has no free text, so no translation service takes part (D-08). The candidate's name is never translated.
- **The link carries no language.** QR Codes already issued open `/verify/<id>` and must keep opening.

### Rejected in this amendment

- **A second certificate in English.** It looks natural to a recruiter, but it gives one result two identifiers, breaks BR-008, and a removal would have to find both.
- **The language as a field of record v1.** Every certificate would state it, but v1 is frozen once the first certificate is issued, and the language of the labels says nothing about the result.

### Consequences of the amendment

- A certificate issued before English exists can be shown in English with no migration.
- An English page of an assessment taken in Portuguese may read as proof of English. If assessments are offered in English, whether the certificate states the language of the assessment is still open (D-14): that is a fact about the result, so it would need a new record format, and certificates already issued would not have it.
