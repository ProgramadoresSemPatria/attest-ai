import { Circle, CircleCheck, CircleX } from "lucide-react";

import { PASSWORD_RULES } from "@/utils/passwordRules";

type PasswordRequirementsProps = {
  password: string;
  showErrors?: boolean;
};

/** Live checklist of the password policy; each state has its own icon, not only a colour. */
export function PasswordRequirements({ password, showErrors = false }: PasswordRequirementsProps) {
  return (
    <ul aria-live="polite" className="grid gap-1.5 text-sm">
      {PASSWORD_RULES.map((rule) => {
        const met = password.length > 0 && rule.test(password);
        const Icon = met ? CircleCheck : showErrors ? CircleX : Circle;
        const tone = met ? "text-foreground" : showErrors ? "text-destructive" : "text-muted-foreground";
        return (
          <li key={rule.id} className={`flex items-center gap-2 ${tone}`}>
            <Icon aria-hidden className="size-4 shrink-0" />
            <span key={met ? "met" : "unmet"}>
              <span className="sr-only">{met ? "Atendido: " : "Pendente: "}</span>
              {rule.label}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
