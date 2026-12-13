/** The confirmation's warning about unanswered parts, or null when every part has an answer. */
export function unansweredWarning(unansweredParts: number[], partCount: number): string | null {
  if (unansweredParts.length === 0) return null;
  if (unansweredParts.length === partCount) {
    return "Nenhuma parte tem resposta: a avaliação termina como não aprovada, sem entrevista.";
  }
  const [last, ...rest] = [...unansweredParts].reverse();
  const names = rest.length === 0 ? `A parte ${last}` : `As partes ${rest.reverse().join(", ")} e ${last}`;
  const verb = rest.length === 0 ? "está sem resposta e conta" : "estão sem resposta e contam";
  return `${names} ${verb} como não ${rest.length === 0 ? "respondida" : "respondidas"}: nenhum teste oculto passa e a entrevista não pergunta sobre ${rest.length === 0 ? "ela" : "elas"}.`;
}
