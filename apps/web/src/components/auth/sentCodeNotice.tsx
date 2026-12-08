import { TextLink } from "@/components/common/textLink";
import { ROUTES } from "@/constants/routes";

type SentCodeNoticeProps = {
  pendingEmail: string | null | undefined;
  flow: "verify" | "reset";
  withoutEmail: string;
};

/** Says where the code went, or asks for the e-mail when this tab no longer knows it. */
export function SentCodeNotice({ pendingEmail, flow, withoutEmail }: SentCodeNoticeProps) {
  if (pendingEmail === undefined) {
    return <p aria-hidden className="h-5" />;
  }
  if (pendingEmail === null) {
    return <p className="text-sm text-pretty text-muted-foreground">{withoutEmail}</p>;
  }
  const reset = flow === "reset";
  return (
    <p className="text-sm text-pretty text-muted-foreground">
      {reset ? "Se houver uma conta com " : "Enviamos um código de 6 dígitos para "}
      <strong className="font-medium wrap-anywhere text-foreground">{pendingEmail}</strong>
      {reset ? ", enviamos um código de 6 dígitos." : "."}{" "}
      <TextLink href={reset ? ROUTES.FORGOT_PASSWORD : ROUTES.SIGNUP}>Usar outro e-mail</TextLink>
    </p>
  );
}
