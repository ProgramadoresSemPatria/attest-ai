"use client";

import { RotateCcw } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { TRACK_DOCUMENTATION } from "@/constants/tracks";
import { cn } from "@/lib/utils";
import type { Track } from "@/schemas/assessment";

type ChallengeDocumentationProps = { track: Track; className?: string };

/**
 * The track's official documentation, inside the challenge: the one reference the candidate may use (BR-005,
 * D-13), so looking something up never means leaving the page. The frame may run the site's scripts and search,
 * but not open windows or navigate this page. "Voltar ao início" reloads it on its first page.
 */
export function ChallengeDocumentation({ track, className }: ChallengeDocumentationProps) {
  const { label, url } = TRACK_DOCUMENTATION[track];
  // A new key mounts a new frame, back on the first page.
  const [reloads, setReloads] = useState(0);
  return (
    <section aria-label={`Documentação de ${label}`} className={cn("flex min-h-0 flex-col", className)}>
      <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-2 lg:px-6">
        <p className="text-sm">
          <span className="font-medium">Documentação de {label}</span>
          <span className="text-muted-foreground"> · a única consulta permitida</span>
        </p>
        <Button variant="ghost" size="sm" onClick={() => setReloads((count) => count + 1)} className="h-11 sm:h-8">
          <RotateCcw aria-hidden="true" />
          Voltar ao início
        </Button>
      </div>
      <iframe
        key={reloads}
        title={`Documentação oficial de ${label}`}
        src={url}
        // The documentation sites break without their own scripts, cookies and storage (checked in Chrome on all
        // three), and with no CSP of ours they are always another origin: this page stays out of their reach.
        // react-doctor-disable-next-line react-doctor/iframe-missing-sandbox
        sandbox="allow-scripts allow-same-origin allow-forms"
        referrerPolicy="no-referrer"
        // Focus moving into this frame is not leaving the assessment (useExamIntegrity, BR-021).
        data-documentation-frame="true"
        className="min-h-0 w-full flex-1 bg-white"
      />
    </section>
  );
}
