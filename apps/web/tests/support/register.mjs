// Lets `node --test` run the app's TypeScript and TSX as written: transpiles with the project's own
// `typescript` (no type check; `pnpm typecheck` does that), resolves the `@/` alias to `src/`, and maps
// `server-only` to an empty module (outside Next it would throw on import). No bundler, no test framework.
import { readFileSync, statSync } from "node:fs";
import { registerHooks } from "node:module";
import { fileURLToPath } from "node:url";

import ts from "typescript";

const SRC = new URL("../../src/", import.meta.url);
const EXTENSIONS = ["", ".ts", ".tsx", "/index.ts", "/index.tsx"];
const EMPTY_MODULE = "data:text/javascript,export {};";

function isFile(url) {
  try {
    return statSync(fileURLToPath(url)).isFile();
  } catch {
    return false;
  }
}

function withExtension(base) {
  for (const extension of EXTENSIONS) {
    const candidate = new URL(base.href + extension);
    if (isFile(candidate)) return candidate.href;
  }
  return null;
}

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === "server-only") return { url: EMPTY_MODULE, shortCircuit: true };
    if (specifier.startsWith("@/")) {
      const url = withExtension(new URL(specifier.slice(2), SRC));
      if (url) return { url, shortCircuit: true };
    }
    if ((specifier.startsWith("./") || specifier.startsWith("../")) && context.parentURL?.startsWith("file:")) {
      const url = withExtension(new URL(specifier, context.parentURL));
      if (url) return { url, shortCircuit: true };
    }
    // `next/server` and other `next/*` entry points are CommonJS files with no `exports` map: bundlers and
    // TypeScript find them without an extension, Node's ESM resolver does not.
    if (specifier.startsWith("next/") && !specifier.endsWith(".js")) {
      try {
        return nextResolve(specifier, context);
      } catch {
        return nextResolve(`${specifier}.js`, context);
      }
    }
    return nextResolve(specifier, context);
  },
  load(url, context, nextLoad) {
    if (!/\.tsx?$/.test(url)) return nextLoad(url, context);
    const { outputText } = ts.transpileModule(readFileSync(fileURLToPath(url), "utf8"), {
      fileName: fileURLToPath(url),
      compilerOptions: {
        module: ts.ModuleKind.ESNext,
        target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.ReactJSX,
        sourceMap: false,
        inlineSourceMap: true,
      },
    });
    return { format: "module", source: outputText, shortCircuit: true };
  },
});
