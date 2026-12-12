import { MessageSquareText } from "lucide-react";

import { cn } from "@/lib/utils";

const CODE = [
  "SELECT cliente_id, pedido_id, total",
  "FROM (",
  "  SELECT *, ROW_NUMBER() OVER (",
  "    PARTITION BY cliente_id",
  "    ORDER BY criado_em DESC",
  "  ) AS posicao",
  "  FROM pedidos",
  ") AS recentes",
  "WHERE posicao = 1;",
];
const ASKED_LINE = 3;

/** What sets the assessment apart, shown instead of described: a solution and the question about one line. */
export function CodeQuestion() {
  return (
    <figure className="flex min-w-0 flex-col gap-3">
      <div className="overflow-hidden rounded-lg border border-border bg-card">
        <pre className="overflow-x-auto py-4 font-mono text-[0.8125rem] leading-6 sm:text-sm sm:leading-7">
          <code className="block w-max min-w-full">
            {CODE.map((line, index) => {
              const asked = index + 1 === ASKED_LINE;
              return (
                <span key={line} className={cn("block pr-4", asked && "bg-primary/35")}>
                  <span
                    aria-hidden
                    className={cn(
                      "mr-3 inline-block w-6 text-right sm:mr-4 sm:w-9 tabular-nums select-none",
                      asked ? "text-foreground" : "text-muted-foreground",
                    )}
                  >
                    {index + 1}
                  </span>
                  {line}
                </span>
              );
            })}
          </code>
        </pre>
        <div className="flex items-start gap-3 border-t border-border bg-secondary p-4">
          <MessageSquareText aria-hidden className="mt-0.5 size-5 shrink-0 text-link" />
          <p className="leading-relaxed text-pretty">
            Na linha {ASKED_LINE}, por que <code className="font-mono text-[0.9375em]">ROW_NUMBER()</code> e não{" "}
            <code className="font-mono text-[0.9375em]">RANK()</code>?
          </p>
        </div>
      </div>
      <figcaption className="text-sm text-muted-foreground">
        Exemplo de solução e de pergunta da entrevista.
      </figcaption>
    </figure>
  );
}
