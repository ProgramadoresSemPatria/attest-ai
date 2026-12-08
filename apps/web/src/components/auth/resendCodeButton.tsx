"use client";

import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useCountdown } from "@/hooks/useCountdown";
import { useForgotPassword } from "@/hooks/useForgotPassword";
import { useResendVerification } from "@/hooks/useResendVerification";
import { getErrorMessage } from "@/utils/errorMessage";

const COOLDOWN_SECONDS = 60;

type ResendCodeButtonProps = {
  flow: "verify" | "reset";
  /** The e-mail the code goes to (the pending one, or the typed one once valid); null stops here. */
  getEmail: () => Promise<string | null>;
};

/** Asks for a new code; waits 60 s between requests, counting from arrival (a code was just sent). */
export function ResendCodeButton({ flow, getEmail }: ResendCodeButtonProps) {
  const resendVerification = useResendVerification();
  const forgotPassword = useForgotPassword();
  const mutation = flow === "verify" ? resendVerification : forgotPassword;
  const { secondsLeft, restart } = useCountdown(COOLDOWN_SECONDS);

  async function handleClick() {
    const email = await getEmail();
    if (email === null) return;
    mutation.mutate(
      { email },
      {
        onSuccess: () => {
          toast.success("Se houver um pedido pendente para este e-mail, enviamos um novo código.");
          restart();
        },
        onError: (error) => toast.error(getErrorMessage(error)),
      },
    );
  }

  const waiting = secondsLeft > 0;

  return (
    <Button
      type="button"
      variant="ghost"
      onClick={handleClick}
      disabled={waiting || mutation.isPending}
      aria-busy={mutation.isPending || undefined}
      className="h-11 self-center sm:h-9"
    >
      {waiting ? (
        <span>
          Reenviar código em <span className="tabular-nums">{secondsLeft}</span> s
        </span>
      ) : (
        "Reenviar código"
      )}
    </Button>
  );
}
