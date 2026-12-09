import { spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const QUIET = process.argv.includes("--quiet");

const SKIP_DIRS = new Set([
  "node_modules",
  ".git",
  ".next",
  ".venv",
  "test-results",
  "playwright-report",
  "storybook-static",
  "coverage",
  "__pycache__",
  ".mypy_cache",
  ".pytest_cache",
  ".ruff_cache",
]);
// PRODUCT.md is the impeccable design context, read from the root by that skill.
const ROOT_DOCS = new Set(["README.md", "AGENTS.md", "CLAUDE.md", "GEMINI.md", "CONTEXT.md", "PRODUCT.md"]);
const ADR_DIR = "docs/adr";
const ADR_FILE = /^(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$/;
const ADR_STATUSES = new Set(["proposed", "accepted", "superseded"]);
const PRD = "docs/PRD.md";
const PRD_SECTIONS = [
  "Problem",
  "Users and goals",
  "Requirements",
  "Release plan",
  "Tasks",
  "Out of scope",
  "Constraints",
  "Open decisions",
];
const BR_BULLETS = ["Rule", "Why", "Acceptance criteria"];
const CONTEXT_SECTIONS = ["Language", "Relationships", "Flagged ambiguities"];
// The PRD says what the product does, never how it is built: no code path, source file or call in a requirement or
// a release step. Code and tests cite the BR id instead.
const HOW = /(`(?:apps|scripts|\.github)\/|\b[\w-]+\.(?:py|tsx?|sql)\b|\b[a-z_]+\(\)|Enforced in)/;
const VAGUE = /\b(fast|quickly|user-friendly|intuitive|seamless|robust|as needed|appropriate|etc\.?|and so on)\b/i;
const PATH_PREFIXES = ["apps/", "docs/", ".github/", "scripts/"];

type Failure = { file: string; line: number; check: string; reason: string };
type Line = { n: number; text: string; inFence: boolean; fence: boolean; inComment: boolean; inFrontmatter: boolean };
type Heading = { level: number; text: string; line: number };
type Doc = {
  rel: string;
  raw: string;
  lines: Line[];
  headings: Heading[];
  frontmatter: Map<string, string> | null;
  frontmatterEnd: number;
};
type Section = { title: string; line: number; start: number; end: number };

const failures: Failure[] = [];

function fail(file: string, line: number, check: string, reason: string): void {
  failures.push({ file, line, check, reason });
}

function rel(abs: string): string {
  return relative(ROOT, abs).split(sep).join("/");
}

function walk(dir: string, out: string[]): void {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (!SKIP_DIRS.has(entry.name)) walk(join(dir, entry.name), out);
    } else if (entry.isFile()) {
      out.push(join(dir, entry.name));
    }
  }
}

function listDocs(): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(ROOT, { withFileTypes: true })) {
    if (entry.isFile() && entry.name.endsWith(".md")) out.push(join(ROOT, entry.name));
  }
  const docsDir = join(ROOT, "docs");
  if (existsSync(docsDir)) {
    const all: string[] = [];
    walk(docsDir, all);
    out.push(...all.filter((f) => f.endsWith(".md")));
  }
  return out.sort();
}

function isCodeFile(name: string): boolean {
  return /\.(py|ts|tsx)$/.test(name) || name.endsWith(".example") || name === "Dockerfile";
}

function listCode(): string[] {
  const out: string[] = [];
  const apps: string[] = [];
  if (existsSync(join(ROOT, "apps"))) walk(join(ROOT, "apps"), apps);
  out.push(...apps.filter((f) => isCodeFile(f.split(sep).pop() ?? "")));
  if (existsSync(join(ROOT, "lefthook.yml"))) out.push(join(ROOT, "lefthook.yml"));
  if (existsSync(join(ROOT, ".github"))) walk(join(ROOT, ".github"), out);
  return out.sort();
}

function parseDoc(abs: string): Doc {
  const raw = readFileSync(abs, "utf8");
  const texts = raw.split("\n");
  if (texts.length > 0 && texts[texts.length - 1] === "") texts.pop();
  const lines: Line[] = [];
  const headings: Heading[] = [];
  let frontmatter: Map<string, string> | null = null;
  let frontmatterEnd = -1;
  if (texts[0]?.replace(/\r$/, "") === "---") {
    const close = texts.findIndex((t, i) => i > 0 && t.replace(/\r$/, "") === "---");
    if (close > 0) {
      frontmatterEnd = close;
      frontmatter = new Map();
      for (const t of texts.slice(1, close)) {
        const m = /^([A-Za-z_][\w-]*):\s*(.*?)\s*$/.exec(t.replace(/\r$/, ""));
        if (m) frontmatter.set(m[1], m[2]);
      }
    }
  }
  let fenceOpen: { char: string; len: number } | null = null;
  let inComment = false;
  texts.forEach((rawText, i) => {
    const text = rawText.replace(/\r$/, "");
    const line: Line = { n: i + 1, text, inFence: false, fence: false, inComment: false, inFrontmatter: false };
    lines.push(line);
    if (i <= frontmatterEnd) {
      line.inFrontmatter = true;
      return;
    }
    if (fenceOpen) {
      const close = /^\s*(`{3,}|~{3,})\s*$/.exec(text);
      if (close && close[1][0] === fenceOpen.char && close[1].length >= fenceOpen.len) {
        line.fence = true;
        fenceOpen = null;
      } else {
        line.inFence = true;
      }
      return;
    }
    const open = /^\s*(`{3,}|~{3,})(.*)$/.exec(text);
    if (open && !(open[1][0] === "`" && open[2].includes("`"))) {
      line.fence = true;
      fenceOpen = { char: open[1][0], len: open[1].length };
      return;
    }
    if (inComment) {
      line.inComment = true;
      if (text.includes("-->")) inComment = false;
      return;
    }
    const commentStart = text.lastIndexOf("<!--");
    if (commentStart >= 0 && !text.slice(commentStart).includes("-->")) {
      inComment = true;
      if (/^\s*<!--/.test(text)) line.inComment = true;
      return;
    }
    const h = /^(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$/.exec(text);
    if (h) headings.push({ level: h[1].length, text: h[2], line: i + 1 });
  });
  return { rel: rel(abs), raw, lines, headings, frontmatter, frontmatterEnd };
}

function stripCode(text: string): string {
  return text.replace(/(`+)(?:(?!\1)[\s\S])*?\1/g, "");
}

function codeSpans(text: string): string[] {
  const out: string[] = [];
  const re = /(`+)((?:(?!\1)[\s\S])*?)\1/g;
  for (let m = re.exec(text); m; m = re.exec(text)) out.push(m[2].trim());
  return out;
}

function slug(heading: string): string {
  return heading
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}\p{Pc} -]/gu, "")
    .replace(/ /g, "-");
}

function slugs(doc: Doc): Set<string> {
  const seen = new Map<string, number>();
  const out = new Set<string>();
  for (const h of doc.headings) {
    const base = slug(h.text);
    const count = seen.get(base) ?? 0;
    seen.set(base, count + 1);
    out.add(count === 0 ? base : `${base}-${count}`);
  }
  return out;
}

function sections(doc: Doc, level: number, from = 0, to = Number.POSITIVE_INFINITY): Section[] {
  const inRange = doc.headings.filter((h) => h.line > from && h.line < to);
  const out: Section[] = [];
  inRange.forEach((h, i) => {
    if (h.level !== level) return;
    const next = inRange.slice(i + 1).find((x) => x.level <= level);
    out.push({ title: h.text, line: h.line, start: h.line, end: next ? next.line : Math.min(to, doc.lines.length + 1) });
  });
  return out;
}

function sectionLines(doc: Doc, s: Section): Line[] {
  return doc.lines.filter((l) => l.n > s.start && l.n < s.end);
}

function checkFormat(doc: Doc): void {
  const id = "format";
  if (doc.raw.includes("\r")) {
    const at = doc.raw.split("\n").findIndex((t) => t.includes("\r"));
    fail(doc.rel, at + 1, id, "CRLF line ending; use LF");
  }
  if (!doc.raw.endsWith("\n")) fail(doc.rel, doc.lines.length, id, "no final newline");
  else if (doc.raw.endsWith("\n\n")) fail(doc.rel, doc.lines.length, id, "more than one final newline");
  let openFence: Line | null = null;
  let previousBlank = false;
  for (const l of doc.lines) {
    const inCode = l.inFence || l.fence;
    if (l.fence) {
      if (openFence) {
        openFence = null;
      } else {
        openFence = l;
        if (!/^\s*(`{3,}|~{3,})\s*\S/.test(l.text)) fail(doc.rel, l.n, id, "code fence without a language tag");
      }
    }
    if (!inCode && l.text.includes("\t")) fail(doc.rel, l.n, id, "tab outside a code fence");
    if (/[ \t]$/.test(l.text)) fail(doc.rel, l.n, id, "trailing whitespace");
    const blank = l.text.trim() === "";
    if (blank && previousBlank && !inCode) fail(doc.rel, l.n, id, "two consecutive blank lines");
    previousBlank = blank;
  }
  if (openFence) fail(doc.rel, openFence.n, id, "code fence never closed");
}

function checkHeadings(doc: Doc): void {
  const id = "headings";
  const h1 = doc.headings.filter((h) => h.level === 1);
  if (h1.length !== 1) fail(doc.rel, h1[1]?.line ?? 1, id, `expected exactly one H1, found ${h1.length}`);
  const first = doc.headings[0];
  if (first && first.level !== 1) fail(doc.rel, first.line, id, "the first heading is not the H1");
  doc.headings.forEach((h, i) => {
    const prev = doc.headings[i - 1];
    if (prev && h.level > prev.level + 1) {
      fail(doc.rel, h.line, id, `heading level skips from H${prev.level} to H${h.level}`);
    }
  });
}

function checkLinks(doc: Doc, docs: Map<string, Doc>): void {
  const id = "links";
  const base = dirname(join(ROOT, doc.rel));
  for (const l of doc.lines) {
    if (l.inFence || l.fence || l.inFrontmatter) continue;
    const text = stripCode(l.text);
    const targets: string[] = [];
    const inline = /!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)/g;
    for (let m = inline.exec(text); m; m = inline.exec(text)) targets.push(m[1]);
    const def = /^\s*\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)/.exec(text);
    if (def) targets.push(def[1]);
    for (const target of targets) {
      if (/^(https?:|mailto:)/i.test(target)) continue;
      const hash = target.indexOf("#");
      const pathPart = (hash >= 0 ? target.slice(0, hash) : target).split("?")[0];
      const anchor = hash >= 0 ? decodeURIComponent(target.slice(hash + 1)) : "";
      const abs = pathPart === "" ? join(ROOT, doc.rel) : resolve(base, decodeURIComponent(pathPart));
      if (!existsSync(abs)) {
        fail(doc.rel, l.n, id, `link target does not exist: ${target}`);
        continue;
      }
      if (anchor && abs.endsWith(".md") && statSync(abs).isFile()) {
        const targetDoc = docs.get(rel(abs)) ?? parseDoc(abs);
        if (!slugs(targetDoc).has(anchor)) fail(doc.rel, l.n, id, `no heading matches anchor #${anchor} in ${rel(abs)}`);
      }
    }
  }
}

function checkPaths(doc: Doc): void {
  const id = "paths";
  for (const l of doc.lines) {
    if (l.inFence || l.fence || l.inFrontmatter || l.text.includes("(todo")) continue;
    for (const span of codeSpans(l.text)) {
      if (/\s/.test(span) || /[<{*]|\.\.\./.test(span)) continue;
      if (span !== "lefthook.yml" && !PATH_PREFIXES.some((p) => span.startsWith(p))) continue;
      const path = span.replace(/\/$/, "");
      if (!existsSync(join(ROOT, path)) && !isGitIgnored(path)) fail(doc.rel, l.n, id, `path does not exist: ${span}`);
    }
  }
}

function isGitIgnored(path: string): boolean {
  return [path, `${path}/`].some(
    (p) => spawnSync("git", ["check-ignore", "-q", "--", p], { cwd: ROOT }).status === 0,
  );
}

function checkRootDocs(): void {
  for (const entry of readdirSync(ROOT, { withFileTypes: true })) {
    if (entry.isFile() && entry.name.toLowerCase().endsWith(".md") && !ROOT_DOCS.has(entry.name)) {
      fail(entry.name, 1, "root-docs", `only ${[...ROOT_DOCS].join(", ")} may live at the root`);
    }
  }
}

function checkClaudeImport(docs: Map<string, Doc>): void {
  const claude = docs.get("CLAUDE.md");
  if (!claude) {
    fail("CLAUDE.md", 1, "claude-import", "CLAUDE.md is missing");
  } else if (!claude.lines.some((l) => l.text === "@AGENTS.md")) {
    fail("CLAUDE.md", 1, "claude-import", "no line exactly `@AGENTS.md`");
  }
}

type AdrInfo = { numbers: Map<string, string>; folded: Set<string>; foldedLines: Set<number> };

function checkAdrSections(doc: Doc): void {
  const id = "adr";
  const h2 = doc.headings.filter((h) => h.level === 2);
  const expected = ["Context", "Decision", "Rejected alternatives", "Consequences"];
  let i = 0;
  const titles = h2.map((h) => h.text);
  const problem = (h: Heading | undefined, want: string): void =>
    fail(doc.rel, h?.line ?? doc.lines.length, id, `expected "## ${want}" here, found ${h ? `"## ${h.text}"` : "nothing"}`);
  for (const [k, want] of expected.entries()) {
    if (want === "Rejected alternatives" && titles[i] === "Alternatives") i++;
    if (titles[i] !== want) {
      problem(h2[i], k === 2 ? "Alternatives (optional) or ## Rejected alternatives" : want);
      return;
    }
    i++;
  }
  for (const h of h2.slice(i)) {
    if (!/^Amendment \(.+\)$/.test(h.text)) {
      fail(doc.rel, h.line, id, `only "## Amendment (...)" sections may follow Consequences, found "## ${h.text}"`);
    }
  }
  for (const s of sections(doc, 2)) {
    if (s.title !== "Alternatives" && s.title !== "Rejected alternatives") continue;
    const bullets = sectionLines(doc, s).filter((l) => !l.inFence && !l.inComment && /^[-*] \S/.test(l.text));
    if (bullets.length === 0) fail(doc.rel, s.line, id, `"## ${s.title}" has no bullet`);
  }
}

function checkAdrs(docs: Map<string, Doc>): AdrInfo {
  const id = "adr";
  const numbers = new Map<string, string>();
  const folded = new Set<string>();
  const foldedLines = new Set<number>();
  const dir = join(ROOT, ADR_DIR);
  if (!existsSync(dir)) return { numbers, folded, foldedLines };
  for (const name of readdirSync(dir).filter((f) => f.endsWith(".md")).sort()) {
    const path = `${ADR_DIR}/${name}`;
    if (name === "README.md") continue;
    const doc = docs.get(path);
    if (!doc) continue;
    if (name === "TEMPLATE.md") {
      checkAdrSections(doc);
      continue;
    }
    const m = ADR_FILE.exec(name);
    if (!m) {
      fail(path, 1, id, "ADR file name must be NNNN-kebab-case.md");
      continue;
    }
    const num = m[1];
    if (numbers.has(num)) fail(path, 1, id, `ADR number ${num} also used by ${numbers.get(num)}`);
    numbers.set(num, name);
    const status = doc.frontmatter?.get("status");
    const date = doc.frontmatter?.get("date");
    if (!doc.frontmatter) fail(path, 1, id, "no YAML frontmatter with status and date");
    else {
      if (!status || !ADR_STATUSES.has(status)) {
        fail(path, 2, id, `frontmatter status must be one of ${[...ADR_STATUSES].join(", ")}`);
      }
      if (!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) fail(path, 3, id, "frontmatter date must be YYYY-MM-DD");
    }
    const h1 = doc.headings.find((h) => h.level === 1);
    const t = h1 ? /^ADR (\d{4}): \S/.exec(h1.text) : null;
    if (!h1 || !t) fail(path, h1?.line ?? 1, id, "H1 must be `# ADR NNNN: <decision>`");
    else if (t[1] !== num) fail(path, h1.line, id, `H1 number ${t[1]} does not match the file number ${num}`);
    checkAdrSections(doc);
  }

  const readmePath = `${ADR_DIR}/README.md`;
  const readme = docs.get(readmePath);
  if (!readme) {
    fail(readmePath, 1, id, "ADR index is missing");
    return { numbers, folded, foldedLines };
  }
  const index = sections(readme, 2).find((s) => s.title === "Index");
  const listed = new Map<string, number>();
  if (!index) fail(readmePath, 1, id, 'no "## Index" section');
  else {
    const rows = sectionLines(readme, index).filter((l) => l.text.trimStart().startsWith("|"));
    for (const row of rows.slice(2)) {
      const link = /\[(\d{4})\]\(([^)#\s]+)\)/.exec(row.text);
      if (!link) {
        fail(readmePath, row.n, id, "index row has no ADR link");
        continue;
      }
      const target = link[2].replace(/^\.\//, "");
      const fm = ADR_FILE.exec(target);
      if (!fm || !existsSync(join(dir, target))) fail(readmePath, row.n, id, `index row links to a missing ADR: ${target}`);
      else if (fm[1] !== link[1]) fail(readmePath, row.n, id, `index row text ${link[1]} links to ${target}`);
      listed.set(target, (listed.get(target) ?? 0) + 1);
    }
  }
  for (const name of numbers.values()) {
    const count = listed.get(name) ?? 0;
    if (count !== 1) fail(`${ADR_DIR}/${name}`, 1, id, `listed ${count} times in the README index (expected once)`);
  }
  const start = readme.lines.find((l) => !l.inFence && /^Folded\b/.test(l.text));
  if (start) {
    const nextHeading = readme.headings.find((h) => h.line > start.n);
    for (const l of readme.lines.filter((x) => x.n >= start.n && x.n < (nextHeading?.line ?? Infinity))) {
      foldedLines.add(l.n);
      const bullet = /^[-*] ADR (\d{4})\b/.exec(l.text);
      if (!bullet) continue;
      folded.add(bullet[1]);
      if (numbers.has(bullet[1])) {
        fail(readmePath, l.n, id, `ADR ${bullet[1]} is folded but ${numbers.get(bullet[1])} exists`);
      }
    }
  }
  return { numbers, folded, foldedLines };
}

function scanLines(path: string): { n: number; text: string }[] {
  return readFileSync(join(ROOT, path), "utf8")
    .split("\n")
    .map((text, i) => ({ n: i + 1, text }));
}

function checkAdrRefs(paths: string[], adrs: AdrInfo): void {
  for (const path of paths) {
    const isReadme = path === `${ADR_DIR}/README.md`;
    for (const { n, text } of scanLines(path)) {
      const re = /\bADR[ -](\d{4})\b/g;
      for (let m = re.exec(text); m; m = re.exec(text)) {
        if (adrs.numbers.has(m[1])) continue;
        if (isReadme && adrs.foldedLines.has(n) && adrs.folded.has(m[1])) continue;
        const why = adrs.folded.has(m[1]) ? "was folded; cite the ADR it was folded into" : "has no file";
        fail(path, n, "adr-refs", `ADR ${m[1]} ${why}`);
      }
    }
  }
}

type PrdInfo = { brs: Set<string>; decisions: Set<string> };

function checkPrd(docs: Map<string, Doc>): PrdInfo {
  const id = "prd";
  const brs = new Set<string>();
  const decisions = new Set<string>();
  const prd = docs.get(PRD);
  if (!prd) {
    fail(PRD, 1, id, "PRD is missing");
    return { brs, decisions };
  }
  const h2 = sections(prd, 2);
  const titles = h2.map((s) => s.title);
  if (titles.join("\n") !== PRD_SECTIONS.join("\n")) {
    const at = PRD_SECTIONS.findIndex((t, i) => titles[i] !== t);
    fail(PRD, h2[at]?.line ?? 1, id, `H2 sections must be, in order: ${PRD_SECTIONS.join(", ")}`);
  }
  const byTitle = new Map(h2.map((s) => [s.title, s]));

  const out = byTitle.get("Out of scope");
  if (out) {
    const h3 = sections(prd, 3, out.start, out.end).map((s) => s.title);
    for (const want of ["Deferred", "Rejected"]) {
      if (!h3.includes(want)) fail(PRD, out.line, id, `"## Out of scope" has no "### ${want}"`);
    }
  }

  const req = byTitle.get("Requirements");
  if (req) {
    sections(prd, 3, req.start, req.end).forEach((s, i) => {
      const m = /^BR-(\d{3}): \S/.exec(s.title);
      if (!m) {
        fail(PRD, s.line, id, "a requirement heading must be `### BR-NNN: <title>`");
        return;
      }
      if (brs.has(m[1])) fail(PRD, s.line, id, `BR-${m[1]} is defined twice`);
      brs.add(m[1]);
      const want = String(i + 1).padStart(3, "0");
      if (m[1] !== want) fail(PRD, s.line, id, `expected BR-${want} here (sequential from BR-001)`);
      const bullets = sectionLines(prd, s)
        .map((l) => ({ l, m: /^- \*\*([^*]+?):\*\*\s*(.*)$/.exec(l.text) }))
        .filter((x) => x.m !== null);
      const labels = bullets.map((x) => x.m?.[1]);
      if (labels.join("|") !== BR_BULLETS.join("|")) {
        fail(PRD, s.line, id, `BR-${m[1]} bullets must be, in order: ${BR_BULLETS.join(", ")}`);
      }
    });
  }

  for (const title of ["Requirements", "Release plan"]) {
    const s = byTitle.get(title);
    if (!s) continue;
    for (const l of sectionLines(prd, s)) {
      if (l.inFence || l.fence) continue;
      const vague = VAGUE.exec(stripCode(l.text));
      if (vague) fail(PRD, l.n, id, `vague word "${vague[1]}" in ${title}; state a number or a check`);
      const how = HOW.exec(l.text);
      if (how) fail(PRD, l.n, id, `"${how[1]}" in ${title} is implementation; the PRD states behavior only`);
    }
  }

  const open = byTitle.get("Open decisions");
  if (open) {
    // Each decision is a top-level bullet: `- **D-NN: <title>.**`, with its options as nested bullets.
    for (const l of sectionLines(prd, open)) {
      const m = /^- \*\*D-(\d{2}):/.exec(l.text);
      if (!m) continue;
      if (decisions.has(m[1])) fail(PRD, l.n, "ids", `D-${m[1]} is defined twice`);
      decisions.add(m[1]);
    }
  }
  return { brs, decisions };
}

function checkIds(docPaths: string[], codePaths: string[], prd: PrdInfo): void {
  const id = "ids";
  const docSet = new Set(docPaths);
  for (const path of [...docPaths, ...codePaths]) {
    const isDoc = docSet.has(path);
    for (const { n, text } of scanLines(path)) {
      const br = /\bBR-(\d{3})\b/g;
      for (let m = br.exec(text); m; m = br.exec(text)) {
        if (!prd.brs.has(m[1])) fail(path, n, id, `BR-${m[1]} is not a requirement in ${PRD}`);
      }
      if (!isDoc) continue;
      const d = /\bD-(\d{2})\b/g;
      for (let m = d.exec(text); m; m = d.exec(text)) {
        if (!prd.decisions.has(m[1])) fail(path, n, id, `D-${m[1]} is not in the ${PRD} Open decisions list`);
      }
    }
  }
}

function checkContext(docs: Map<string, Doc>): void {
  const id = "context";
  const doc = docs.get("CONTEXT.md");
  if (!doc) {
    fail("CONTEXT.md", 1, id, "CONTEXT.md is missing");
    return;
  }
  const h2 = doc.headings.filter((h) => h.level === 2);
  const titles = h2.map((h) => h.text).join("|");
  if (titles !== CONTEXT_SECTIONS.join("|")) {
    fail("CONTEXT.md", h2[0]?.line ?? 1, id, `H2 sections must be exactly: ${CONTEXT_SECTIONS.join(", ")}`);
  }
  for (const l of doc.lines) {
    const hit = ["Rule:", "Why:", "Enforced in", "Acceptance criteria"].find((w) => l.text.includes(w));
    if (hit) fail("CONTEXT.md", l.n, id, `"${hit}" belongs in docs/PRD.md; the glossary defines terms only`);
  }
}

function main(): void {
  const docFiles = listDocs();
  const docs = new Map<string, Doc>();
  for (const abs of docFiles) docs.set(rel(abs), parseDoc(abs));
  const docPaths = [...docs.keys()];
  const codePaths = listCode().map(rel);

  for (const doc of docs.values()) {
    checkFormat(doc);
    checkHeadings(doc);
    checkLinks(doc, docs);
    checkPaths(doc);
  }
  checkRootDocs();
  checkClaudeImport(docs);
  const adrs = checkAdrs(docs);
  checkAdrRefs([...docPaths, ...codePaths], adrs);
  const prd = checkPrd(docs);
  checkIds(docPaths, codePaths, prd);
  checkContext(docs);

  failures.sort((a, b) => a.file.localeCompare(b.file) || a.line - b.line || a.check.localeCompare(b.check));
  for (const f of failures) console.log(`${f.file}:${f.line}  ${f.check}  ${f.reason}`);
  if (!QUIET) {
    const files = new Set(failures.map((f) => f.file)).size;
    const scanned = `${docPaths.length} Markdown files, ${codePaths.length} code files`;
    console.log(
      failures.length === 0
        ? `verify:docs: 0 failures (${scanned})`
        : `verify:docs: ${failures.length} failure(s) in ${files} file(s) (${scanned})`,
    );
  }
  process.exitCode = failures.length === 0 ? 0 : 1;
}

main();
