"use client";

import { Loader2, Send } from "lucide-react";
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
import { unansweredWarning } from "@/utils/challengeSubmission";

type SubmitSolutionDialogProps = {
  pending: boolean;
  /** The parts that go blank or as their starter code: FastAPI counts them unanswered. */
  unansweredParts: number[];
  partCount: number;
  onConfirm: () => void;
};

/**
 * "Enviar solução" asks once: after sending, the solution cannot change and the interview starts. A part left
 * blank or as its starter code can be sent: the dialog says what that means first.
 */
export function SubmitSolutionDialog({ pending, unansweredParts, partCount, onConfirm }: SubmitSolutionDialogProps) {
  const warning = unansweredWarning(unansweredParts, partCount);
  const [open, setOpen] = useState(false);

  function handleConfirm() {
    setOpen(false);
    onConfirm();
  }

  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      <AlertDialogTrigger
        disabled={pending}
        render={<Button className="h-11 sm:h-9" aria-busy={pending || undefined} />}
      >
        {pending ? <Loader2 aria-hidden className="animate-spin" /> : <Send aria-hidden />}
        {pending ? "Enviando…" : "Enviar solução"}
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Enviar sua solução?</AlertDialogTitle>
          <AlertDialogDescription>
            Depois do envio você não pode alterá-la, e a entrevista começa em seguida.
          </AlertDialogDescription>
          {warning && <p className="text-sm text-destructive">{warning}</p>}
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Continuar editando</AlertDialogCancel>
          <AlertDialogAction onClick={handleConfirm}>Enviar solução</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}