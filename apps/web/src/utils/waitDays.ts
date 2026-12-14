import type { WaitDays } from "@/schemas/dashboard";

function days(count: number): string {
  return count === 1 ? "1 dia" : `${count} dias`;
}

/** BR-014's waits as the candidate reads them before starting; one switched off (0 days) is left out. */
export function waitRules({ sameTrack, otherTracks }: WaitDays): string[] {
  const rules: string[] = [];
  if (sameTrack > 0) rules.push(`Você só pode refazer a mesma trilha ${days(sameTrack)} depois de terminar, passando ou não.`);
  if (otherTracks > 0) rules.push(`Se não passar, as outras trilhas só abrem depois de ${days(otherTracks)}.`);
  return rules;
}

/** What abandoning closes, for its confirmation; null when no wait applies. Abandoning counts as not passing. */
export function abandonWait({ sameTrack, otherTracks }: WaitDays): string | null {
  if (sameTrack === 0 && otherTracks === 0) return null;
  if (sameTrack === otherTracks) return `Esta trilha e as outras só abrem de novo depois de ${days(sameTrack)}.`;
  const parts: string[] = [];
  if (sameTrack > 0) parts.push(`Esta trilha só abre de novo depois de ${days(sameTrack)}.`);
  if (otherTracks > 0) parts.push(`As outras trilhas só abrem depois de ${days(otherTracks)}.`);
  return parts.join(" ");
}
