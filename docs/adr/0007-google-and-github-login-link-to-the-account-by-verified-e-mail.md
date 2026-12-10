---
status: proposed
date: 2026-12-10
type: software
---

# ADR 0007: Google and GitHub login link to the account by verified e-mail, stored as two columns

## Context

BR-016 adds login with Google and GitHub to the e-mail and password account of BR-011 to BR-013, keeping one account per e-mail. Today `accounts` has a required `password_hash` and a unique e-mail (`apps/api/src/infrastructure/database/models.py`), and the session is the access and refresh token pair of ADR 0006.

The usual design for social login is a separate identities table, one row per provider account, and the OAuth `state` kept in Redis. Both cost more than this case needs. There are two providers, fixed. The app keeps no provider token, so an identity row would hold nothing but a provider name and an id. Keeping `state` in Redis would add one more place where an outage breaks login, on top of the refresh token.

Google is OpenID Connect: its ID token carries `sub` and `email_verified`. GitHub is plain OAuth 2: the id comes from `GET /user` and the verified e-mail from `GET /user/emails`. Google signs ID tokens with RS256. PyJWT needs the `cryptography` package for RS256, and `apps/api/requirements.txt` does not lock it.

## Decision

- Store each link as a nullable, unique column on `accounts`: `google_sub` (Google's `sub`, text) and `github_id` (GitHub's numeric user id, bigint). Never key a link on the provider's e-mail or GitHub login name, which can change. `password_hash` becomes nullable. A CHECK constraint (`ck_accounts_sign_in_method`) requires a password, a Google link or a GitHub link, so no account is left without a way to log in. Model in `apps/api/src/infrastructure/database/models.py`; the first accounts migration creates them.
- Resolve a provider login in this order. First, the account linked to that provider account. Next, the account with the same normalized e-mail: link it, and if its e-mail was never verified, mark it verified and clear its password, setting `password_changed_at`. Last, create a verified account with no password. A concurrent sign-up for the same e-mail retries the e-mail step once. Refuse a provider e-mail not marked verified; on GitHub, accept only the primary e-mail and only when verified. Refuse a link when the provider account already belongs to another account or the account already has a different link of that provider. A link is written only where the column is empty, so it never moves.
- Link GitHub automatically by verified e-mail, the same as Google. A provider account whose verified e-mail is the account's e-mail proves the same mailbox the e-mail code proves (BR-011).
- Run the authorization code flow with PKCE (S256), a random `state` and, for Google, a `nonce`. Keep the attempt in a signed cookie, not in Redis. It is an HS256 JWT with a key derived from `SECRET_KEY` under its own label, so it never shares a key with the access token, and it lasts 10 minutes. It holds the provider, `state`, the PKCE verifier, the `nonce` and the expiry. The cookie is `attest_oauth`, `__Secure-attest_oauth` in prod, HttpOnly, SameSite=Lax, path `/api/v1/auth`. The callback compares `state` in constant time and deletes the cookie whatever the outcome.
- Read Google's ID token from the token endpoint response without checking its signature, and check `iss`, `aud`, `exp` and `nonce`. The token arrives over TLS straight from Google to a client that authenticated with its secret, which OpenID Connect Core 3.1.3.7 accepts in place of the signature. Keep no Google or GitHub access token after reading the identity.
- Routes live in `apps/api/src/presentation/api/v1/`. `GET /auth/providers` lists the providers that are on. `GET /auth/{provider}/start` redirects to the provider. `GET /auth/{provider}/callback` always redirects: to the home page with a session, or to `/login?error=<code>`, including 503 when Redis is down. The redirect URI is `{PUBLIC_WEB_URL}/api/v1/auth/{provider}/callback`, on the web origin, so the session cookies stay first-party through the `/api/v1` proxy (ADR 0005).
- Settings live in `apps/api/src/config.py`: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` and `PUBLIC_WEB_URL`. Each provider is on only when both of its keys are set. Without them the provider is off and the API still boots. One key without the other refuses to boot, in any environment.
- The session is the one ADR 0006 opens for a password login. The refresh token stays in Redis, so a provider login fails closed with Redis down, as a password login does (BR-012).

## Alternatives

- **A separate identities table (`account_identities`: provider, subject, account id).** Adding a provider needs no schema change, and per-link data (link date, provider tokens) has a place to go. Switch when a third provider is added or a link needs data of its own. Switching costs one migration that copies the two columns into rows, and a change to the repository's lookups.

## Rejected alternatives

- **Link by the provider's e-mail even when the provider does not mark it verified.** It would cover more GitHub accounts with no verified e-mail. Ruled out because an unverified e-mail may belong to someone else, and linking on it hands that person's account to whoever typed the e-mail at the provider.
- **Ask for the account's password before linking an existing account.** It is the cautious default when the provider's e-mail is not trusted. Ruled out because an account created through the other provider has no password, so the step would lock it out. A verified provider e-mail already proves what the password step would prove.
- **Keep the OAuth attempt in Redis.** A server-side record can be consumed once, which is the common pattern. Ruled out because the signed cookie gives the same protection here: it is tied to the browser, expires in 10 minutes, and the provider's code is single-use and bound to the PKCE verifier. Redis would only add one more dependency to the login path.
- **Check Google's ID token signature against its JWKS.** It is the textbook check. Ruled out because it needs the `cryptography` package and a cached key set to check a token that came over TLS straight from Google's token endpoint. Switch only if the token ever arrives through the browser, which this flow never does.

## Consequences

- A third provider costs a migration and a new column, plus its client. The CHECK constraint must list it.
- Whoever controls the candidate's Google or GitHub account, or their e-mail at that provider, controls the attest.ai account. Password recovery already grants the same through the mailbox (BR-013), so linking adds no new trust.
- uvicorn's access log writes the callback's query, `code` and `state` included. The code is single-use, expires within minutes at the provider and is useless without the PKCE verifier in the cookie, so the log is accepted as is, under the same restricted access ADR 0004 asks for.
- Failures are loud. With a provider down or misconfigured, its login ends on the login page with an error while the other provider and e-mail and password keep working. With one key set and not the other, the API does not boot. With Redis down, every login answers 503 (BR-012).
- A quiet failure would be a provider changing what it returns, such as GitHub returning no verified primary e-mail. It shows up as refused logins with "provider e-mail not verified", never as a wrong link.
