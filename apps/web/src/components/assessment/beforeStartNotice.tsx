import { Bot, ClipboardList, Timer } from "lucide-react";

/** Step 2's rules, before the challenge exists: the time, what telemetry records and why, and the AI rule (BR-005). */
const RULES = [
  {
    icon: Timer,
    text: "Você terá 60 minutos, contados a partir de agora, para resolver o desafio e responder à entrevista.",
  },
  {
    icon: ClipboardList,
    text:
      "Enquanto você resolve, registramos quando você cola texto (e o trecho colado), quando troca de aba e o " +
      "tempo gasto. Isso não reprova ninguém: serve para a entrevista perguntar sobre o que você colou.",
  },
  {
    icon: Bot,
    text:
      "Resolva sem assistentes de IA. Consultar documentação e buscar na web é permitido. A entrevista vai " +
      "perguntar sobre as decisões do seu código.",
  },
];

/** Step 2, "Antes de começar": what the candidate agrees to by generating the challenge. */
export function BeforeStartNotice() {
  return (
    <ul className="flex flex-col gap-4">
      {RULES.map(({ icon: Icon, text }) => (
        <li key={text} className="flex gap-3 text-sm">
          <Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
          <span>{text}</span>
        </li>
      ))}
    </ul>
  );
}
