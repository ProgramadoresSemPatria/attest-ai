"""Part 1: the body of a request into a checked order, its prices taken from the catalog."""

from dataclasses import dataclass
from random import Random

from src.application.blueprints.full_stack_engineer.common import literals, test_file
from src.application.blueprints.text import fill
from src.application.dto.blueprint import Blueprint
from src.application.dto.challenge import ChallengePart, SourceFile, TypeScriptPartContent
from src.domain.value_objects.track import Track

_STATEMENT = """\
A função $function recebe o corpo de uma requisição, já convertido de JSON, e o catálogo. Ela devolve o \
registro pronto para salvar ou a lista dos campos errados. Hoje ela aceita qualquer coisa: corrija \
solution.ts para só aceitar dados conferidos. Os tipos e os limites estão em contract.ts.

1. Conferir o corpo
- body pode ser qualquer valor. Se não é um objeto (null, lista ou texto, por exemplo), o único erro é "body".
- email é um texto. Tire os espaços das pontas e passe para minúsculas; depois disso ele precisa ter uma \
única @, com texto dos dois lados, e nenhum espaço no meio.
- $items é uma lista de 1 a MAX_ITEMS itens. Fora disso, o erro é "$items", e os itens não são conferidos.

2. Conferir cada item
- O item é um objeto. Se não é, o erro é o próprio item, como "$items[1]".
- $code é o código de um item do catálogo que está com active igual a true, escrito igual.
- O mesmo código não pode aparecer duas vezes: o erro fica na segunda, no campo $code.
- quantity é um número inteiro de 1 a MAX_QUANTITY. O texto "2" e o valor true são inválidos.
- Nunca troque um valor inválido por um valor padrão.

3. Montar a resposta
- Sem erros, devolva ok igual a true e o registro, com os itens na ordem em que vieram.
- unitPriceCents vem do catálogo, e totalCents é calculado aqui. Um preço ou um total que venha no corpo é \
ignorado, e nenhum outro campo do corpo vai para o registro.
- Com erros, devolva ok igual a false e errors com o caminho de cada campo errado, uma vez cada: primeiro \
"email", depois os itens na ordem. Em um item, $code vem antes de quantity, como em "$items[0].$code" e \
"$items[0].quantity".
- A função nunca levanta um erro e não muda o corpo nem o catálogo.

Não use pacotes."""

_CONTRACT = """\
/** Tipos e limites desta parte. Só leitura. */

export const MAX_ITEMS = $max_items;
export const MAX_QUANTITY = $max_quantity;

export interface CatalogItem {
  $code: string;
  priceCents: number;
  /** false: não pode mais ser pedido. */
  active: boolean;
}

export interface $record {
  email: string;
  $items: { $code: string; quantity: number; unitPriceCents: number }[];
  totalCents: number;
}

/** `errors` tem o caminho de cada campo errado, como "email" ou "$items[0].quantity". */
export type Result = { ok: true; value: $record } | { ok: false; errors: string[] };
"""

_STARTER = """\
import type { CatalogItem, $record, Result } from "./contract";

export function $function(body: unknown, catalog: readonly CatalogItem[]): Result {
  // Código em uso hoje: funciona quando o site manda tudo certo.
  const value = body as $record;
  let totalCents = 0;
  for (const item of value.$items) {
    const known = catalog.find((entry) => entry.$code === item.$code);
    item.unitPriceCents ??= known?.priceCents ?? 0;
    totalCents += item.quantity * item.unitPriceCents;
  }
  return { ok: true, value: { ...value, totalCents } };
}
"""

_SOLUTION = """\
import { MAX_ITEMS, MAX_QUANTITY } from "./contract";
import type { CatalogItem, $record, Result } from "./contract";

export function $function(body: unknown, catalog: readonly CatalogItem[]): Result {
  if (!isObject(body)) return { ok: false, errors: ["body"] };
  const errors: string[] = [];
  const email = readEmail(body.email);
  if (email === null) errors.push("email");
  const items = readItems(body.$items, catalog, errors);
  if (email === null || errors.length > 0) return { ok: false, errors };
  const totalCents = items.reduce((total, item) => total + item.quantity * item.unitPriceCents, 0);
  return { ok: true, value: { email, $items: items, totalCents } };
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readEmail(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const email = value.trim().toLowerCase();
  return /^[^\\s@]+@[^\\s@]+$$/.test(email) ? email : null;
}

function readItems(value: unknown, catalog: readonly CatalogItem[], errors: string[]): $record["$items"] {
  if (!Array.isArray(value) || value.length < 1 || value.length > MAX_ITEMS) {
    errors.push("$items");
    return [];
  }
  const items: $record["$items"] = [];
  const seen = new Set<unknown>();
  value.forEach((item: unknown, index) => {
    const path = "$items[" + index + "]";
    if (!isObject(item)) {
      errors.push(path);
      return;
    }
    const { $code, quantity } = item;
    const known = catalog.find((entry) => entry.$code === $code && entry.active);
    if (!known || seen.has($code)) errors.push(path + ".$code");
    seen.add($code);
    const counted = isQuantity(quantity);
    if (!counted) errors.push(path + ".quantity");
    if (known && counted) items.push({ $code: known.$code, quantity, unitPriceCents: known.priceCents });
  });
  return items;
}

function isQuantity(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 1 && value <= MAX_QUANTITY;
}
"""

# The drawn data of one test file. The catalog has more active items than MAX_ITEMS, then a closed one.
_SETUP = """\
import { expect, test } from "vitest";

import { MAX_ITEMS, MAX_QUANTITY } from "./contract";
import { $function } from "./solution";

const EMAIL = $email;
const CATALOG = $catalog;
const CLOSED = $closed;
const FIRST = $first;
const SECOND = $second;
const EVERY_ITEM = [...CATALOG, CLOSED];

function item(from: { $code: string }, quantity: unknown = 1) {
  return { $code: from.$code, quantity };
}

function body(changes: object = {}) {
  return { email: EMAIL, $items: [item(FIRST, 2), item(SECOND, 1)], ...changes };
}

function errorsOf(wrong: unknown) {
  const result = $function(wrong, EVERY_ITEM);
  return result.ok ? "aceitou o que deveria recusar" : result.errors;
}

const EXPECTED = {
  ok: true,
  value: {
    email: EMAIL,
    $items: [
      { $code: FIRST.$code, quantity: 2, unitPriceCents: FIRST.priceCents },
      { $code: SECOND.$code, quantity: 1, unitPriceCents: SECOND.priceCents },
    ],
    totalCents: 2 * FIRST.priceCents + SECOND.priceCents,
  },
};
"""

_VISIBLE = """\
test("um corpo certo vira um registro com os preços do catálogo", () => {
  expect($function(body(), EVERY_ITEM)).toEqual(EXPECTED);
});

test("o preço que vem no corpo é ignorado", () => {
  const cheap = { ...item(FIRST, 2), unitPriceCents: 1 };
  expect($function(body({ $items: [cheap, item(SECOND)] }), EVERY_ITEM)).toEqual(EXPECTED);
});

test("um corpo que não é um objeto", () => {
  expect(errorsOf(null)).toEqual(["body"]);
});

test("cada campo errado aparece na lista", () => {
  const wrong = body({ email: "sem arroba", $items: [item(FIRST, 0), item(SECOND)] });
  expect(errorsOf(wrong)).toEqual(["email", "$items[0].quantity"]);
});
"""

_BODY = """\
test("nenhum outro tipo de corpo passa", () => {
  for (const wrong of [undefined, "", "texto", 7, true, [], [body()]]) {
    expect(errorsOf(wrong)).toEqual(["body"]);
  }
});

test("um objeto vazio tem os dois campos errados", () => {
  expect(errorsOf({})).toEqual(["email", "$items"]);
});

test("os erros vêm todos, em ordem", () => {
  const wrong = { email: 3, $items: [{}, null, item(CLOSED, "1"), item(SECOND, 1)] };
  expect(errorsOf({ ...wrong, $items: wrong.$items.slice(0, MAX_ITEMS) })).toEqual([
    "email",
    "$items[0].$code",
    "$items[0].quantity",
    "$items[1]",
    "$items[2].$code",
    "$items[2].quantity",
  ]);
});
"""

_EMAIL = """\
test("espaços nas pontas e maiúsculas são aceitos no e-mail", () => {
  const written = "  " + EMAIL.toUpperCase() + " \\n";
  expect($function(body({ email: written }), EVERY_ITEM)).toEqual(EXPECTED);
});

test("um e-mail errado é recusado", () => {
  const texts = ["", "   ", "@", "ana@", "@loja.example", "ana@@loja.example", "a na@loja.example"];
  for (const email of [...texts, "ana@lo ja", null, undefined, 5, [EMAIL]]) {
    expect(errorsOf(body({ email }))).toEqual(["email"]);
  }
});
"""

_LIST = """\
test("uma lista vazia ou que não é uma lista é recusada", () => {
  for (const wrong of [[], null, undefined, "itens", {}, { length: 1 }]) {
    expect(errorsOf(body({ $items: wrong }))).toEqual(["$items"]);
  }
});

test("o número máximo de itens é aceito, e um a mais não", () => {
  const most = CATALOG.slice(0, MAX_ITEMS).map((entry) => item(entry));
  expect($function(body({ $items: most }), EVERY_ITEM).ok).toBe(true);
  const over = CATALOG.slice(0, MAX_ITEMS + 1).map((entry) => item(entry));
  expect(errorsOf(body({ $items: over }))).toEqual(["$items"]);
});

test("um item que não é um objeto é recusado", () => {
  for (const wrong of [null, "item", 1, [FIRST.$code, 1]]) {
    expect(errorsOf(body({ $items: [item(FIRST), wrong] }))).toEqual(["$items[1]"]);
  }
});
"""

_CODE = """\
test("um código que não está no catálogo é recusado", () => {
  for (const $code of ["XX-0000", "", null, undefined, 12, FIRST.$code.toLowerCase(), " " + FIRST.$code]) {
    expect(errorsOf(body({ $items: [{ $code, quantity: 1 }] }))).toEqual(["$items[0].$code"]);
  }
});

test("um item fora de venda é recusado", () => {
  expect(errorsOf(body({ $items: [item(FIRST), item(CLOSED)] }))).toEqual(["$items[1].$code"]);
});

test("um código repetido é recusado na segunda vez", () => {
  const $items = [item(FIRST), item(SECOND), item(FIRST, 2)];
  expect(errorsOf(body({ $items }))).toEqual(["$items[2].$code"]);
});
"""

_QUANTITY = """\
test("uma quantidade errada é recusada", () => {
  for (const quantity of [0, -1, 1.5, MAX_QUANTITY + 1, "2", "", true, null, [1], NaN, Infinity]) {
    expect(errorsOf(body({ $items: [item(FIRST, quantity)] }))).toEqual(["$items[0].quantity"]);
  }
});

test("um item sem quantidade é recusado", () => {
  expect(errorsOf(body({ $items: [{ $code: FIRST.$code }] }))).toEqual(["$items[0].quantity"]);
});

test("os dois limites são aceitos", () => {
  for (const quantity of [1, MAX_QUANTITY]) {
    const result = $function(body({ $items: [item(FIRST, quantity)] }), EVERY_ITEM);
    expect(result).toMatchObject({ ok: true, value: { totalCents: quantity * FIRST.priceCents } });
  }
});
"""

_PRICE = """\
test("nada além dos campos do registro é copiado do corpo", () => {
  const extra = { totalCents: 1, status: "paid", discountCents: 500, isAdmin: true };
  const $items = [
    { ...item(FIRST, 2), unitPriceCents: 1, priceCents: 1, active: true },
    { ...item(SECOND), unitPriceCents: -10, note: "grátis" },
  ];
  expect($function(body({ ...extra, $items }), EVERY_ITEM)).toStrictEqual(EXPECTED);
});

test("o corpo e o catálogo não mudam", () => {
  const sent = body();
  const catalog = structuredClone(EVERY_ITEM);
  $function(sent, catalog);
  expect(sent).toStrictEqual(body());
  expect(catalog).toStrictEqual(EVERY_ITEM);
});

test("os itens ficam na ordem em que vieram", () => {
  const result = $function(body({ $items: [item(SECOND, 1), item(FIRST, 2)] }), EVERY_ITEM);
  expect(result.ok && result.value.$items.map((entry) => entry.$code)).toEqual([SECOND.$code, FIRST.$code]);
});
"""

# The last file repeats every case with other data, so one mistake fails 2 of the 7 files: the part is not
# solved (BR-007). A new case goes in both.
_HIDDEN = {
    "body": _BODY,
    "email": _EMAIL,
    "list": _LIST,
    "code": _CODE,
    "quantity": _QUANTITY,
    "price": _PRICE,
    "every_case": "\n".join((_BODY, _EMAIL, _LIST, _CODE, _QUANTITY, _PRICE)),
}

_QUESTIONS = (
    (
        "O site já confere o formulário antes de enviar. Por que $function confere tudo de novo no "
        "servidor, e o que aconteceria se ela usasse o preço que vem no corpo?"
    ),
    (
        "Sua função devolve todos os campos errados de uma vez, em vez de parar no primeiro. O que isso muda "
        "para quem usa o site, e em que caso você pararia antes?"
    ),
)

_ANSWER_POINTS = (
    (
        "Qualquer pessoa pode chamar a API sem passar pelo site: a conferência do navegador não protege.",
        "Com o preço do corpo, quem envia decide quanto paga: bastaria mandar um valor menor.",
        "A conferência no site continua útil, para avisar a pessoa sem esperar a resposta do servidor.",
    ),
    (
        "A pessoa corrige tudo de uma vez, em vez de descobrir um erro novo a cada envio.",
        (
            "Para antes quando o resto não pode ser conferido ou custa caro: um corpo que não é um objeto "
            "ou uma lista grande demais."
        ),
        "O caminho de cada campo deixa o site mostrar o erro no lugar certo.",
    ),
)


@dataclass(frozen=True, slots=True, kw_only=True)
class _Sector:
    function: str
    record: str
    items: str
    code: str
    prefix: str


_SECTORS = (
    _Sector(function="readOrder", record="Order", items="products", code="sku", prefix="PR"),
    _Sector(function="readBooking", record="Booking", items="tickets", code="sessionCode", prefix="SE"),
    _Sector(function="readDelivery", record="Delivery", items="dishes", code="dishCode", prefix="PT"),
    _Sector(function="readEnrollment", record="Enrollment", items="courses", code="courseCode", prefix="CR"),
    _Sector(function="readRental", record="Rental", items="tools", code="toolCode", prefix="FR"),
)

_PEOPLE = ("ana", "bruno", "carla", "davi", "elisa", "fabio", "gisele", "heitor", "iara", "joana")
_DOMAINS = ("correio.example", "empresa.example", "mensagem.example")


def _sample(rng: Random, sector: _Sector, max_items: int) -> dict[str, str]:
    """A catalog with two items to order and one that is closed."""
    numbers = rng.sample(range(1000, 10_000), max_items + 3)
    prices = rng.sample(range(500, 30_000), max_items + 3)
    entries = [
        {sector.code: f"{sector.prefix}-{number}", "priceCents": price, "active": True}
        for number, price in zip(numbers, prices, strict=True)
    ]
    closed = entries.pop() | {"active": False}
    first, second = rng.sample(entries, 2)
    email = f"{rng.choice(_PEOPLE)}.{rng.randint(10, 99)}@{rng.choice(_DOMAINS)}"
    return literals({"email": email, "catalog": entries, "closed": closed, "first": first, "second": second})


def _fill(rng: Random) -> ChallengePart:
    sector = rng.choice(_SECTORS)
    max_items = rng.randint(3, 6)
    names = {
        "function": sector.function,
        "record": sector.record,
        "items": sector.items,
        "code": sector.code,
        **literals({"max_items": max_items, "max_quantity": rng.randint(5, 30)}),
    }

    def test(name: str, body: str) -> SourceFile:
        return test_file(name, _SETUP, body, names | _sample(rng, sector, max_items))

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


VALIDATED_ORDER = Blueprint(
    blueprint_id="fs-validated-order", track=Track.FULL_STACK_ENGINEER, part=1, fill=_fill
)
