"""Part 2: one page of a list, with the records of the person logged in and nobody else's."""

from dataclasses import dataclass
from random import Random

from src.application.blueprints.full_stack_engineer.common import literals, test_file
from src.application.blueprints.text import fill
from src.application.dto.blueprint import Blueprint
from src.application.dto.challenge import ChallengePart, SourceFile, TypeScriptPartContent
from src.domain.value_objects.track import Track

_STATEMENT = """\
A função $function devolve uma página da lista que a pessoa logada vê no site. Ela recebe a sessão, os \
parâmetros da URL e todos os registros guardados, de todas as pessoas. Hoje ela mostra registros de outras \
pessoas: corrija solution.ts. Os tipos e os limites estão em contract.ts.

1. De quem são os registros
- Só entram os registros em que $owner é igual a session.$owner. Um $owner que venha na URL é ignorado.
- Cada item da página tem só os campos de $summary. Os outros campos do registro nunca saem da função.
- total conta todos os registros que a pessoa pode ver com o filtro pedido, e não só os da página.

2. Filtro e ordem
- status é opcional. Se vem, precisa ser um dos textos de STATUSES, e só os registros com ele entram.
- Os mais novos vêm primeiro, por createdAt, que é um texto no formato ISO sempre em UTC. Com a mesma data, \
o menor id vem primeiro, na comparação comum de textos.
- A lista recebida não pode mudar.

3. A página
- limit é opcional e vale DEFAULT_LIMIT quando não vem. Se vem, precisa ter só dígitos e ser um número de 1 \
a MAX_LIMIT.
- cursor é opcional: é o id do último item da página anterior, e a página começa no item seguinte a ele. Sem \
cursor, é a primeira página.
- nextCursor é o id do último item da página quando ainda há itens depois dele, e null quando não há.
- Sem registros, a página tem items vazio, total igual a 0 e nextCursor igual a null.

4. Parâmetros errados
- Para status, limit ou cursor inválido, levante InvalidQuery.
- O cursor é inválido quando seu registro não está na lista da pessoa com o filtro pedido. O erro é o mesmo, \
com a mesma mensagem, quando o registro não existe e quando é de outra pessoa.

Não use pacotes."""

_CONTRACT = """\
/** Tipos e limites desta parte. Só leitura. */

export const DEFAULT_LIMIT = $default_limit;
export const MAX_LIMIT = $max_limit;
export const STATUSES: readonly string[] = $statuses;

/** Um registro guardado, com campos que só a equipe pode ver. */
export interface $record {
  id: string;
  $owner: string;
  $title: string;
  status: string;
  createdAt: string;
  $private: string;
}

/** O que a pessoa vê de cada registro. */
export type $summary = Pick<$record, "id" | "$title" | "status" | "createdAt">;

/** Quem está logado. O servidor preenche, e a pessoa não consegue mudar. */
export interface Session {
  $owner: string;
}

/** Os parâmetros da URL, escritos por quem chama: status, limit, cursor e qualquer outro. */
export type Query = Record<string, string | undefined>;

export interface Page {
  items: $summary[];
  total: number;
  nextCursor: string | null;
}

/** Um parâmetro da URL está errado. */
export class InvalidQuery extends Error {}
"""

_STARTER = """\
import { DEFAULT_LIMIT } from "./contract";
import type { $record, Page, Query, Session } from "./contract";

export function $function(session: Session, query: Query, records: $record[]): Page {
  // Código em uso hoje: funciona quando só uma pessoa tem registros.
  const ordered = records.sort((a, b) => (a.createdAt < b.createdAt ? 1 : -1));
  const start = ordered.findIndex((record) => record.id === query.cursor) + 1;
  const items = ordered.slice(start, start + Number(query.limit ?? DEFAULT_LIMIT));
  return { items, total: ordered.length, nextCursor: items.at(-1)?.id ?? null };
}
"""

_SOLUTION = """\
import { DEFAULT_LIMIT, InvalidQuery, MAX_LIMIT, STATUSES } from "./contract";
import type { $record, $summary, Page, Query, Session } from "./contract";

export function $function(session: Session, query: Query, records: readonly $record[]): Page {
  const { status, cursor } = query;
  if (status !== undefined && !STATUSES.includes(status)) throw new InvalidQuery("status inválido");
  const limit = readLimit(query.limit);
  const visible = records
    .filter((record) => record.$owner === session.$owner)
    .filter((record) => status === undefined || record.status === status)
    .sort(newestFirst);
  const start = cursor === undefined ? 0 : visible.findIndex((record) => record.id === cursor) + 1;
  if (cursor !== undefined && start === 0) throw new InvalidQuery("cursor inválido");
  const page = visible.slice(start, start + limit);
  const hasMore = start + limit < visible.length;
  return {
    items: page.map(summarize),
    total: visible.length,
    nextCursor: hasMore ? page[page.length - 1].id : null,
  };
}

function readLimit(value: string | undefined): number {
  if (value === undefined) return DEFAULT_LIMIT;
  const limit = /^\\d+$$/.test(value) ? Number(value) : 0;
  if (limit < 1 || limit > MAX_LIMIT) throw new InvalidQuery("limit inválido");
  return limit;
}

function newestFirst(a: $record, b: $record): number {
  if (a.createdAt !== b.createdAt) return a.createdAt < b.createdAt ? 1 : -1;
  return a.id < b.id ? -1 : 1;
}

function summarize({ id, $title, status, createdAt }: $record): $summary {
  return { id, $title, status, createdAt };
}
"""

# The drawn data of one test file. MINE has the ids of ME's records in the right order, more than MAX_LIMIT.
_SETUP = """\
import { expect, test } from "vitest";

import { DEFAULT_LIMIT, InvalidQuery, MAX_LIMIT, STATUSES } from "./contract";
import type { $record, Query } from "./contract";
import { $function } from "./solution";

const ME = { $owner: $me };
const OTHER = { $owner: $other };
const RECORDS: $record[] = $records;
const MINE: string[] = $mine;

function find(id: string) {
  return RECORDS.find((record) => record.id === id)!;
}

function list(query: Query = {}, records = RECORDS) {
  return $function(ME, query, structuredClone(records));
}

function idsOf(query: Query = {}, records = RECORDS) {
  return list(query, records).items.map((item) => item.id);
}

function errorOf(query: Query) {
  try {
    list(query);
  } catch (error) {
    expect(error).toBeInstanceOf(InvalidQuery);
    return (error as Error).message;
  }
  throw new Error("deveria recusar: " + JSON.stringify(query));
}
"""

_VISIBLE = """\
test("a primeira página tem os registros mais novos de quem está logado", () => {
  expect(idsOf()).toEqual(MINE.slice(0, DEFAULT_LIMIT));
});

test("o total conta só os registros da pessoa", () => {
  expect(list().total).toBe(MINE.length);
});

test("a segunda página continua de onde a primeira parou", () => {
  const first = list({ limit: "2" });
  expect(first.nextCursor).toBe(MINE[1]);
  expect(idsOf({ limit: "2", cursor: MINE[1] })).toEqual(MINE.slice(2, 4));
});

test("um limit errado é recusado", () => {
  errorOf({ limit: "0" });
});
"""

_OWNER = """\
test("cada pessoa vê só o que é dela", () => {
  for (const session of [ME, OTHER]) {
    const page = $function(session, { limit: String(MAX_LIMIT) }, structuredClone(RECORDS));
    const owned = RECORDS.filter((record) => record.$owner === session.$owner);
    expect(page.total).toBe(owned.length);
    expect(page.items).toHaveLength(Math.min(owned.length, MAX_LIMIT));
    for (const item of page.items) expect(find(item.id).$owner).toBe(session.$owner);
  }
});

test("o dono que vem na URL é ignorado", () => {
  expect(list({ $owner: OTHER.$owner })).toEqual(list());
  expect(idsOf({ $owner: OTHER.$owner })).toEqual(MINE.slice(0, DEFAULT_LIMIT));
});

test("quem não tem registros recebe uma página vazia", () => {
  const empty = { items: [], total: 0, nextCursor: null };
  expect($function({ $owner: "ninguém" }, {}, structuredClone(RECORDS))).toEqual(empty);
  expect(list({}, [])).toEqual(empty);
});
"""

_FIELDS = """\
test("os campos internos nunca saem", () => {
  const page = list({ limit: "2" });
  const expected = MINE.slice(0, 2).map((id) => {
    const { $title, status, createdAt } = find(id);
    return { id, $title, status, createdAt };
  });
  expect(page).toStrictEqual({ items: expected, total: MINE.length, nextCursor: MINE[1] });
});
"""

_ORDER = """\
test("a ordem é a mesma, qualquer que seja a da lista recebida", () => {
  const wanted = MINE.slice(0, MAX_LIMIT);
  const byId = [...RECORDS].sort((a, b) => (a.id < b.id ? -1 : 1));
  for (const records of [RECORDS, [...RECORDS].reverse(), byId, [...byId].reverse()]) {
    expect(idsOf({ limit: String(MAX_LIMIT) }, records)).toEqual(wanted);
  }
});

test("a lista recebida não muda", () => {
  const records = structuredClone(RECORDS);
  $function(ME, {}, records);
  expect(records).toStrictEqual(RECORDS);
});
"""

_LIMIT = """\
test("um limit fora da regra é recusado", () => {
  for (const limit of ["0", "-1", "1.5", "", " ", "dez", "1e0", "0x1", "2 ", String(MAX_LIMIT + 1)]) {
    errorOf({ limit });
  }
});

test("os dois limites são aceitos", () => {
  for (const limit of [1, MAX_LIMIT]) {
    expect(idsOf({ limit: String(limit) })).toEqual(MINE.slice(0, limit));
  }
});
"""

_CURSOR = """\
test("seguindo o cursor, cada registro aparece uma vez", () => {
  for (const limit of [1, 2, MAX_LIMIT]) {
    const seen: string[] = [];
    let cursor: string | null | undefined;
    while (cursor !== null && seen.length <= MINE.length) {
      const page = list({ limit: String(limit), cursor });
      expect(page.total).toBe(MINE.length);
      seen.push(...page.items.map((item) => item.id));
      cursor = page.nextCursor;
    }
    expect(seen).toEqual(MINE);
  }
});

test("a última página não tem próxima, mesmo quando está cheia", () => {
  const before = MINE[MINE.length - 3];
  expect(idsOf({ limit: "2", cursor: before })).toEqual(MINE.slice(-2));
  expect(list({ limit: "2", cursor: before }).nextCursor).toBeNull();
  expect(list({ limit: "1", cursor: before }).nextCursor).toBe(MINE[MINE.length - 2]);
});

test("depois do último registro, a página é vazia", () => {
  const page = list({ cursor: MINE[MINE.length - 1] });
  expect(page).toEqual({ items: [], total: MINE.length, nextCursor: null });
});

test("um registro novo não repete nem pula itens da próxima página", () => {
  const added = { ...find(MINE[0]), id: "novo", createdAt: "2030-01-01T00:00:00Z" };
  expect(idsOf({ limit: "2", cursor: MINE[1] }, [added, ...RECORDS])).toEqual(MINE.slice(2, 4));
});

test("um cursor de outra pessoa é recusado como um que não existe", () => {
  const foreign = RECORDS.filter((record) => record.$owner !== ME.$owner);
  const unknown = errorOf({ cursor: "não existe" });
  for (const record of foreign) expect(errorOf({ cursor: record.id })).toBe(unknown);
  errorOf({ cursor: "" });
});
"""

_STATUS = """\
test("o filtro vale para os itens, o total e o cursor", () => {
  for (const status of STATUSES) {
    const wanted = MINE.filter((id) => find(id).status === status);
    const page = list({ status, limit: "1" });
    expect(page.items.map((item) => item.id)).toEqual(wanted.slice(0, 1));
    expect(page.total).toBe(wanted.length);
    expect(page.nextCursor).toBe(wanted.length > 1 ? wanted[0] : null);
    expect(idsOf({ status, limit: "1", cursor: wanted[0] })).toEqual(wanted.slice(1, 2));
  }
});

test("um status que não existe é recusado", () => {
  for (const status of ["other", "", STATUSES[0].toUpperCase()]) errorOf({ status });
});
"""

# The last file repeats every case with other data, so one mistake fails 2 of the 7 files: the part is not
# solved (BR-007). A new case goes in both.
_HIDDEN = {
    "owner": _OWNER,
    "fields": _FIELDS,
    "order": _ORDER,
    "limit": _LIMIT,
    "cursor": _CURSOR,
    "status": _STATUS,
    "every_case": "\n".join((_OWNER, _FIELDS, _ORDER, _LIMIT, _CURSOR, _STATUS)),
}

_QUESTIONS = (
    (
        "$function usa o $owner da sessão e ignora o que vem na URL. O que uma pessoa mal-intencionada "
        "faria se fosse o contrário, e como você testaria que ninguém vê dados de outra pessoa?"
    ),
    (
        "A página continua depois do id do último item, em vez de pular um número de itens. O que muda para "
        "a pessoa quando registros novos chegam, e que problema ainda existe se o registro do cursor "
        "for apagado?"
    ),
)

_ANSWER_POINTS = (
    (
        "Bastaria trocar o código do dono na URL para ler os dados de outra pessoa.",
        "A sessão é preenchida pelo servidor depois do login, e quem chama não consegue mudar.",
        (
            "O teste usa duas pessoas com registros e confere que a lista, o total e o cursor de uma nunca "
            "mostram nada da outra."
        ),
    ),
    (
        "Pulando um número de itens, um registro novo empurra a lista, e um item aparece de novo.",
        "Com o id do último item, a próxima página começa sempre no mesmo lugar.",
        (
            "Se o registro do cursor é apagado, ele deixa de ser encontrado e a pessoa recebe um erro. "
            "Guardar a data e o id no cursor resolve."
        ),
    ),
)


@dataclass(frozen=True, slots=True, kw_only=True)
class _Sector:
    function: str
    record: str
    owner: str
    title: str
    private: str
    prefix: str
    statuses: tuple[str, ...]
    titles: tuple[str, ...]
    notes: tuple[str, ...]


_SECTORS = (
    _Sector(
        function="listInvoices",
        record="Invoice",
        owner="customerId",
        title="description",
        private="internalNote",
        prefix="FT",
        statuses=("open", "paid", "overdue"),
        titles=("Plano mensal", "Instalação", "Troca de peça", "Visita técnica", "Suporte extra"),
        notes=("Cliente já atrasou antes", "Desconto negado", "Conferir endereço", "Cobrar por telefone"),
    ),
    _Sector(
        function="listAppointments",
        record="Appointment",
        owner="patientId",
        title="specialty",
        private="clinicalNote",
        prefix="CN",
        statuses=("booked", "done", "missed"),
        titles=("Cardiologia", "Dermatologia", "Ortopedia", "Pediatria", "Oftalmologia"),
        notes=("Pedir exame antigo", "Remarcou duas vezes", "Alergia a dipirona", "Trazer acompanhante"),
    ),
    _Sector(
        function="listTickets",
        record="Ticket",
        owner="requesterId",
        title="subject",
        private="agentComment",
        prefix="CH",
        statuses=("new", "waiting", "solved"),
        titles=("Senha esquecida", "Nota com erro", "Site lento", "Trocar e-mail", "Cancelar conta"),
        notes=("Pessoa irritada", "Passar para o jurídico", "Erro nosso", "Já respondido por telefone"),
    ),
    _Sector(
        function="listReservations",
        record="Reservation",
        owner="guestId",
        title="room",
        private="frontDeskNote",
        prefix="RS",
        statuses=("confirmed", "canceled", "finished"),
        titles=("Quarto com varanda", "Suíte", "Chalé", "Quarto duplo", "Quarto térreo"),
        notes=("Chega de madrugada", "Pagou em dinheiro", "Reclamou do barulho", "Cortesia do gerente"),
    ),
)


def _sample(rng: Random, sector: _Sector, max_limit: int) -> dict[str, str]:
    """Records of three people, shuffled. Each pair of one person's records shares its date."""
    owners = [f"u{number}" for number in rng.sample(range(100, 1000), 3)]
    mine = max_limit + rng.randint(2, 4)
    counts = (mine, rng.randint(4, 6), rng.randint(3, 5))
    ids = iter(rng.sample(range(1000, 10_000), sum(counts)))
    month = rng.randint(1, 12)
    days = [day for day in range(1, 29) for _ in range(2)]
    records = []
    for owner, count in zip(owners, counts, strict=True):
        first = rng.randint(0, 10) * 2
        statuses = [sector.statuses[index % len(sector.statuses)] for index in range(count)]
        rng.shuffle(statuses)
        records += [
            {
                "id": f"{sector.prefix}-{next(ids)}",
                sector.owner: owner,
                sector.title: rng.choice(sector.titles),
                "status": status,
                "createdAt": f"2026-{month:02}-{day:02}T12:00:00Z",
                sector.private: rng.choice(sector.notes),
            }
            for status, day in zip(statuses, days[first : first + count], strict=True)
        ]
    rng.shuffle(records)
    owned = sorted((r for r in records if r[sector.owner] == owners[0]), key=lambda r: r["id"])
    owned.sort(key=lambda r: r["createdAt"], reverse=True)
    return literals(
        {"me": owners[0], "other": owners[1], "records": records, "mine": [r["id"] for r in owned]}
    )


def _fill(rng: Random) -> ChallengePart:
    sector = rng.choice(_SECTORS)
    default_limit = rng.randint(3, 5)
    max_limit = default_limit + rng.randint(1, 4)
    names = {
        "function": sector.function,
        "record": sector.record,
        "summary": f"{sector.record}Summary",
        "owner": sector.owner,
        "title": sector.title,
        "private": sector.private,
        **literals({"default_limit": default_limit, "max_limit": max_limit, "statuses": sector.statuses}),
    }

    def test(name: str, body: str) -> SourceFile:
        return test_file(name, _SETUP, body, names | _sample(rng, sector, max_limit))

    return ChallengePart(
        statement=fill(_STATEMENT, names),
        starter_code=fill(_STARTER, names),
        expected_solution=fill(_SOLUTION, names),
        prepared_questions=tuple(fill(question, names) for question in _QUESTIONS),
        answer_points=_ANSWER_POINTS,
        content=TypeScriptPartContent(
            files=(SourceFile("contract.ts", fill(_CONTRACT, names)),),
            visible_tests=(test("examples", _VISIBLE),),
            hidden_tests=tuple(test(name, body) for name, body in _HIDDEN.items()),
        ),
    )


OWNED_PAGE = Blueprint(blueprint_id="fs-owned-page", track=Track.FULL_STACK_ENGINEER, part=2, fill=_fill)
