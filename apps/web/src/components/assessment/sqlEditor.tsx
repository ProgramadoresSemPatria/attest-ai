"use client";

import Editor, { type BeforeMount, type OnMount } from "@monaco-editor/react";

import { Skeleton } from "@/components/ui/skeleton";

const THEME = "attest-dark";

// The page's own colours (globals.css), so the editor reads as part of the page and not a box inside it.
const defineTheme: BeforeMount = (monaco) => {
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
};

// Monaco measures the font once, when it starts: switch to Plex Mono, then measure again once it has loaded.
const applyMonoFont: OnMount = (editor, monaco) => {
  const family = getComputedStyle(document.documentElement).getPropertyValue("--font-plex-mono").trim();
  if (family) editor.updateOptions({ fontFamily: family });
  void document.fonts.ready.then(() => monaco.editor.remeasureFonts());
};

type SqlEditorProps = {
  value: string;
  onChange: (value: string) => void;
  /** While the solution is being sent: nothing may change what is on its way. */
  readOnly?: boolean;
};

/** The candidate's SQL. Monaco loads in the browser; until then its space is held by a skeleton. */
export function SqlEditor({ value, onChange, readOnly = false }: SqlEditorProps) {
  return (
    <Editor
      height="100%"
      language="sql"
      theme={THEME}
      value={value}
      onChange={(next) => onChange(next ?? "")}
      beforeMount={defineTheme}
      onMount={applyMonoFont}
      loading={<Skeleton className="size-full rounded-none" />}
      options={{
        ariaLabel: "Editor SQL",
        placeholder: "-- Escreva sua consulta SQL aqui",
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