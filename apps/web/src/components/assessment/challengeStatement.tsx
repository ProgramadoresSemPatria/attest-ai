import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { ChallengePart } from "@/schemas/assessment";

type ChallengeStatementProps = {
  /** The situation every part shares. */
  scenario: string;
  part: ChallengePart;
  /** How many parts the challenge has: with one, the part is not numbered. */
  partCount: number;
};

/** The scenario, the part's statement and, per table, its columns and a preview of the visible data. */
export function ChallengeStatement({ scenario, part, partCount }: ChallengeStatementProps) {
  const { statement, tables } = part;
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
        <p className="text-base leading-relaxed whitespace-pre-line">{statement}</p>
      </section>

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
    </div>
  );
}