"use client";

import { BookOpen, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { DOCUMENTATION_SANDBOX, TRACK_DOCUMENTATION } from "@/constants/documentation";
import { cn } from "@/lib/utils";
import type { Track } from "@/schemas/assessment";

type DocumentationPanelProps = {
  track: Track;
  open: boolean;
  onClose: () => void;
};

/**
 * In-assessment documentation panel (BR-005): fixed official docs per track inside a sandboxed iframe.
 * On desktop (`lg:`) it sits beside the editor; on smaller screens it covers the viewport with a close button.
 * Closing hides the panel instead of unmounting it so the iframe never reloads and editor state stays intact.
 * Clicking inside the iframe is marked via `data-documentation-frame` so it never counts as leaving the exam.
 */
export function DocumentationPanel({ track, open, onClose }: DocumentationPanelProps) {
  const doc = TRACK_DOCUMENTATION[track];
  return (
    <aside
      aria-label={doc.label}
      hidden={!open}
      className={cn(
        "flex flex-col bg-background",
        open
          ? "fixed inset-0 z-40 lg:static lg:inset-auto lg:z-auto lg:w-96 lg:shrink-0 lg:border-l lg:border-border xl:w-112"
          : "hidden",
      )}
    >
      <header className="flex shrink-0 items-center justify-between gap-3 border-b border-border px-4 py-2">
        <div className="flex min-w-0 items-center gap-2">
          <BookOpen aria-hidden className="size-4 shrink-0 text-muted-foreground" />
          <h2 className="truncate text-sm font-medium">{doc.label}</h2>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onClose}
          aria-label="Fechar documentação"
          className="h-11 shrink-0 gap-1.5 px-3 sm:h-9"
        >
          <X aria-hidden className="size-4" />
          Fechar
        </Button>
      </header>
      <iframe
        src={doc.url}
        title={doc.title}
        loading="lazy"
        referrerPolicy="no-referrer"
        sandbox={DOCUMENTATION_SANDBOX}
        data-documentation-frame="true"
        className="min-h-0 w-full flex-1 border-0 bg-white"
      />
    </aside>
  );
}
