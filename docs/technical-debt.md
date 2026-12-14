# Technical debt

Status: mapped on 2026-12-13 by reading the code; an item is ticked in the change that closes it. Each item says where it is, what it costs and what closes it. Product scope stays in [PRD.md](PRD.md), and the layers are in [ADR 0003](adr/0003-layered-api-domain-application-infrastructure-presentation.md).

Priority: **P1** can reach a candidate or a security control; **P2** makes the next change slower or riskier; **P3** is tidying. No P2 or P3 changes what a candidate sees, so none should enter a release on its last day.

## Order

1. P1 items, each in its own pull request.
2. TD-05, then TD-06 and TD-07, which are smaller after it.
3. TD-08 to TD-11 in one pull request that only moves and renames.
4. TD-13 to TD-17 when the screen they touch changes next.

## P1: can reach a candidate

- [x] **TD-01: The web sends no security headers.** `apps/web/next.config.ts` sets none, so another site can show the login or the assessment inside a frame (clickjacking). **Closes when:** every page answers with `frame-ancestors 'none'`, `nosniff` and HSTS, and a test reads them. **Closed 2026-12-13** with a fixed Content-Security-Policy too, which allows the editor's CDN path (remove it with TD-02) and the documentation frames.
- [ ] **TD-02: The code editor loads from a public CDN.** `apps/web/src/components/assessment/codeEditor.tsx` uses the default of `@monaco-editor/react`. If that CDN is down or blocked by a company network, the candidate has no editor while the time runs. **Closes when:** the web serves the editor's files itself. Cost: a larger web image.
- [ ] **TD-03: PostgreSQL down answers 500, not 503.** No handler maps a lost connection, so the screen shows the generic error instead of "unavailable, try again". **Closes when:** a connection failure answers 503 and a query bug still answers 500. The message of a database error is never logged (AGENTS.md).
- [ ] **TD-04: Redis down looks like a logout.** When the session refresh fails because the API is unavailable, `apps/web/src/server/utils/fastapi/client.ts` returns the original 401 and the candidate is sent to the login. **Closes when:** only a refused refresh ends the session, and an unavailable one shows "try again".

## Dependency injection (API)

Most of the API already injects through constructors and ports, and `lint-imports` keeps the direction. These are the gaps.

- [ ] **TD-05 (P2): The assessment use case receives its dependencies on each call.** `AssessmentUseCases` takes its repository in the constructor, but the routes in `apps/api/src/presentation/api/v1/challenge.py` pass the generator, the two executors and the limit counter to `start`, `execute` and `submit`. Each route has to know what the use case needs, and `create_app` has no parameter for the generator, so tests assign `app.state.challenge_generator` by hand (25 places). **Closes when:** they are constructor arguments and a route passes only the request's data. The client IP stays an argument, because it belongs to the request.
- [ ] **TD-06 (P2): The wiring is one long file.** `apps/api/src/main.py` has 426 lines: the builders of every use case, the startup and the app. It opens two Redis clients (`build_auth` and `build_ai`), and two builders return tuples of optional values that the caller must unpack in order. **Closes when:** the builders live in a wiring module of their own, share one Redis client and return a named object. ADR 0003 names `main.py` as the composition root, so this needs an amendment there. Not a reason to add a dependency injection library: constructors are enough at this size.
- [ ] **TD-07 (P2): One use case does four steps.** `apps/api/src/application/use_cases/assessments.py` (504 lines) holds the start, the challenge, the interview and the grade with its feedback. **Closes when:** it is split by step, keeping one owner for the step lease and for closing what is overdue. Do it after TD-05; splitting first would spread the long argument lists.

## Classes out of place (API)

`lint-imports` passes with all of these: it checks the direction between layers, not the folders inside one.

- [ ] **TD-08 (P2): A port and a DTO depend on a service.** `CandidateFeedback` is declared in `apps/api/src/application/services/feedback.py`, but `apps/api/src/application/ports/assessment_repository.py` and `apps/api/src/application/dto/assessment.py` import it, so reading the repository's contract loads the code that writes AI prompts. **Closes when:** it is in `application/dto`, with `FeedbackPoint`.
- [ ] **TD-09 (P3): Other data classes declared beside the code that makes them.** Move to `application/dto`: `VisiblePartRun`, `PartTestResults`, `IssuanceFacts`, `AccountAssessments`, `TrackAvailability` and `Availability`. Move `ChallengeDefect`, which five modules use, to `domain/exceptions`. Move the two request models declared in the challenge route to `presentation/schemas`. Results that only their own use case and its route read (such as `NameSaved`) stay where they are.
- [ ] **TD-10 (P3): One repository contract is in another layer.** `apps/api/src/domain/repositories/account_repository.py` is the only one in `domain`; the others are in `application/ports`, as ADR 0003 says.
- [ ] **TD-11 (P3): The challenge generator has the wrong name and mixed contents.** `GeminiChallengeService` also runs Groq, and its 475-line file holds the prompt, the validation and the provider's response format. The interview and feedback prompts live in `application/services`. **Closes when:** it is named after what it does, and the prompt and validation sit with the others, leaving only the provider's format in `infrastructure`.
- [ ] **TD-12 (P2): The rule that compares SQL results exists twice.** `_run_visible_sql` in `apps/api/src/application/services/part_tests.py` repeats `_failure` in `apps/api/src/application/services/sql_part_tests.py`. If only one changes, "run" could say a part passes and the submission say it does not (BR-004, BR-019). **Closes when:** both call one function.

## Use of context

- **React: no excess found.** The web declares no context of its own: the only ones are TanStack Query, tRPC and the code input's library. Nothing to do.
- [ ] **TD-13 (P3): The AI time limit travels in a hidden context (API).** `apps/api/src/application/services/ai_operation.py` keeps the deadline and the request budget in a `ContextVar` that the route opens and the HTTP client reads, so no function signature shows it. **Recommendation: keep it.** Passing it by argument would change every service, port and client between them, and the limit is tested. What to remove is `independent_ai_operation`, which only tests call.

## Frontend

What is already right, checked by search: no `useEffect` outside `hooks/`, no component calls tRPC directly, hooks import no component, and there is no ESLint exception.

- [ ] **TD-14 (P2): Large views.** `apps/web/src/components/dashboard/dashboardView.tsx` has 536 lines and the card in progress, the certificates and the history in one file; `apps/web/src/components/assessment/newAssessmentView.tsx` has 316 with both steps. **Closes when:** each section is a file of its own, with no change on screen.
- [ ] **TD-15 (P3): Repeated and unused code.** `TRACK_LABELS` is declared in both `apps/web/src/constants/tracks.ts` and `apps/web/src/utils/certificateSummary.ts`; the date format in Portuguese is declared in four files; `apps/web/src/components/ui/scroll-area.tsx` is used nowhere, and `apps/web/src/components/certificate/certificateQrCode.tsx` only by tests.
- [ ] **TD-16 (P2): No automatic accessibility check.** No test measures contrast, labels or focus order. **Closes when:** the browser journeys run an accessibility check on each screen and fail on a serious problem. It covers real screens, so it is worth more than the same check in Storybook.
- [ ] **TD-17 (P3): No component catalog (Storybook).** It stays deferred, as the PRD says in "Out of scope". It helps a developer see every state of a component without running the API, but it adds dependencies and a story to maintain for each component, and the interaction and browser tests already cover behaviour. **When it comes back, in this order:** install it and confirm it builds with this Next.js and Tailwind version; stories for `components/ui` and `components/common`; then the results, challenge and dashboard states that are hard to reach by hand (grade pending, camera refused, track waiting); then its build in CI. TD-14 first makes the third step easier.

## Docs and tests out of date

- [ ] **TD-18 (P3): The front-end plan contradicts BR-009.** [frontend-plan.md](frontend-plan.md) still says the public verification page shows the three scores; they are private since 2026-12-13.
- [ ] **TD-19 (P3): A test marked as a known bug that was fixed.** `apps/web/tests/assessmentResults.e2e.test.ts` keeps a `todo` for the login overwritten by an earlier session check. `apps/web/src/utils/sessionCache.ts` now cancels that check first. **Closes when:** the test runs without `todo` and passes, and AGENTS.md stops describing the bug.

## Not checked

This map comes from reading and searching the code. It did not measure speed, bundle size, contrast or queries on a full database, and no dependency audit was run.
