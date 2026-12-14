"use client";

import { Loader2 } from "lucide-react";
import { useState } from "react";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import type { WaitDays } from "@/schemas/dashboard";
import { abandonWait } from "@/utils/waitDays";

type AbandonAssessmentDialogProps = {
  waitDays: WaitDays;
  pending: boolean;
  onConfirm: () => void;
};

/**
 * "Abandonar" asks once (BR-014). "Continuar avaliação" is the safe default. The waiting period's length is
 * the server's (D-11).
 */
export function AbandonAssessmentDialog({ waitDays, pending, onConfirm }: AbandonAssessmentDialogProps) {
  const [open, setOpen] = useState(false);

  function handleConfirm() {
    setOpen(false);
    onConfirm();
  }

  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      <AlertDialogTrigger
        disabled={pending}
        render={
          <Button
            variant="outline"
            className="h-11 border-destructive/60 text-destructive hover:text-destructive sm:h-9"
            aria-busy={pending || undefined}
          />
        }
      >
        {pending && <Loader2 aria-hidden className="animate-spin" />}
        {pending ? "Abandonando…" : "Abandonar"}
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Abandonar a avaliação?</AlertDialogTitle>
          <AlertDialogDescription>
            Ela conta como não aprovada e nenhum certificado será emitido. {abandonWait(waitDays)}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel variant="default" autoFocus>
            Continuar avaliação
          </AlertDialogCancel>
          <AlertDialogAction
            variant="outline"
            className="border-destructive/60 text-destructive hover:text-destructive"
            onClick={handleConfirm}
          >
            Abandonar avaliação
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
