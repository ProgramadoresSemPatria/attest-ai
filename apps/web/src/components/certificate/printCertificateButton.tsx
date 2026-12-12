"use client";

import { Printer } from "lucide-react";

import { Button } from "@/components/ui/button";
import { CERTIFICATE_DOCUMENT_COPY } from "@/constants/certificateDocument";
import { cn } from "@/lib/utils";

/**
 * Opens the browser's print dialog, where "Salvar como PDF" is the PDF export: no PDF is generated here.
 * Hidden on paper. Place it beside a `CertificateDocument`.
 */
export function PrintCertificateButton({ className }: { className?: string }) {
  return (
    <Button type="button" variant="outline" className={cn("print:hidden", className)} onClick={() => window.print()}>
      <Printer aria-hidden="true" />
      {CERTIFICATE_DOCUMENT_COPY.print}
    </Button>
  );
}
