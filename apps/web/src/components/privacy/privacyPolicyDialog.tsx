"use client";

import { useRef } from "react";

import { TextLink } from "@/components/common/textLink";
import { PrivacyPolicyContent } from "@/components/privacy/privacyPolicyContent";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { ROUTES } from "@/constants/routes";

/**
 * Opens the privacy policy inside a modal from the sign-up card, so a candidate who already started typing does
 * not lose their form state, while offering a plain link to `/privacy` for a full-page read.
 */
export function PrivacyPolicyDialog() {
  const closeRef = useRef<HTMLButtonElement>(null);

  return (
    <Dialog>
      <DialogTrigger className="inline cursor-pointer font-medium text-foreground underline underline-offset-4 hover:no-underline focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
        Política de privacidade
      </DialogTrigger>
      <DialogContent
        showCloseButton={false}
        initialFocus={closeRef}
        className="flex max-h-[85dvh] flex-col gap-0 overflow-hidden p-0 sm:max-w-2xl"
      >
        <DialogHeader className="border-b border-border px-5 py-4 sm:px-6">
          <DialogTitle className="text-lg font-semibold tracking-tight">Política de privacidade</DialogTitle>
          <DialogDescription>Como o attest.ai trata os dados da sua conta, da avaliação e do certificado.</DialogDescription>
        </DialogHeader>
        <div className="min-w-0 flex-1 overflow-x-hidden overflow-y-auto px-5 py-5 sm:px-6">
          <PrivacyPolicyContent />
        </div>
        <DialogFooter className="mx-0 mb-0 border-t border-border bg-muted/40 px-5 py-3 sm:items-center sm:justify-between sm:px-6">
          <TextLink
            href={ROUTES.PRIVACY}
            className="py-2 text-center text-xs text-muted-foreground hover:text-foreground sm:text-left"
          >
            Abrir em página separada
          </TextLink>
          <DialogClose render={<Button ref={closeRef} variant="outline" className="h-11 w-full sm:h-9 sm:w-auto" />}>
            Fechar
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
