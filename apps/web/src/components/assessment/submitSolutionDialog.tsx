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

type SubmitSolutionDialogProps = {
  /** No part answered yet: the button stays off. */
  disabled: boolean;
  /** Parts left blank or as their starter code: they count as unanswered (BR-006). */
  unanswered: number[];
  pending: boolean;
  onConfirm: () => void;
};

function unansweredWarning(unanswered: number[]) {
  if (unanswered.length === 0) return null;
  if (unanswered.length === 1) return `A parte ${unanswered[0]} está em branco e conta como não respondida. `;
  const list = `${unanswered.slice(0, -1).join(", ")} e ${unanswered.at(-1)}`;
  return `As partes ${list} estão em branco e contam como não respondidas. `;
}

/** "Enviar solução" asks once: after sending, no part can change and the interview starts (BR-020). */
export function SubmitSolutionDialog({ disabled, unanswered, pending, onConfirm }: SubmitSolutionDialogProps) {
  const [open, setOpen] = useState(false);

  function handleConfirm() {
    setOpen(false);
    onConfirm();
  }

  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      <AlertDialogTrigger
        disabled={disabled || pending}
        render={<Button className="h-11 sm:h-9" aria-busy={pending || undefined} />}
      >
        {pending ? <Loader2 aria-hidden className="animate-spin" /> : <Send aria-hidden />}
        {pending ? "Enviando…" : "Enviar solução"}
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Enviar sua solução?</AlertDialogTitle>
          <AlertDialogDescription>
            {unansweredWarning(unanswered)}
            Depois do envio você não pode alterar nenhuma parte nem voltar ao desafio, e a entrevista começa em
            seguida.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Continuar editando</AlertDialogCancel>
          <AlertDialogAction onClick={handleConfirm}>Enviar solução</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}