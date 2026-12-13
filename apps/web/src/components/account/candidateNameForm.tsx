"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { FormError } from "@/components/common/formError";
import { FormField } from "@/components/common/formField";
import { SubmitButton } from "@/components/common/submitButton";
import { Skeleton } from "@/components/ui/skeleton";
import { NAME_RULE_MESSAGES } from "@/constants/certificateIssue";
import { useCandidateName } from "@/hooks/useCandidateName";
import { useSaveCandidateName } from "@/hooks/useSaveCandidateName";
import { type CandidateNameValues, CandidateNameValuesSchema } from "@/schemas/candidateName";
import { getErrorMessage } from "@/utils/errorMessage";

type CandidateNameFormProps = {
  /** Called with the name FastAPI stored, e.g. to retry a certificate request that asked for it. */
  onSaved?: (name: string) => void;
};

/**
 * The logged-in candidate's name, as their future certificates will show it (ADR 0004). Optional: nothing
 * asks for it before a certificate is requested; where this form lives is a product decision.
 *
 * Sends exactly what was typed (no trim or normalization). FastAPI checks every rule; a refused name shows
 * the rule to fix under the field, an outage or a lost session shows as a form error. An issued certificate
 * keeps the name it copied, whatever is saved here later.
 */
export function CandidateNameForm({ onSaved }: CandidateNameFormProps) {
  const current = useCandidateName();
  const save = useSaveCandidateName();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<CandidateNameValues>({
    resolver: zodResolver(CandidateNameValuesSchema),
    defaultValues: { name: "" },
    // Fills the field once the stored name arrives, without overwriting what the candidate already typed.
    values: { name: current.data?.name ?? "" },
    resetOptions: { keepDirtyValues: true },
  });

  if (current.isPending) return <Skeleton className="h-24 w-full" />;

  function onSubmit(values: CandidateNameValues) {
    save.mutate(
      { name: values.name },
      {
        onSuccess: (result) => {
          if (result.status === "refused") {
            setError("name", { message: NAME_RULE_MESSAGES[result.rule] });
            return;
          }
          toast.success("Nome salvo.");
          onSaved?.(result.name);
        },
      },
    );
  }

  return (
    <form noValidate onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-5">
      <FormField
        id="candidate-name"
        label="Nome completo"
        autoComplete="name"
        description="Aparece nos certificados que você emitir a partir de agora."
        error={errors.name?.message}
        {...register("name")}
      />
      <FormError
        message={
          save.isError ? getErrorMessage(save.error) : current.isError ? getErrorMessage(current.error) : null
        }
      />
      <SubmitButton pending={save.isPending}>Salvar nome</SubmitButton>
    </form>
  );
}
