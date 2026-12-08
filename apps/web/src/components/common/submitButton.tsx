import { Loader2 } from "lucide-react";
import type { ComponentProps } from "react";

import { Button } from "@/components/ui/button";

type SubmitButtonProps = Omit<ComponentProps<typeof Button>, "type"> & {
  pending?: boolean;
};

export function SubmitButton({ pending = false, disabled, children, className, ...props }: SubmitButtonProps) {
  return (
    <Button
      {...props}
      type="submit"
      disabled={pending || disabled}
      aria-busy={pending || undefined}
      className={className ?? "h-11 w-full sm:h-9"}
    >
      {pending ? <Loader2 aria-hidden className="animate-spin" /> : null}
      {children}
    </Button>
  );
}
