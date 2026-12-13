import { cn } from "@/lib/utils";

/**
 * What a phone shows at a time: a section of the part, or the track's documentation. On wider screens the part's
 * sections show at once and the documentation has its own button.
 */
export type ChallengeView = "brief" | "materials" | "editor" | "docs";

type ChallengeViewSwitchProps = {
  view: ChallengeView;
  onChange: (view: ChallengeView) => void;
  /** "Tabelas" for a SQL part, "Arquivos" for a code part. */
  materialsLabel: string;
};

/**
 * The phone's switch between the statement, the tables or files, the editor and the documentation. Toggle buttons rather than
 * tabs: on wider screens every section shows, so the sections are not tab panels. Looks like the tab list.
 */
export function ChallengeViewSwitch({ view, onChange, materialsLabel }: ChallengeViewSwitchProps) {
  const options: { value: ChallengeView; label: string }[] = [
    { value: "brief", label: "Enunciado" },
    { value: "materials", label: materialsLabel },
    { value: "editor", label: "Editor" },
    { value: "docs", label: "Docs" },
  ];
  return (
    <div
      role="group"
      aria-label="O que mostrar da parte"
      className="inline-flex h-8 w-full items-center rounded-lg bg-muted p-[3px] text-muted-foreground"
    >
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={view === option.value}
          onClick={() => onChange(option.value)}
          className={cn(
            "inline-flex h-full flex-1 items-center justify-center rounded-md border border-transparent px-2 text-sm font-medium whitespace-nowrap transition-all hover:text-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-1 focus-visible:outline-ring",
            view === option.value && "border-input bg-input/30 text-foreground shadow-sm",
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
