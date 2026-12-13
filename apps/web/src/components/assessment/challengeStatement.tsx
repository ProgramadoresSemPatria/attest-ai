import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { ChallengePart, ChallengeTable, SourceFile } from "@/schemas/assessment";

type ChallengeStatementProps = {
  /** The situation every part shares. */
  scenario: string;
  part: ChallengePart;
  /** How many parts the challenge has: with one, the part is not numbered. */
  partCount: number;
};

/**
 * The scenario, the part's statement and what the part gives to work on: for SQL, per table, its columns and a
 * preview of the visible data; for TypeScript and Python, the read-only files and the visible tests.
 */
export function ChallengeStatement({ scenario, part, partCount }: ChallengeStatementProps) {
  return (
    <div className="flex flex-col gap-8">
      <ChallengeBrief scenario={scenario} part={part} partCount={partCount} />
      <ChallengeMaterials part={part} />
    </div>
  );
}

/** The scenario and the part's statement: the challenge screen's "Enunciado" tab on a phone. */
export function ChallengeBrief({ scenario, part, partCount }: ChallengeStatementProps) {
  return (
    <div className="flex flex-col gap-8">
      <section className="flex flex-col gap-2">
        <h2 className="text-sm font-semibold">Cenário</h2>
        <p className="text-base leading-relaxed whitespace-pre-line">{scenario}</p>
      </section>

      <section className="flex flex-col gap-2">
        <h2 className="text-sm font-semibold">
          {partCount > 1 ? `Enunciado · Parte ${part.number} de ${partCount}` : "Enunciado"}
        </h2>
        <p className="text-base leading-relaxed whitespace-pre-line">{part.statement}</p>
      </section>
    </div>
  );
}

/**
 * What the part gives to work on: the tables for SQL, the files and visible tests otherwise. The challenge
 * screen's "Tabelas" or "Arquivos" tab on a phone.
 */
export function ChallengeMaterials({ part }: { part: ChallengePart }) {
  return part.kind === "sql" ? (
    <Tables tables={part.tables} />
  ) : (
    <div className="flex flex-col gap-8">
      <SourceFiles title="Arquivos" files={part.files} />
      <SourceFiles title="Testes visíveis" files={part.visibleTests} />
    </div>
  );
}

function Tables({ tables }: { tables: ChallengeTable[] }) {
  return (
  <section className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold">Tabelas</h2>
      <Tabs defaultValue={tables[0]?.name}>
        <TabsList>
          {tables.map((table) => (
            <TabsTrigger key={table.name} value={table.name} className="font-mono">
              {table.name}
            </TabsTrigger>
          ))}
        </TabsList>

        {tables.map((table) => (
          <TabsContent key={table.name} value={table.name} className="flex flex-col gap-6 pt-3">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Coluna</TableHead>
                  <TableHead>Tipo</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {table.columns.map((column) => (
                  <TableRow key={column.name}>
                    <TableCell className="font-mono">{column.name}</TableCell>
                    <TableCell className="font-mono text-muted-foreground">{column.type}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>

            <div className="flex flex-col gap-2">
              <h3 className="text-xs font-medium text-muted-foreground">
                Prévia ({table.previewRows.length} linhas)
              </h3>
              <Table>
                <TableHeader>
                  <TableRow>
                    {table.columns.map((column) => (
                      <TableHead key={column.name} className="font-mono">
                        {column.name}
                      </TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {table.previewRows.map((row) => (
                    // A row has no id of its own: its values are its key.
                    <TableRow key={JSON.stringify(row)}>
                      {table.columns.map((column, index) => (
                        <TableCell key={column.name} className="font-mono">
                          {row[index] ?? <span className="text-muted-foreground">NULL</span>}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </TabsContent>
        ))}
      </Tabs>
    </section>
  );
}

/** Files the candidate reads but does not edit, as text: React escapes them, nothing runs them. */
function SourceFiles({ title, files }: { title: string; files: SourceFile[] }) {
  if (files.length === 0) return null;
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold">{title}</h2>
      <Tabs defaultValue={files[0]?.path}>
        <TabsList className="h-auto max-w-full flex-wrap justify-start">
          {files.map((file) => (
            <TabsTrigger key={file.path} value={file.path} className="font-mono">
              {file.path}
            </TabsTrigger>
          ))}
        </TabsList>
        {files.map((file) => (
          <TabsContent key={file.path} value={file.path} className="pt-3">
            <pre
              tabIndex={0}
              aria-label={file.path}
              className="max-h-96 overflow-auto rounded-md border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed"
            >
              <code>{file.content}</code>
            </pre>
          </TabsContent>
        ))}
      </Tabs>
    </section>
  );
}
