"""Part 3: an operation done once, however many times the client sends it (idempotency)."""

from dataclasses import dataclass
from random import Random

from src.application.blueprints.full_stack_engineer.common import literals, test_file
from src.application.blueprints.text import fill
from src.application.dto.blueprint import Blueprint
from src.application.dto.challenge import ChallengePart, SourceFile, TypeScriptPartContent
from src.domain.value_objects.track import Track

_STATEMENT = """\
A função $function faz $operation em um provedor externo e guarda o resultado. Quando a rede cai, o site não \
sabe se deu certo e envia de novo, com a mesma chave. Hoje cada envio repete a operação: corrija solution.ts \
para que ela aconteça uma vez só. Os tipos estão em contract.ts, e fakes.ts tem o banco e o provedor falsos \
que os testes usam.

1. A chave
- key identifica o envio. Se é um texto vazio ou só com espaços, levante MissingKey, sem usar o banco nem o \
provedor.
- A chave vale só para quem enviou: a mesma chave com outro $owner é outra operação.

2. O primeiro envio
- Reserve a chave no banco antes de chamar o provedor. store.reserve guarda a reserva de uma vez só: de dois \
envios ao mesmo tempo, só um recebe true.
- Depois chame o provedor uma vez, guarde o resultado com store.finish e devolva status igual a "created" \
com o registro, que tem os dados enviados e o recibo do provedor.

3. O envio repetido
- Com a mesma chave e os mesmos dados ($target e $amount), o provedor não é chamado de novo.
- Se o primeiro envio terminou, devolva status igual a "repeated" com o registro guardado.
- Se ele ainda não terminou, devolva status igual a "in_progress" na hora, sem esperar.
- Com a mesma chave e dados diferentes, devolva status igual a "conflict", tenha o primeiro envio terminado \
ou não.

4. Quando algo falha
- Se o provedor levanta um erro, nada foi feito lá: libere a reserva com store.release e deixe passar o \
mesmo erro. Um novo envio com a mesma chave pode tentar de novo.
- Se o provedor respondeu e só o store.finish falhou, a operação já aconteceu: deixe passar o erro e não \
libere a reserva, para ninguém repetir a operação.

Não use pacotes nem variáveis fora da função para lembrar dos envios: a API roda em vários servidores, e \
eles só têm o banco em comum."""

_CONTRACT = """\
/** Tipos desta parte. Só leitura. */

export interface $request {
  $owner: string;
  $target: string;
  $amount: number;
}

export interface $record extends $request {
  /** O código que o provedor devolve. */
  receipt: string;
}

/** O que está guardado em uma chave. `record` é null enquanto a operação não terminou. */
export interface Entry {
  fingerprint: string;
  record: $record | null;
}

/** O banco. `id` e `fingerprint` são textos que você escolhe. */
export interface Store {
  /** Guarda a reserva e devolve true, ou devolve false, sem mudar nada, se o id já existe. */
  reserve(id: string, fingerprint: string): Promise<boolean>;
  find(id: string): Promise<Entry | null>;
  /** Guarda o resultado em um id reservado. */
  finish(id: string, record: $record): Promise<void>;
  /** Apaga a reserva. */
  release(id: string): Promise<void>;
}

/** Faz a operação e devolve o recibo. Cada chamada é uma operação nova. */
export type Provider = (request: $request) => Promise<string>;

export type Outcome =
  | { status: "created" | "repeated"; record: $record }
  | { status: "in_progress" | "conflict" };

/** O envio veio sem chave. */
export class MissingKey extends Error {}
"""

_FAKES = """\
/** Banco e provedor falsos usados pelos testes. Só leitura. */

import type { Entry, $record, $request, Store } from "./contract";

export class MemoryStore implements Store {
  readonly entries = new Map<string, Entry>();
  /** Quantas vezes o banco foi usado. */
  calls = 0;
  /** Se preenchido, o próximo `finish` falha com este erro, sem guardar nada. */
  finishError: Error | null = null;

  async reserve(id: string, fingerprint: string): Promise<boolean> {
    await this.arrive();
    if (this.entries.has(id)) return false;
    this.entries.set(id, { fingerprint, record: null });
    return true;
  }

  async find(id: string): Promise<Entry | null> {
    await this.arrive();
    return structuredClone(this.entries.get(id) ?? null);
  }

  async finish(id: string, record: $record): Promise<void> {
    await this.arrive();
    const error = this.finishError;
    this.finishError = null;
    if (error) throw error;
    const entry = this.entries.get(id);
    if (!entry) throw new Error("finish em um id sem reserva");
    entry.record = structuredClone(record);
  }

  async release(id: string): Promise<void> {
    await this.arrive();
    this.entries.delete(id);
  }

  private async arrive(): Promise<void> {
    this.calls += 1;
    await Promise.resolve();
  }
}

/** Guarda os pedidos. Cada passo vale para uma chamada: um erro falha, uma promessa faz esperar. */
export class FakeProvider {
  readonly requests: $request[] = [];
  private readonly steps: (Error | Promise<void>)[];

  constructor(...steps: (Error | Promise<void>)[]) {
    this.steps = steps;
  }

  readonly run = async (request: $request): Promise<string> => {
    this.requests.push(structuredClone(request));
    const receipt = "recibo-" + this.requests.length;
    const step = this.steps.shift();
    if (step instanceof Error) throw step;
    await step;
    return receipt;
  };
}
"""

_STARTER = """\
import type { Outcome, $record, $request, Provider, Store } from "./contract";

export async function $function(
  key: string,
  request: $request,
  store: Store,
  provider: Provider,
): Promise<Outcome> {
  // Código em uso hoje: funciona quando cada envio chega uma vez só.
  const receipt = await provider(request);
  const record: $record = { ...request, receipt };
  await store.reserve(key, "");
  await store.finish(key, record);
  return { status: "created", record };
}
"""

_SOLUTION = """\
import { MissingKey } from "./contract";
import type { Outcome, $record, $request, Provider, Store } from "./contract";

export async function $function(
  key: string,
  request: $request,
  store: Store,
  provider: Provider,
): Promise<Outcome> {
  if (key.trim() === "") throw new MissingKey("envio sem chave");
  const { $owner, $target, $amount } = request;
  const id = JSON.stringify([$owner, key]);
  const fingerprint = JSON.stringify([$target, $amount]);

  if (!(await store.reserve(id, fingerprint))) {
    const entry = await store.find(id);
    if (entry && entry.fingerprint !== fingerprint) return { status: "conflict" };
    return entry?.record ? { status: "repeated", record: entry.record } : { status: "in_progress" };
  }

  let receipt: string;
  try {
    receipt = await provider(request);
  } catch (error) {
    await store.release(id);
    throw error;
  }
  const record: $record = { $owner, $target, $amount, receipt };
  await store.finish(id, record);
  return { status: "created", record };
}
"""

# The drawn data of one test file. `held` gives a step that keeps the provider waiting until `open` is called.
_SETUP = """\
import { expect, test } from "vitest";

import { MissingKey } from "./contract";
import { FakeProvider, MemoryStore } from "./fakes";
import { $function } from "./solution";

const KEY = $key;
const REQUEST = $sent;
const OTHER_OWNER = $other_owner;
const OTHER_TARGET = $other_target;
const RECORD = { ...REQUEST, receipt: "recibo-1" };

function setUp(...steps: (Error | Promise<void>)[]) {
  const store = new MemoryStore();
  const provider = new FakeProvider(...steps);
  const send = (changes: object = {}, key = KEY) =>
    $function(key, { ...REQUEST, ...changes }, store, provider.run);
  return { store, provider, send };
}

function held() {
  let open = () => {};
  const step = new Promise<void>((resolve) => {
    open = resolve;
  });
  return { step, open };
}
"""

_VISIBLE = """\
test("o primeiro envio faz a operação e guarda o resultado", async () => {
  const { store, provider, send } = setUp();
  expect(await send()).toEqual({ status: "created", record: RECORD });
  expect(provider.requests).toEqual([REQUEST]);
  expect([...store.entries.values()].map((entry) => entry.record)).toEqual([RECORD]);
});

test("o envio repetido não repete a operação", async () => {
  const { provider, send } = setUp();
  await send();
  expect(await send()).toEqual({ status: "repeated", record: RECORD });
  expect(provider.requests).toHaveLength(1);
});

test("a mesma chave com outros dados é um conflito", async () => {
  const { send } = setUp();
  await send();
  expect(await send({ $amount: REQUEST.$amount + 1 })).toEqual({ status: "conflict" });
});
"""

_REPEAT = """\
test("todo envio repetido devolve o mesmo resultado", async () => {
  const { provider, send } = setUp();
  await send();
  for (let time = 0; time < 3; time += 1) {
    expect(await send()).toEqual({ status: "repeated", record: RECORD });
  }
  expect(provider.requests).toHaveLength(1);
});

test("outra chave é outra operação", async () => {
  const { provider, send } = setUp();
  await send();
  const second = { ...REQUEST, receipt: "recibo-2" };
  expect(await send({}, KEY + "-b")).toEqual({ status: "created", record: second });
  expect(provider.requests).toHaveLength(2);
});
"""

_TOGETHER = """\
test("de dois envios ao mesmo tempo, só um faz a operação", async () => {
  const { step, open } = held();
  const { provider, send } = setUp(step);
  const first = send();
  expect(await send()).toEqual({ status: "in_progress" });
  open();
  expect(await first).toEqual({ status: "created", record: RECORD });
  expect(await send()).toEqual({ status: "repeated", record: RECORD });
  expect(provider.requests).toHaveLength(1);
});

test("vários envios juntos fazem uma operação só", async () => {
  const { step, open } = held();
  const { provider, send } = setUp(step);
  const first = send();
  const others = await Promise.all([send(), send(), send()]);
  expect(others).toEqual(Array(3).fill({ status: "in_progress" }));
  open();
  await first;
  expect(provider.requests).toHaveLength(1);
});
"""

_CONFLICT = """\
test("qualquer dado diferente é um conflito", async () => {
  const { provider, send } = setUp();
  await send();
  for (const changes of [{ $target: OTHER_TARGET }, { $amount: REQUEST.$amount + 1 }]) {
    expect(await send(changes)).toEqual({ status: "conflict" });
  }
  expect(await send()).toEqual({ status: "repeated", record: RECORD });
  expect(provider.requests).toEqual([REQUEST]);
});

test("é um conflito também enquanto o primeiro envio não terminou", async () => {
  const { step, open } = held();
  const { provider, send } = setUp(step);
  const first = send();
  expect(await send({ $target: OTHER_TARGET })).toEqual({ status: "conflict" });
  open();
  await first;
  expect(provider.requests).toHaveLength(1);
});

test("a ordem dos campos não muda os dados", async () => {
  const { store, provider, send } = setUp();
  await send();
  const { $owner, $target, $amount } = REQUEST;
  const again = await $function(KEY, { $amount, $target, $owner }, store, provider.run);
  expect(again).toEqual({ status: "repeated", record: RECORD });
});
"""

_OWNERS = """\
test("a chave de uma pessoa não vale para outra", async () => {
  const { provider, send } = setUp();
  await send();
  const record = { ...REQUEST, $owner: OTHER_OWNER, receipt: "recibo-2" };
  expect(await send({ $owner: OTHER_OWNER })).toEqual({ status: "created", record });
  expect(await send({ $owner: OTHER_OWNER })).toEqual({ status: "repeated", record });
  expect(await send()).toEqual({ status: "repeated", record: RECORD });
  expect(provider.requests).toHaveLength(2);
});
"""

_FAILURE = """\
test("depois de uma falha do provedor, um novo envio tenta de novo", async () => {
  const down = new Error("provedor fora do ar");
  const { provider, send } = setUp(down);
  await expect(send()).rejects.toBe(down);
  const record = { ...REQUEST, receipt: "recibo-2" };
  expect(await send()).toEqual({ status: "created", record });
  expect(await send()).toEqual({ status: "repeated", record });
  expect(provider.requests).toHaveLength(2);
});

test("se só a gravação do resultado falhou, a operação não se repete", async () => {
  const { store, provider, send } = setUp();
  const full = new Error("banco cheio");
  store.finishError = full;
  await expect(send()).rejects.toBe(full);
  expect(await send()).toEqual({ status: "in_progress" });
  expect(provider.requests).toHaveLength(1);
});
"""

_KEY = """\
test("um envio sem chave é recusado antes de tudo", async () => {
  const { store, provider, send } = setUp();
  for (const key of ["", "   ", "\\t\\n"]) {
    await expect(send({}, key)).rejects.toBeInstanceOf(MissingKey);
  }
  expect(store.calls).toBe(0);
  expect(provider.requests).toEqual([]);
});
"""

# The last file repeats every case with other data, so one mistake fails 2 of the 7 files: the part is not
# solved (BR-007). A new case goes in both.
_HIDDEN = {
    "repeat": _REPEAT,
    "together": _TOGETHER,
    "conflict": _CONFLICT,
    "owners": _OWNERS,
    "failure": _FAILURE,
    "key": _KEY,
    "every_case": "\n".join((_REPEAT, _TOGETHER, _CONFLICT, _OWNERS, _FAILURE, _KEY)),
}

_QUESTIONS = (
    (
        "Por que $function reserva a chave antes de chamar o provedor, em vez de procurar a chave e guardar "
        "só no fim? Conte o que acontece com dois envios ao mesmo tempo nos dois casos."
    ),
    (
        "Se o servidor cai logo depois de o provedor responder, a reserva fica sem resultado. O que a "
        "pessoa vê nos próximos envios, e como você resolveria esse caso sem repetir a operação?"
    ),
)

_ANSWER_POINTS = (
    (
        (
            "Procurando antes e guardando no fim, os dois envios não encontram nada e os dois chamam o "
            "provedor: a operação acontece duas vezes."
        ),
        "A reserva é uma operação única do banco, e só um dos dois envios consegue guardar a chave.",
        "Uma variável na memória não resolve, porque cada servidor tem a sua.",
    ),
    (
        "Os próximos envios recebem que a operação está em andamento, para sempre.",
        "Liberar a reserva depois de um tempo, sem conferir, pode repetir a operação.",
        (
            "O caminho seguro é perguntar ao provedor o que aconteceu com aquela chave, ou mandar a chave "
            "para ele recusar a repetição, e só então completar ou liberar a reserva."
        ),
    ),
)


@dataclass(frozen=True, slots=True, kw_only=True)
class _Sector:
    """`operation` is what the function does, with its article, as the statement says it."""

    function: str
    record: str
    operation: str
    owner: str
    target: str
    amount: str
    targets: tuple[str, ...]


_SECTORS = (
    _Sector(
        function="createPayment",
        record="Payment",
        operation="um pagamento",
        owner="customerId",
        target="payee",
        amount="amountCents",
        targets=("Escola Aurora", "Mercado Central", "Academia Boa Forma", "Padaria do Largo"),
    ),
    _Sector(
        function="createTransfer",
        record="Transfer",
        operation="uma transferência",
        owner="accountId",
        target="recipient",
        amount="amountCents",
        targets=("Marta Lima", "João Prado", "Célia Nunes", "Otávio Reis"),
    ),
    _Sector(
        function="createShipment",
        record="Shipment",
        operation="um envio de encomenda",
        owner="storeId",
        target="address",
        amount="weightGrams",
        targets=("Rua das Acácias, 12", "Avenida do Porto, 840", "Travessa Azul, 7", "Praça da Matriz, 31"),
    ),
    _Sector(
        function="createVisit",
        record="Visit",
        operation="um agendamento de visita técnica",
        owner="customerId",
        target="technician",
        amount="durationMinutes",
        targets=("Rosa Tavares", "Ivo Campos", "Nádia Sales", "Caio Brito"),
    ),
)


def _sample(rng: Random, sector: _Sector) -> dict[str, str]:
    owner, other_owner = (f"u{number}" for number in rng.sample(range(100, 1000), 2))
    target, other_target = rng.sample(sector.targets, 2)
    amount = rng.randint(30, 240) if sector.amount == "durationMinutes" else rng.randint(300, 90_000)
    return literals(
        {
            "key": f"k-{rng.randrange(16**8):08x}",
            "sent": {sector.owner: owner, sector.target: target, sector.amount: amount},
            "other_owner": other_owner,
            "other_target": other_target,
        }
    )


def _fill(rng: Random) -> ChallengePart:
    sector = rng.choice(_SECTORS)
    names = {
        "function": sector.function,
        "operation": sector.operation,
        "record": sector.record,
        "request": f"{sector.record}Request",
        "owner": sector.owner,
        "target": sector.target,
        "amount": sector.amount,
    }

    def test(name: str, body: str) -> SourceFile:
        return test_file(name, _SETUP, body, names | _sample(rng, sector))

    return ChallengePart(
        statement=fill(_STATEMENT, names),
        starter_code=fill(_STARTER, names),
        expected_solution=fill(_SOLUTION, names),
        prepared_questions=tuple(fill(question, names) for question in _QUESTIONS),
        answer_points=_ANSWER_POINTS,
        content=TypeScriptPartContent(
            files=(
                SourceFile("contract.ts", fill(_CONTRACT, names)),
                SourceFile("fakes.ts", fill(_FAKES, names)),
            ),
            visible_tests=(test("examples", _VISIBLE),),
            hidden_tests=tuple(test(name, body) for name, body in _HIDDEN.items()),
        ),
    )


IDEMPOTENT_SAVE = Blueprint(
    blueprint_id="fs-idempotent-save", track=Track.FULL_STACK_ENGINEER, part=3, fill=_fill
)
