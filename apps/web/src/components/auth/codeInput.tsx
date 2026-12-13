"use client";

import { REGEXP_ONLY_DIGITS } from "input-otp";
import type { ClipboardEvent, Ref } from "react";

import type { FormFieldControlProps } from "@/components/common/formField";
import { InputOTP, InputOTPGroup, InputOTPSlot } from "@/components/ui/input-otp";

const CODE_LENGTH = 6;
const SLOTS = Array.from({ length: CODE_LENGTH }, (_, index) => index);

type CodeInputProps = FormFieldControlProps & {
  ref?: Ref<HTMLInputElement>;
  name?: string;
  value: string;
  onChange: (value: string) => void;
  onBlur?: () => void;
  disabled?: boolean;
};

/**
 * A full field keeps only its last slot selected, so a native paste would replace one digit.
 * A pasted complete code (spaces or hyphens allowed) replaces the whole value; anything else
 * keeps the browser's paste.
 */
function pasteWholeCode(event: ClipboardEvent<HTMLInputElement>, onChange: (value: string) => void) {
  const digits = event.clipboardData.getData("text/plain").replace(/[\s-]/g, "");
  if (digits.length !== CODE_LENGTH || !/^\d+$/.test(digits)) return;
  event.preventDefault();
  onChange(digits);
}

/** The 6-digit e-mail code; the browser can fill it from the message (one-time-code). */
export function CodeInput({ ref, value, onChange, onBlur, disabled, name, ...control }: CodeInputProps) {
  return (
    <InputOTP
      {...control}
      ref={ref}
      name={name}
      maxLength={CODE_LENGTH}
      pattern={REGEXP_ONLY_DIGITS}
      inputMode="numeric"
      autoComplete="one-time-code"
      value={value}
      onChange={onChange}
      onBlur={onBlur}
      onPaste={(event) => pasteWholeCode(event, onChange)}
      disabled={disabled}
      containerClassName="w-fit"
    >
      <InputOTPGroup>
        {SLOTS.map((index) => (
          <InputOTPSlot
            key={index}
            index={index}
            aria-invalid={control["aria-invalid"]}
            className="size-11 text-base text-foreground tabular-nums sm:size-10"
          />
        ))}
      </InputOTPGroup>
    </InputOTP>
  );
}
