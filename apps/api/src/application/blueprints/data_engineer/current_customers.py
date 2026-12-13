"""Part 1: the newest valid record of each customer, with ties, blank e-mails and missing dates."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from random import Random

from src.application.blueprints.data_engineer.common import SOURCES
from src.application.blueprints.text import fill
from src.application.dto.blueprint import Blueprint
from src.application.dto.challenge import (
    ChallengePart,
    HiddenDataset,
    SqlPartContent,
    TableColumn,
    TableData,
)
from src.domain.value_objects.track import Track

_STATEMENT = """\
A tabela $records guarda o histórico do cadastro de clientes. Cada alteração grava um registro novo, então \
o mesmo cliente aparece várias vezes.
Escreva uma consulta que devolva uma linha por cliente com o cadastro atual dele: o registro válido mais \
recente.
Um registro é válido quando o e-mail está preenchido. Com e-mail nulo, vazio ou só com espaços, o registro \
é ignorado.
O mais recente é o de maior updated_at. Um registro sem updated_at é mais antigo do que qualquer registro \
com data.
Em caso de empate, vale o de maior record_id.
Um cliente sem nenhum registro válido não aparece no resultado.
Devolva as colunas customer_id, email, city e updated_at, nessa ordem. A ordem das linhas não importa."""

_STARTER = """\
-- Consulta em uso hoje: ela roda, mas o resultado está errado.
SELECT customer_id, email, city, updated_at
FROM $records AS r
WHERE updated_at = (
  SELECT max(updated_at) FROM $records WHERE customer_id = r.customer_id
)"""

_SOLUTION = """\
SELECT customer_id, email, city, updated_at
FROM $records
WHERE trim(email) <> ''
QUALIFY row_number() OVER (
  PARTITION BY customer_id ORDER BY updated_at DESC NULLS LAST, record_id DESC
) = 1"""

_QUESTIONS = (
    (
        "Na sua consulta, o que acontece primeiro: descartar os registros inválidos ou escolher o mais "
        "recente? Mostre com um exemplo de $records o que mudaria se a ordem fosse a outra."
    ),
    (
        "Imagine que $records passe a ter centenas de milhões de linhas e que esta consulta rode todo dia. O "
        "que você mudaria para não ler tudo de novo, e como trataria um registro antigo que chega atrasado?"
    ),
)

_ANSWER_POINTS = (
    (
        "Descartar os inválidos vem antes de escolher o mais recente.",
        (
            "Na ordem contrária, o cliente cujo último registro tem e-mail inválido some do resultado, mesmo "
            "tendo um registro válido mais antigo."
        ),
        (
            "Dá um exemplo concreto: um cliente com um registro válido e outro mais novo com e-mail nulo ou "
            "em branco."
        ),
    ),
    (
        (
            "Guarda o cadastro atual em uma tabela e processa só os registros que chegaram desde a última "
            "execução."
        ),
        (
            "Compara o registro que chegou com o atual por updated_at e record_id, em vez de supor que o "
            "último a chegar é o mais novo."
        ),
        (
            "Separa a data de chegada da data de alteração, ou relê uma janela de dias, para não perder os "
            "atrasados."
        ),
        "Rodar a carga duas vezes dá o mesmo resultado.",
    ),
)

_NOUNS = ("client_history", "customer_changes", "customer_history", "customer_records", "customer_versions")
_COLUMNS = (
    TableColumn("record_id", "INTEGER"),
    TableColumn("customer_id", "INTEGER"),
    TableColumn("email", "VARCHAR"),
    TableColumn("city", "VARCHAR"),
    TableColumn("updated_at", "TIMESTAMP"),
)
_PEOPLE = ("ana", "bruno", "carla", "davi", "elisa", "fabio", "gabi", "hugo", "iris", "joao", "lia", "rafa")
_CITIES = ("Belém", "Campinas", "Curitiba", "Fortaleza", "Goiânia", "Manaus", "Natal", "Recife", "Santos")

# Each customer's records, oldest first. One record: how many steps before the customer's newest date (None is
# no date), and its e-mail: None for a valid one, drawn when the row is made, else the invalid value itself.
type _Record = tuple[int | None, str | None]
_NULL = "NULL"

_VISIBLE: tuple[tuple[_Record, ...], ...] = (
    ((2, None), (1, None), (0, None)),
    ((1, None), (0, _NULL)),
    ((0, None),),
    ((1, None), (0, None)),
)
_TIES: tuple[tuple[_Record, ...], ...] = (
    ((1, None), (0, None), (0, None)),
    ((0, None), (0, None), (0, None)),
    ((2, None), (1, None), (0, None)),
)
_INVALID_NEWEST: tuple[tuple[_Record, ...], ...] = (
    ((1, None), (0, None)),
    ((1, None), (0, _NULL)),
    ((2, None), (1, ""), (0, "   ")),
    ((1, None), (0, "")),
)
_NO_DATE: tuple[tuple[_Record, ...], ...] = (
    ((None, None), (0, None)),
    ((None, None), (None, None)),
    ((None, None), (1, None), (0, None)),
    ((None, None), (0, " ")),
)
_NO_VALID_RECORD: tuple[tuple[_Record, ...], ...] = (
    ((0, _NULL),),
    ((1, ""), (0, "  ")),
    ((0, None), (0, None)),
    ((1, None), (0, "  ")),
)
_EVERY_CASE = (*_VISIBLE, *_TIES, *_INVALID_NEWEST, *_NO_DATE, *_NO_VALID_RECORD)


def _rows(rng: Random, customers: Sequence[Sequence[_Record]]) -> tuple[tuple[str | None, ...], ...]:
    """The records in no useful order: neither the row order nor `record_id` follows the dates.

    The first customer's oldest record always has their highest id, so reading the id as the date is wrong
    whatever is drawn.
    """
    ids = rng.sample(range(1000, 10_000), sum(map(len, customers)))
    first = len(customers[0]) if customers else 0
    record_ids = iter((*sorted(ids[:first], reverse=True), *ids[first:]))
    customer_ids = rng.sample(range(100, 1000), len(customers))
    start = datetime(rng.randint(2023, 2025), 6, 1, tzinfo=UTC)
    rows: list[tuple[str | None, ...]] = []
    for customer_id, records in zip(customer_ids, customers, strict=True):
        person = rng.choice(_PEOPLE)
        newest = start + timedelta(minutes=rng.randint(0, 300_000))
        step = timedelta(minutes=rng.randint(500, 50_000))
        for age, invalid_email in records:
            record_id = next(record_ids)
            email = f"{person}{record_id}@example.com" if invalid_email is None else invalid_email
            rows.append(
                (
                    str(record_id),
                    str(customer_id),
                    None if email == _NULL else email,
                    rng.choice(_CITIES),
                    None if age is None else f"{newest - age * step:%Y-%m-%d %H:%M:%S}",
                )
            )
    rng.shuffle(rows)
    return tuple(rows)


def _fill(rng: Random) -> ChallengePart:
    name = f"{rng.choice(SOURCES)}_{rng.choice(_NOUNS)}"
    names = {"records": name}

    def table(customers: Sequence[Sequence[_Record]]) -> TableData:
        return TableData(name, _COLUMNS, _rows(rng, customers))

    def hidden(edge_case: str, customers: Sequence[Sequence[_Record]]) -> HiddenDataset:
        return HiddenDataset(edge_case, (table(customers),))

    return ChallengePart(
        statement=fill(_STATEMENT, names),
        starter_code=fill(_STARTER, names),
        expected_solution=fill(_SOLUTION, names),
        prepared_questions=tuple(fill(question, names) for question in _QUESTIONS),
        answer_points=_ANSWER_POINTS,
        content=SqlPartContent(
            visible_tables=(table(_VISIBLE),),
            hidden_datasets=(
                hidden("several records tied on the newest date", _TIES),
                hidden("the newest record has no valid e-mail", _INVALID_NEWEST),
                hidden("records with no date", _NO_DATE),
                hidden("customers with no valid record", _NO_VALID_RECORD),
                hidden("every case together", (*_EVERY_CASE, *rng.choices(_EVERY_CASE, k=10))),
                hidden("no record at all", ()),
            ),
            row_order_matters=False,
        ),
    )


CURRENT_CUSTOMERS = Blueprint(
    blueprint_id="de-current-customers", track=Track.DATA_ENGINEER, part=1, fill=_fill
)
