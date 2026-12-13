# Front-end plan: pages, states, visual direction and copy

Status: proposal, 2026-12-08; revised 2026-12-09 (dark theme, review adjustments). Every page in the page map is built (status 2026-12-13); where a page was settled differently, the PRD wins. The clickable mockup of every page and state is [mockups/index.html](mockups/index.html), opened in a browser. Requirements live in [PRD.md](PRD.md) (BR-NNN, D-NN) and the vocabulary in [CONTEXT.md](../CONTEXT.md); when this file disagrees with the PRD, the PRD wins and this file is fixed. Design context for the impeccable skill is in [PRODUCT.md](../PRODUCT.md).

This file is self-contained on purpose: a person or an AI tool can read only this file and produce mockups or layout suggestions. The last section has a ready prompt for that.

## Product in one paragraph

attest.ai is evidence-based technical certification. A candidate creates an account, picks one track (only Data Engineer, SQL, is on in the PoC), gets a challenge the AI generated only for them, writes the solution in a code editor in the browser, submits it, and defends their own decisions in a short Socratic interview run by the AI (1 to 3 questions). The server, never the browser, computes the scores. At the end the candidate sees a report (technical competence, reasoning and Independence Score, each 0 to 100) with constructive feedback, and, if they passed, a certificate with a QR Code. A recruiter, without an account, opens the QR Code and sees a public verification page with the name, track, date, the 3 scores and whether the certificate is valid. Every screen is in pt-BR. Hackathon pitch: 2026-12-16.

## Decisions for the front end

Taken with the product owner on 2026-12-08. Items marked **(PRD update pending)** change or add to a requirement and must reach [PRD.md](PRD.md) in the same change that builds them.

- The logged-in `/` is the candidate dashboard: assessment in progress, history and certificates. The logged-out `/` is a public landing page with "Criar conta" and "Entrar".
- Sign-up asks for the full name, kept for the certificate (BR-009). **(PRD update pending: BR-011 and the account record have no name today.)**
- Sign-up has a consent line linking to a static privacy page, opened in a modal. (In the PRD since, as the privacy policy task, and built.)
- No hints, now or later. **(PRD update pending: CONTEXT "Hint", BR-007 and D-05.)**
- An "Executar" button is still open (D-05). The layout keeps a place for it; nothing depends on it.
- The candidate gets no result before the end: after "Enviar solução" comes the interview (BR-006), then the report with the score and the feedback (BR-007, BR-015).
- A 60-minute timer runs on the challenge, counted from the server's start time. (Settled in the PRD since: BR-017, which leaves the interview outside the time.)
- The candidate is told what the telemetry records before the challenge is generated (BR-005).
- AI assistants, web search and other tabs are not allowed; the only reference is the documentation the assessment provides (BR-005, decided 2026-12-09 and narrowed 2026-12-13, replacing the earlier "using AI is allowed"). The screen states the rule neutrally, without the words "cola" or "proibido"; how it is enforced is still open in the PRD.
- Interview answers come back whole, with a loading indicator; no streaming.
- Minimum to certify: BR-007 (final score of at least 70, with minimums for reasoning and for solved parts).
- A track already passed cannot be taken again. **(PRD update pending: BR-014 allows it today.)**
- AI Engineer and Full Stack show as "Em breve", disabled (D-01).
- Dark theme only, with no light theme and no toggle (decided 2026-12-09, replacing "light mode only"). Responsive: below 768 px the challenge becomes tabs (Enunciado, Tabelas, Editor) with a fixed submit bar, and the history table becomes a list.
- No formal accessibility target for now; Base UI's keyboard and ARIA behaviour and readable contrast are kept because they cost nothing.
- Route names stay as they are today, including `/results` (shown in the UI as "Relatório").
- Certificate translation later (D-08).

## Open points

- **The timer reaching zero.** Auto-submit what is in the editor, or end the assessment as abandoned (BR-014)? Needs a BR before that state is designed.
- **What the timer covers.** Assumed: the challenge and the interview.
- **The certificate's own page.** Decided after the certificate service works; for now it is a block inside the report. The download is the browser's print dialog ("Salvar como PDF") on the certificate sheet, `CertificateDocument` in `apps/web/src/components/certificate/`, whichever page shows it.
- **"Executar" (D-05)** and what an execution shows, if it exists.

The mockup shows two alternatives for each of these, as separate states. Settled in the PRD since: the 60 minutes cover only the challenge, counted from the moment it is shown (BR-017), and when the AI cannot grade, the assessment waits as pending and opening the result tries the grading again (BR-018). The mockup does not show these two yet. Settled differently since: a draft stays in the browser and is never graded (BR-020), so when the time ends without a submission the assessment ends as not passed (BR-017); "Executar" runs on the visible data and shows rows and visible tests (BR-019).

## Review of 2026-12-09

Accepted from the UI/UX review; the mockup already shows each one.

- Amber is never text on the page background: the timer under 10 min uses the warning surface, a clock icon and "menos de 10 min", and is announced once in a status region.
- Control borders reach 3:1 against the background; decorative borders stay subtle.
- Every score bar uses the same blue, with the number written beside it; lightness never encodes the score.
- Status is never colour alone: "Aprovado" and "Certificado válido" carry an icon, "Não aprovado" is neutral with its own icon, "Certificado não encontrado" has an icon and text.
- One primary action per screen. With an assessment in progress the dashboard hides "Iniciar avaliação" and "Retomar" is primary. In the abandon dialog "Continuar avaliação" is primary and focused; "Abandonar avaliação" is a red outline.
- The assessment header has no "Sair": a "Painel" link warns that the time keeps running, and logout lives in the account menu.
- A text stepper (Desafio, Entrevista, Relatório) sits in the assessment header.
- The SQL and the interview answer are kept as a draft in the browser, per assessment.
- After submitting, going back opens the interview, never an editable challenge.
- The interview says its questions are generated by AI from the candidate's code; the answer field has a visible label.
- Long waits show a spinner with a sentence, never a fake progress bar.
- "O que registramos" stays reachable in the challenge footer; no paste toast and no recording icon.

New states the plan did not have: submitted but the interview could not start (the solution **was** sent); answer saved but the next question failed; "Abandonada" and "Pendente" in the history; a link from the waiting period to the feedback; passed with the certificate still being issued; certificate removed, on the report; feedback shown as prose with no code block.

## Page map

### In the PoC

| Route | Who | What it shows |
|---|---|---|
| `/` (logged out) | Public | Landing: what attest.ai certifies, the 4 steps, the tracks, "Criar conta" and "Entrar" |
| `/` (logged in) | Candidate | Dashboard: assessment in progress, waiting period, history, certificates |
| `/signup` | Public | Full name, e-mail, password with its rules, consent line |
| `/verifyEmail`, `/login`, `/forgotPassword`, `/resetPassword` | Public | Already built; unchanged |
| `/privacy` | Public | Static privacy policy |
| `/assessment/new` | Candidate | Step 1: pick the track. Step 2: "Antes de começar" (timer, telemetry, rules), then "Gerar desafio" |
| `/assessment/[sessionId]` | Candidate (owner) | Challenge: statement, tables, SQL editor, "Enviar solução", timer |
| `/assessment/[sessionId]/interview` | Candidate (owner) | One question at a time, the quoted code, the answer field, timer |
| `/results/[sessionId]` | Candidate (owner) | Report: passed or not, scores, feedback in 4 parts, certificate block |
| `/verify/[certificateId]` | Recruiter, no account | Valid or not found, name, track, date, 3 scores |
| 404 and error | Everyone | Already built |

### Later

- Certificate page of its own (the printable sheet exists).
- Logged-in password change and account deletion.
- Translation of the verification page (D-08).
- AI Engineer and Full Stack tracks (D-01).
- Signature or blockchain anchoring (D-10).

### Flow

```text
/ (landing) -> /signup -> /verifyEmail -> / (dashboard)
  -> /assessment/new -> /assessment/[id] -> /assessment/[id]/interview -> /results/[id]
                                                      QR Code -> /verify/[hash]
```

`/` answers both: the session decides, and the session cookie is only the hint until it answers. Logging out on the dashboard shows the landing; `/login` keeps its own page, because a failed Google or GitHub login comes back to it (BR-016).

## Pages

Components come from shadcn/ui on Base UI (`base-nova` style). Already in the project: Button, Card, Field, Input, InputOTP, Label, Separator, Alert, Sonner. Marked ➕: to add with `pnpm dlx shadcn@latest add <name>`.

States shared by every logged-in page: loading the session (Skeleton ➕); 401 goes to `/login`; session check failing (503) shows "Não foi possível verificar sua sessão. Tente de novo em alguns minutos." with "Tentar de novo".

Shared header (logged in): `attest.ai` wordmark on the left; on assessment pages the track and the timer in the centre; account menu (DropdownMenu ➕) with the e-mail and "Sair" on the right.

### Landing (`/`, logged out)

Built. Mode: persuade, but sober. No invented numbers, customers or testimonials: none exist (see PRODUCT.md).

```text
+--------------------------------------------------------------------+
| attest.ai                                     [Entrar] [Criar conta]|
+--------------------------------------------------------------------+
|  Certificação técnica baseada em evidências.                        |
|  Resolva um desafio inédito, execute sua solução no servidor e      |
|  explique suas decisões numa entrevista conduzida por IA.           |
|  [Criar conta]   Já tem conta? Entrar                               |
|                        (beside it: an example query and the question |
|                         the interview asks about one of its lines)   |
+--------------------------------------------------------------------+
|  1 Escolha a trilha | 2 Resolva o desafio | 3 Explique | 4 Certificado|
+--------------------------------------------------------------------+
|  Trilhas: [Data Engineer]  [AI Engineer · Em breve]                 |
|           [Full Stack Engineer · Em breve]                          |
+--------------------------------------------------------------------+
|  Para recrutadores: confira um certificado pelo link ou QR Code.    |
+--------------------------------------------------------------------+
|  Política de privacidade                                            |
+--------------------------------------------------------------------+
```

States: none; it opens with the API down. Its footer links to `/privacy`. Components: Button, Badge.

### Dashboard (`/`, logged in)

```text
+--------------------------------------------------------------------+
| attest.ai                                         ana@... v [Sair]  |
+--------------------------------------------------------------------+
|  Olá, Ana                                     [Iniciar avaliação]   |
|  +--------------------------------------------------------------+  |
|  | Avaliação em andamento · Data Engineer      42:10 restantes  |  |
|  | [Retomar]  [Abandonar]                                       |  |
|  +--------------------------------------------------------------+  |
|  Certificados                                                       |
|  [Data Engineer · 08/12/2026 · Copiar link · Remover]              |
|  Histórico                                                          |
|  Trilha        | Data       | Situação      |                      |
|  Data Engineer | 08/12/2026 | Aprovado      | Ver relatório        |
+--------------------------------------------------------------------+
```

| State | Shows |
|---|---|
| Empty | Empty ➕: "Você ainda não fez nenhuma avaliação." + "Iniciar avaliação" |
| Loading | Skeletons for the cards and the table |
| Error | Alert with "Tentar de novo" |
| 503 | "O serviço está indisponível agora. Nada foi perdido: tente de novo em alguns minutos." |
| In progress | Highlighted card with track, time left, "Retomar" and "Abandonar" (AlertDialog ➕) |
| Pending after an AI failure (BR-006) | Same card: "A entrevista não pôde continuar. Retome quando quiser." |
| Waiting period (BR-014) | Badge: "Data Engineer reabre em 15/12" |
| Success | History table (Table ➕) and certificate cards |

### Sign-up (`/signup`)

Already built; adds a notice opening the privacy policy in a Dialog, covering both e-mail sign-up and Google or GitHub login. Collecting the candidate's name stays at certificate issue (`CertificatePanel`) until the PRD's name-screen task settles whether an earlier step asks for it. Existing states stay (validation, 429, 503).

### Privacy policy (`/privacy`)

Built. Mode: read (`max-w-180`, 720 px). Public, reads no session and calls no API: a summary table (cards on phones) followed by prose sections covering account data, assessment data and telemetry (BR-005), what is public on `/verify/[certificateId]` and what never is (BR-009), session cookies and local drafts (BR-012, BR-016, BR-020), the AI and execution services (ADR 0001, ADR 0002, ADR 0011), and candidate controls under LGPD. The same content renders inside the Dialog on `/signup`.

### Start an assessment (`/assessment/new`)

```text
Passo 1 de 2 · Escolha a trilha
+------------------+  +------------------+  +------------------+
| Data Engineer    |  | AI Engineer      |  | Full Stack       |
| Desafio em SQL   |  | Em breve         |  | Em breve         |
| ( ) selecionar   |  | (desabilitado)   |  | (desabilitado)   |
+------------------+  +------------------+  +------------------+
                                                   [Continuar]

Passo 2 de 2 · Antes de começar
- 60 minutos para o desafio e a entrevista.
- O que registramos e por quê (telemetria).
- Sem assistentes de IA, busca na web ou outras abas; só a documentação da prova (BR-005).
                                   [Voltar]  [Gerar desafio]
```

| State | Shows |
|---|---|
| Loading tracks | Skeleton |
| Track available | Selectable card |
| Track "Em breve" | Disabled card with Badge |
| Track already passed | Disabled: "Certificado obtido" |
| Track in waiting period | Disabled: "Reabre em DD/MM" |
| Assessment in progress (409, BR-014) | Alert naming it + "Retomar" |
| Generating | Pending button with Spinner ➕: "Gerando seu desafio. Isso leva alguns segundos." |
| 429 (BR-010) | "Você iniciou muitas avaliações na última hora. Tente de novo mais tarde." |
| 503 (AI down) | "Não conseguimos gerar o desafio agora. Nada foi iniciado. Tente de novo em alguns minutos." |
| Success | Goes to the challenge |

Components: RadioGroup ➕ (cards as radios), Card, Badge, Alert, Button, Spinner.

### Challenge (`/assessment/[sessionId]`)

Desktop layout: two resizable panes.

```text
+--------------------------------------------------------------------+
| attest.ai     Data Engineer · Desafio              [ 47:32 ]  Sair  |
+------------------------------+-------------------------------------+
| Enunciado                    | 1  -- Escreva sua consulta SQL aqui |
| Uma rede de lojas quer saber | 2  SELECT ...                       |
| quais clientes compraram...  | 3                                   |
|                              |                                     |
| Tabelas                      |                                     |
| [pedidos] [clientes] [itens] |                                     |
| coluna      | tipo           |                                     |
| id_pedido   | INTEGER        |                                     |
| id_cliente  | INTEGER        |                                     |
| Prévia (5 linhas)            |                                     |
+------------------------------+-------------------------------------+
|                         ([Executar] reservado, D-05) [Enviar solução]|
+--------------------------------------------------------------------+
```

| State | Shows |
|---|---|
| Loading | Skeletons in the statement and the editor (Monaco loads without blocking) |
| 404 | "Avaliação não encontrada." (also another account's assessment) |
| Already finished | Redirect to the report |
| Empty editor | Placeholder `-- Escreva sua consulta SQL aqui` |
| Confirm submit | AlertDialog ➕: "Enviar sua solução? Depois do envio você não pode alterá-la, e a entrevista começa em seguida." |
| Submitting | Pending button, read-only editor |
| 429 or 503 on submit | Alert; the solution was **not** sent and stays in the editor |
| Timer under 10 min | Timer badge turns warning colour |
| Timer at 0 | Open point |
| Success | Goes to the interview |

Components: Resizable ➕, Tabs ➕ (one tab per table), Table ➕, ScrollArea ➕, AlertDialog ➕, Badge, Kbd ➕ (if "Executar" exists), Monaco (`vs-dark` theme, background matched to the page).

### Interview (`/assessment/[sessionId]/interview`)

```text
+--------------------------------------------------------------------+
| attest.ai     Data Engineer · Entrevista           [ 21:05 ]  Sair  |
+--------------------------------------------------------------------+
|  Pergunta 2 de até 3                                                |
|  Sobre este trecho do seu código:                                   |
|  +--------------------------------------------------------------+  |
|  | ROW_NUMBER() OVER (PARTITION BY id_cliente ORDER BY data)    |  |
|  +--------------------------------------------------------------+  |
|  Por que ROW_NUMBER() e não RANK() nesta linha? O que mudaria      |
|  se dois pedidos tivessem a mesma data?                             |
|  +--------------------------------------------------------------+  |
|  | Sua resposta...                                              |  |
|  +--------------------------------------------------------------+  |
|  Explique com suas palavras.                         [Responder]   |
+--------------------------------------------------------------------+
```

| State | Shows |
|---|---|
| Loading a question | Skeleton: "Preparando a próxima pergunta..." |
| Question | Card with quoted code (mono), question, Textarea ➕ |
| Empty answer | "Responder" disabled |
| Sending | Pending button, read-only Textarea (no double send) |
| 503 (both AIs down, BR-006) | "Não foi possível continuar a entrevista agora. Seu progresso está salvo: tente de novo em alguns minutos ou volte pelo painel." |
| 429 | "Muitas tentativas. Aguarde um momento e tente de novo." |
| Done | "Entrevista concluída. Gerando seu relatório..." then redirect |

Components: Card, Textarea ➕, Progress ➕ or text, Alert, Button, Spinner.

Its procedures read and write the real API (`docs/assessment-api.md`, "What the BFF has today"): the
interview is `question`, `finished` (redirect to `/results/[sessionId]`, which asks for the report and the
feedback itself), `waiting` (the 503 state above; "Tentar de novo" calls `askQuestion`) or `not_submitted`
(back to the challenge). Built (`apps/web/src/app/assessment/[sessionId]/interview/`).

### Report (`/results/[sessionId]`)

```text
+--------------------------------------------------------------------+
|  Relatório · Data Engineer · 08/12/2026          [ Aprovado ]       |
|  Nota final 82                                                      |
|  Competência técnica  ██████████████████░░  88                     |
|  Raciocínio           ████████████████░░░░  80                     |
|  Independence Score   ███████████████░░░░░  76                     |
+--------------------------------------------------------------------+
|  O que você fez bem | O que deu errado | O que melhorar | O que estudar |
+--------------------------------------------------------------------+
|  Certificado emitido   [QR]  attest.ai/verify/9f2c...  [Copiar link]|
+--------------------------------------------------------------------+
```

| State | Shows |
|---|---|
| Generating | Spinner: "Estamos avaliando sua solução e suas respostas." |
| Pending (AI down) | "Seu relatório ainda não está pronto. Nenhum certificado foi emitido. Volte em alguns minutos." |
| 404 | Not found |
| Passed | "Aprovado" badge (success colour), scores, feedback, certificate block |
| Not passed | Neutral "Não aprovado" badge, the missing criterion, feedback, "Nova avaliação de Data Engineer disponível em DD/MM" |

Built (`apps/web/src/app/results/[sessionId]/`) on the assessment API contract (`docs/assessment-api.md`): generating, pending (AI down), not found, unavailable, interview still open, abandoned, and, until D-03 stores a pass, "O resultado final, aprovado ou não, ainda não foi definido." No final score is shown: the API returns none until D-03. Run in headless Chrome against FastAPI with scripted AI, PostgreSQL and Redis (`apps/api/tests/test_assessment_results_e2e.py`, opt-in): every state above except generating and abandoned, which only the view tests show. The feedback never shows the expected solution or corrected code (BR-015). Components: Card, Badge, Progress ➕, Separator, Button, and the QR Code drawn by the web server (`CertificateQrCode` in `apps/web/src/components/certificate/`: SVG built locally from `PUBLIC_ORIGIN` and the certificate hash; the API returns no QR image).

### Verification (`/verify/[certificateId]`)

Mobile first: it is opened from a QR Code.

```text
+------------------------------+
| attest.ai                    |
|  ✓ Certificado válido        |
|  Ana Souza                   |
|  Data Engineer               |
|  Emitido em 08/12/2026       |
|  Competência técnica    88   |
|  Raciocínio             80   |
|  Independence Score     76   |
|  Verificado pelo servidor do |
|  attest.ai; não foi alterado |
|  desde a emissão.            |
+------------------------------+
```

| State | Shows |
|---|---|
| Loading | Skeleton |
| Valid | Seal, name (serif), track, date, 3 scores |
| Malformed link (id not 64 lowercase hex) | Real 404 answered by `proxy.ts` before rendering: a fixed page, "Certificado não encontrado" (BR-009) |
| 404 (removed, unknown or tampered) | "Certificado não encontrado. Ele pode ter sido removido ou o link está incorreto." Whether this is a real 404 or a 200 with `noindex` is a proposed open decision in the PRD |
| 503 | "Não foi possível verificar agora. Tente de novo em alguns minutos." |

Never shows code, telemetry, the interview or the feedback (BR-009).

### Timer (shared)

A Badge in the assessment header, mono digits, counted from the start time the server returns, so it survives page changes and reloads. Neutral above 10 minutes, warning colour below, announced once at 10 and at 5 minutes.

## Visual direction

There is no brand yet. Concept: **a technical report** ("laudo"). The product sells evidence, so the interface reads like a trustworthy document, at night: a deep blue-black background, warm off-white text, one blue for every action, and a green kept only for "valid" and "passed". No AI-style gradients, glows or purple. The candidate flow is a calm tool; the landing page gets more space and larger type.

### Palette

| Role | Token | Hex | Use |
|---|---|---|---|
| Night | `--background` | `#0F1218` | Page background |
| Surface | `--card`, `--popover` | `#161B24` | Cards, dialogs, menus |
| Surface 2 | `--muted`, `--secondary` | `#1D2330` | Tabs, table heads, skeletons |
| Text | `--foreground` | `#E9E7E2` | Text, warm off-white |
| Muted text | `--muted-foreground` | `#9AA3B2` | Help text, captions |
| Line | `--border` | `#283040` | Decorative borders |
| Field | `--input` | `#5C677D` | Control borders (3:1) |
| Ink blue | `--primary` | `#3D5FC4` | Button background: the only action colour |
| Link | `--link`, `--ring` | `#93AEF7` | Links, focus ring, active text |
| Score | `--chart-1` | `#6B8BE8` | Every score bar |
| Seal green | `--success` | `#5CC49F` on `#10261E` | Only "Certificado válido" and "Aprovado" |
| Amber | `--warning` | `#F0B85A` on `#2B2210` | Timer under 10 min, waiting period |
| Red | `--destructive` | `#F2837A`; solid `#C2352E` | Errors, "Abandonar", "Remover" |

Measured contrast: text 15.2:1, muted text 6.8:1, links 8.6:1, white on the primary button 5.8:1, control border 3.3:1, success, warning and error text at least 6.8:1 on their surfaces. The mockup's "Referência visual" page computes them live.

Scores use one blue for every bar, never red/yellow/green and never a lighter blue for a lower score: a low score is not shown as a failure colour (telemetry and scores are context, not punishment; BR-005).

### Typography

- IBM Plex Sans for the interface.
- IBM Plex Mono for code, hashes and the timer.
- IBM Plex Serif only for the candidate's name on the report and the verification page.
- IBM Plex Sans Arabic for the Arabic-script letters of that name (Arabic, Persian, Urdu): Plex Serif has no Arabic. Self-hosted and limited to the Arabic blocks, so Latin text never changes.

All through `next/font/google`, except IBM Plex Sans Arabic (`next/font/local`, `apps/web/src/fonts/`). Scale (px): 12, 14 (UI), 16 (long text, feedback), 18, 20, 24, 30, 36 (landing titles).

### Spacing and shape

- 4 px base (Tailwind default); `gap-4` and `gap-6` inside blocks, `py-16` between landing sections.
- Radius 0.5rem: straighter, more document-like than the default.
- Max widths: auth 400 px, reading pages (privacy, report) 720 px, dashboard 1120 px, challenge full width.

### Tone

Direct, calm, second person ("você"). An error says what happened, that nothing was lost or issued, and what to do next. No exclamation marks, no surveillance words.

### Tailwind 4 tokens

Replaces `:root` in `apps/web/src/app/globals.css` with the one dark scheme; the `.dark` block goes away and the page sets `color-scheme: dark`.

```css
@theme inline {
  /* existing mappings stay */
  --color-link: var(--link);
  --color-success: var(--success);
  --color-success-foreground: var(--success-foreground);
  --color-success-muted: var(--success-muted);
  --color-warning: var(--warning);
  --color-warning-foreground: var(--warning-foreground);
  --color-warning-muted: var(--warning-muted);
  --font-sans: var(--font-plex-sans);
  --font-mono: var(--font-plex-mono);
  --font-serif: var(--font-plex-serif);
  --font-heading: var(--font-plex-sans);
}

:root {
  color-scheme: dark;
  --radius: 0.5rem;

  --background: #0f1218;
  --foreground: #e9e7e2;
  --card: #161b24;
  --card-foreground: var(--foreground);
  --popover: #161b24;
  --popover-foreground: var(--foreground);

  --primary: #3d5fc4;
  --primary-foreground: #ffffff;
  --secondary: #1d2330;
  --secondary-foreground: var(--foreground);
  --accent: #1d2330;
  --accent-foreground: #93aef7;

  --muted: #1d2330;
  --muted-foreground: #9aa3b2;
  --border: #283040;
  --input: #5c677d;
  --ring: #93aef7;
  --link: #93aef7;

  --destructive: #f2837a;
  --success: #5cc49f;
  --success-foreground: #0f1218;
  --success-muted: #10261e;
  --warning: #f0b85a;
  --warning-foreground: #f0b85a;
  --warning-muted: #2b2210;

  --chart-1: #6b8be8;
  --chart-2: #6b8be8;
  --chart-3: #6b8be8;
  --chart-4: #6b8be8;
  --chart-5: #6b8be8;
}
```

The primary blue is a button background only: as text on the page it reaches 3.2:1, so links use `--link`. A solid destructive button uses `#C2352E` with white text (5.5:1).

## Copy (pt-BR)

### Vocabulary

| CONTEXT term | On screen | Avoid |
|---|---|---|
| Candidate | você, candidato | usuário, aluno |
| Assessment | avaliação | prova, exame, teste, sessão, tentativa |
| Track | trilha | curso, área, módulo |
| Challenge | desafio | questão, exercício |
| Execution | execução, Executar | compilar, rodar |
| Submission | envio, Enviar solução | entrega |
| Telemetry | telemetria, "o que registramos" | anti-cola, monitoramento |
| Interview | entrevista | chat, prova oral, defesa |
| Report | relatório | resultado, boletim |
| Feedback | feedback | correção, gabarito |
| Abandon | abandonar | cancelar, desistir |
| Waiting period | período de espera | bloqueio, cooldown |
| Certificate | certificado | diploma, selo, badge |
| Verification page | página de verificação | validação |

### Strings

Landing:

- "Certificação técnica baseada em evidências."
- "Resolva um desafio inédito, execute sua solução no servidor e explique suas decisões numa entrevista conduzida por IA. O recrutador confere seu certificado por um link público."
- "1. Escolha uma trilha · 2. Resolva o desafio · 3. Explique suas decisões · 4. Receba o relatório e o certificado"
- "Para recrutadores: confira um certificado pelo link ou QR Code que o candidato compartilhou."

Dashboard:

- "Olá, {primeiro nome}"
- "Avaliação em andamento · Data Engineer · {mm:ss} restantes"
- Abandon dialog: "Abandonar a avaliação? Ela conta como não aprovada e a trilha Data Engineer só reabre em {N} dias. Nenhum certificado será emitido." Buttons "Abandonar avaliação" and "Continuar avaliação".
- Remove certificate dialog: "Remover este certificado? O link e o QR Code passam a mostrar \"Certificado não encontrado\". Isso não pode ser desfeito."

Before starting:

- "Você terá 60 minutos, contados a partir de agora, para resolver o desafio e responder à entrevista."
- "Enquanto você resolve, registramos quando você cola texto (e o trecho colado), quando troca de aba e o tempo gasto. Isso não reprova ninguém: serve para a entrevista perguntar sobre o que você colou."
- "Resolva sem assistentes de IA, sem busca na web e sem abrir outras abas. A única consulta permitida é a documentação que a própria prova oferecer. A entrevista vai perguntar sobre as decisões do seu código." (BR-005)
- Button "Gerar desafio".

Report:

- Passed: "Aprovado · Data Engineer", "Seu certificado foi emitido."
- Not passed: "Não aprovado desta vez.", "Faltou: {critério}."
- Feedback headings: "O que você fez bem", "O que deu errado", "O que melhorar", "O que estudar".
- Footer: "Este feedback não traz a solução esperada, para que o desafio continue justo para todos."

Verification:

- "Certificado válido", "Emitido por attest.ai em {data}".
- "Este certificado foi verificado pelo servidor do attest.ai e não foi alterado desde a emissão."

Generic:

- 429: "Muitas tentativas. Aguarde um momento e tente de novo."
- 503: "O serviço está indisponível agora. Nada foi perdido: tente de novo em alguns minutos."

## Sample data for mockups

Fictional, for mockups only; never ship it as real content.

- Candidate: Ana Souza, ana.souza@exemplo.com.
- Challenge: "Uma rede de lojas quer saber, para cada cliente, qual foi o primeiro pedido acima de R$ 500 em 2026." Tables `pedidos` (id_pedido, id_cliente, data, valor), `clientes` (id_cliente, nome, cidade), `itens` (id_pedido, produto, quantidade).
- Interview question: "Por que ROW_NUMBER() e não RANK() nesta linha? O que mudaria se dois pedidos tivessem a mesma data?"
- Scores: technical competence 88, reasoning 80, Independence Score 76, final 82, passed.
- Certificate hash (64 hex characters): `9f2c4e7a1b3d5f60718293a4b5c6d7e8f9012345678abcdef0123456789abcd`.

## Using this file with an AI

Paste this whole file into the tool (Claude on the web, v0, Lovable, Figma's AI or similar) with a prompt like:

```text
You are a senior product designer. Read the attached front-end plan for attest.ai.
Build a clickable HTML mockup (Tailwind CSS, no backend) of these pages: <list>.
Follow the plan exactly: pt-BR copy from the "Copy" section, the palette and tokens
from "Visual direction", the states listed for each page, and the sample data.
Do not invent metrics, customers, testimonials or features that are not in the plan.
Show each page's main state, plus one error state and one empty state, as tabs.
```

Image generators draw interface text badly; ask for HTML mockups and take screenshots instead.
