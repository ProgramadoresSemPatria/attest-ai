"use client";

import type { ComponentProps, ReactNode } from "react";

import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";

/** What a field passes to its control so the label, hint and error are wired to it. */
export type FormFieldControlProps = {
  id: string;
  "aria-invalid": true | undefined;
  "aria-describedby": string | undefined;
};

type FormFieldProps = Omit<ComponentProps<"input">, "id" | "aria-invalid" | "aria-describedby"> & {
  id: string;
  label: string;
  description?: ReactNode;
  error?: string | null;
  /** A custom control (password, code); without it the field renders a plain Input. */
  render?: (control: FormFieldControlProps) => ReactNode;
};

export function FormField({ id, label, description, error, render, className, ...inputProps }: FormFieldProps) {
  const descriptionId = description ? `${id}-description` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [errorId, descriptionId].filter(Boolean).join(" ") || undefined;
  const control: FormFieldControlProps = {
    id,
    "aria-invalid": error ? true : undefined,
    "aria-describedby": describedBy,
  };

  return (
    <Field data-invalid={error ? true : undefined} className={className}>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      {render ? render(control) : <Input {...inputProps} {...control} className="h-11 text-foreground sm:h-9" />}
      {error ? <FieldError id={errorId}>{error}</FieldError> : null}
      {typeof description === "string" ? (
        <FieldDescription id={descriptionId}>{description}</FieldDescription>
      ) : description ? (
        <div id={descriptionId}>{description}</div>
      ) : null}
    </Field>
  );
}
