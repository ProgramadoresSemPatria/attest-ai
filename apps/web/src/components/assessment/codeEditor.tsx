"use client";

import type { OnMount } from "@monaco-editor/react";
import dynamic from "next/dynamic";

import { Skeleton } from "@/components/ui/skeleton";

// Monaco is heavy and only works in the browser: load it on its own, after the page, never on the server.
const Editor = dynamic(() => import("@monaco-editor/react"), {
  ssr: false,
  loading: () => <Skeleton className="size-full rounded-none" />,
});

const THEME = "attest-dark";

// monaco-editor 0.58's own types do not resolve (its index imports a file the package does not ship), so the
// object Monaco hands to these callbacks is typed here, with only the members they use.
type MonacoApi = {
  editor: {
    defineTheme: (
      name: string,
      theme: { base: "vs-dark"; inherit: boolean; rules: []; colors: Record<string, string> },
    ) => void;
    remeasureFonts: () => void;
  };
};

// The page's own colours (globals.css), so the editor reads as part of the page and not a box inside it.
function defineTheme(monaco: MonacoApi) {
  monaco.editor.defineTheme(THEME, {
    base: "vs-dark",
    inherit: true,
    rules: [],
    colors: {
      "editor.background": "#0f1218",
      "editor.lineHighlightBackground": "#161b24",
      "editorLineNumber.foreground": "#5c677d",
      "editorLineNumber.activeForeground": "#9aa3b2",
    },
  });
}

// Monaco measures the font once, when it starts: switch to Plex Mono, then measure again once it has loaded.
function applyMonoFont(editor: Parameters<OnMount>[0], monaco: MonacoApi) {
  const family = getComputedStyle(document.documentElement).getPropertyValue("--font-plex-mono").trim();
  if (family) editor.updateOptions({ fontFamily: family });
  void document.fonts.ready.then(() => monaco.editor.remeasureFonts());
}

/** Monaco's language id and the empty editor's hint, per part kind. */
const LANGUAGES = {
  sql: { id: "sql", placeholder: "-- Escreva sua consulta SQL aqui" },
  typescript: { id: "typescript", placeholder: "// Escreva seu código TypeScript aqui" },
  python: { id: "python", placeholder: "# Escreva seu código Python aqui" },
} as const;

export type CodeLanguage = keyof typeof LANGUAGES;

type CodeEditorProps = {
  language: CodeLanguage;
  value: string;
  onChange: (value: string) => void;
  /** While the solution is being sent: nothing may change what is on its way. */
  readOnly?: boolean;
  /** What a screen reader announces, when the page has more than one editor. */
  ariaLabel?: string;
};

/** The candidate's code for one part. Monaco loads in the browser; until then its space is held by a skeleton. */
export function CodeEditor({ language, value, onChange, readOnly = false, ariaLabel = "Editor de código" }: CodeEditorProps) {
  return (
    <Editor
      height="100%"
      language={LANGUAGES[language].id}
      theme={THEME}
      value={value}
      onChange={(next) => onChange(next ?? "")}
      beforeMount={defineTheme}
      onMount={applyMonoFont}
      loading={<Skeleton className="size-full rounded-none" />}
      options={{
        ariaLabel,
        placeholder: LANGUAGES[language].placeholder,
        readOnly,
        fontSize: 14,
        minimap: { enabled: false },
        scrollBeyondLastLine: false,
        wordWrap: "on",
        tabSize: 2,
        padding: { top: 12, bottom: 12 },
        automaticLayout: true,
        fixedOverflowWidgets: true,
      }}
    />
  );
}
