"""Part 2: revenue per month net of refunds, where joining items and refunds counts them more than once."""

from collections.abc import Sequence
from dataclasses import dataclass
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
A diretoria quer a receita de cada mês, já sem o que foi devolvido aos clientes. Os pedidos estão em \
$orders, os itens de cada pedido em $items e os reembolsos em $refunds. Um pedido pode ter vários itens e \
vários reembolsos, ou nenhum.
Só contam os pedidos com status 'paid'. Os outros ficam de fora, junto com os reembolsos deles.
A receita bruta de um pedido é a soma de quantity vezes unit_price dos seus itens. Um pedido pago sem itens \
soma 0, mas conta como pedido.
O reembolso entra no mês do pedido, mesmo que tenha sido feito em outro mês. Um reembolso com amount nulo \
ainda não foi pago e vale 0.
Devolva uma linha para cada mês com pelo menos um pedido pago, com estas colunas, nesta ordem: month (texto \
no formato AAAA-MM), paid_orders (quantidade de pedidos pagos), gross_revenue (receita bruta), refunded \
(total reembolsado) e net_revenue (receita bruta menos reembolsos).
Em um mês sem reembolso, refunded é 0, e não nulo.
Ordene pelo mês, do mais antigo para o mais novo."""

_STARTER = """\
-- Consulta em uso hoje: ela roda, mas o resultado está errado.
SELECT
  strftime(o.ordered_at, '%Y-%m') AS month,
  count(*) AS paid_orders,
  sum(i.quantity * i.unit_price) AS gross_revenue,
  sum(r.amount) AS refunded,
  sum(i.quantity * i.unit_price) - sum(r.amount) AS net_revenue
FROM $orders AS o
LEFT JOIN $items AS i ON i.order_id = o.order_id
LEFT JOIN $refunds AS r ON r.order_id = o.order_id
WHERE o.status = 'paid'
GROUP BY month
ORDER BY month"""

_SOLUTION = """\
WITH order_gross AS (
  SELECT order_id, sum(quantity * unit_price) AS gross
  FROM $items
  GROUP BY order_id
), order_refunds AS (
  SELECT order_id, sum(amount) AS refunded
  FROM $refunds
  GROUP BY order_id
)
SELECT
  strftime(o.ordered_at, '%Y-%m') AS month,
  count(*) AS paid_orders,
  coalesce(sum(g.gross), 0) AS gross_revenue,
  coalesce(sum(r.refunded), 0) AS refunded,
  coalesce(sum(g.gross), 0) - coalesce(sum(r.refunded), 0) AS net_revenue
FROM $orders AS o
LEFT JOIN order_gross AS g ON g.order_id = o.order_id
LEFT JOIN order_refunds AS r ON r.order_id = o.order_id
WHERE o.status = 'paid'
GROUP BY month
ORDER BY month"""

_QUESTIONS = (
    (
        "O que acontece com os valores de um pedido com 3 itens e 2 reembolsos quando $orders, $items e "
        "$refunds são unidas e só depois somadas? Como a sua consulta evita isso, e por que SUM(DISTINCT "
        "...) não resolveria?"
    ),
    (
        "Aqui o reembolso entra no mês do pedido, e não no mês em que foi feito. O que isso causa em um mês "
        "que a diretoria já viu fechado, e em que caso você defenderia a outra escolha?"
    ),
)

_ANSWER_POINTS = (
    (
        (
            "A junção gera 6 linhas para o pedido: cada item se repete 2 vezes e cada reembolso 3 vezes, e "
            "as duas somas ficam infladas."
        ),
        "A solução resume itens e reembolsos em uma linha por pedido antes de juntar.",
        (
            "SUM(DISTINCT ...) descarta valores iguais que são legítimos, como dois itens de mesmo preço ou "
            "dois reembolsos de mesmo valor."
        ),
    ),
    (
        "O total de um mês fechado diminui quando chega um reembolso novo de um pedido daquele mês.",
        (
            "Por isso os meses antigos precisam ser recalculados, ou o número fechado precisa ser guardado "
            "com a data em que foi tirado."
        ),
        "Pelo mês do pedido se vê quanto as vendas daquele mês renderam de verdade.",
        "Pelo mês do reembolso o número bate com o caixa ou a contabilidade e não muda depois de fechado.",
    ),
)

_ORDER_COLUMNS = (
    TableColumn("order_id", "INTEGER"),
    TableColumn("customer_id", "INTEGER"),
    TableColumn("status", "VARCHAR"),
    TableColumn("ordered_at", "TIMESTAMP"),
)
_ITEM_COLUMNS = (
    TableColumn("order_id", "INTEGER"),
    TableColumn("product_id", "INTEGER"),
    TableColumn("quantity", "INTEGER"),
    TableColumn("unit_price", "DECIMAL(18,2)"),
)
_REFUND_COLUMNS = (
    TableColumn("refund_id", "INTEGER"),
    TableColumn("order_id", "INTEGER"),
    TableColumn("refunded_at", "TIMESTAMP"),
    TableColumn("amount", "DECIMAL(18,2)"),
)


@dataclass(frozen=True, slots=True, kw_only=True)
class _Order:
    """`month` counts from the dataset's first month. `same` gives equal items and equal refunds; `late`
    refunds are made in a later month; `unpaid_refunds` have no date and no amount yet."""

    month: int
    items: int
    refunds: int = 0
    unpaid_refunds: int = 0
    status: str = "paid"
    same: bool = False
    late: bool = False


_VISIBLE = (
    _Order(month=0, items=2, refunds=1),
    _Order(month=0, items=1),
    _Order(month=0, items=2, refunds=1, status="canceled"),
    _Order(month=1, items=1, refunds=2),
    _Order(month=1, items=3),
    _Order(month=1, items=1, status="pending"),
)
_REPEATED = (
    _Order(month=0, items=3, refunds=2, same=True),
    _Order(month=0, items=2, refunds=3, same=True),
    _Order(month=1, items=2, refunds=2, same=True, late=True),
    _Order(month=1, items=1),
)
_NOT_PAID = (
    _Order(month=0, items=2, refunds=1),
    _Order(month=0, items=2, refunds=1, status="canceled"),
    _Order(month=0, items=1, status="pending"),
    _Order(month=1, items=2, refunds=1, status="canceled"),  # no paid order: the month is left out
    _Order(month=2, items=1),
    _Order(month=2, items=3, refunds=2, status="canceled"),
)
_NO_REFUND = (
    _Order(month=0, items=2),
    _Order(month=0, items=0),
    _Order(month=1, items=1),
    _Order(month=2, items=0),
)
_TWO_YEARS = (
    _Order(month=0, items=2, refunds=1, late=True),
    _Order(month=1, items=1),
    _Order(month=12, items=2, refunds=2, same=True),
    _Order(month=12, items=1, refunds=1, late=True),
    _Order(month=13, items=2),
)
_UNPAID_REFUNDS = (
    _Order(month=0, items=2, unpaid_refunds=1),
    _Order(month=1, items=2, refunds=1, unpaid_refunds=1),
    _Order(month=1, items=1),
)
_EVERY_CASE = (*_VISIBLE, *_REPEATED, *_NOT_PAID, *_NO_REFUND, *_TWO_YEARS, *_UNPAID_REFUNDS)


def _money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def _tables(rng: Random, names: dict[str, str], cases: Sequence[_Order]) -> tuple[TableData, ...]:
    order_ids = rng.sample(range(10_000, 100_000), len(cases))
    refund_ids = iter(rng.sample(range(1000, 10_000), sum(c.refunds + c.unpaid_refunds for c in cases)))
    first_month = rng.randint(2022, 2024) * 12 + rng.randrange(12)
    orders: list[tuple[str | None, ...]] = []
    items: list[tuple[str | None, ...]] = []
    refunds: list[tuple[str | None, ...]] = []
    for order_id, case in zip(order_ids, cases, strict=True):
        year, month = divmod(first_month + case.month, 12)
        # Up to day 18: a refund made within 10 days stays in the month, and one of 35 days or more does not.
        ordered_at = datetime(year, month + 1, rng.randint(1, 18), rng.randrange(24), tzinfo=UTC)
        ordered_at += timedelta(seconds=rng.randrange(3600))
        orders.append((str(order_id), str(rng.randint(100, 999)), case.status, _moment(ordered_at)))

        gross = 0
        quantity, cents = rng.randint(2, 4), rng.randint(1000, 50_000)
        for product_id in rng.sample(range(100, 1000), case.items):
            items.append((str(order_id), str(product_id), str(quantity), _money(cents)))
            gross += quantity * cents
            if not case.same:
                quantity, cents = rng.randint(1, 4), rng.randint(1000, 50_000)

        # At most 20% of the order each, 3 at most: never more than the order itself.
        amount = gross * rng.randint(5, 20) // 100
        for _ in range(case.refunds):
            days = rng.randint(35, 60) if case.late else rng.randint(1, 10)
            refunded_at = _moment(ordered_at + timedelta(days=days))
            refunds.append((str(next(refund_ids)), str(order_id), refunded_at, _money(amount)))
            if not case.same:
                amount = gross * rng.randint(5, 20) // 100
        refunds.extend((str(next(refund_ids)), str(order_id), None, None) for _ in range(case.unpaid_refunds))
    for rows in (orders, items, refunds):
        rng.shuffle(rows)
    return (
        TableData(names["orders"], _ORDER_COLUMNS, tuple(orders)),
        TableData(names["items"], _ITEM_COLUMNS, tuple(items)),
        TableData(names["refunds"], _REFUND_COLUMNS, tuple(refunds)),
    )


def _moment(value: datetime) -> str:
    return f"{value:%Y-%m-%d %H:%M:%S}"


def _fill(rng: Random) -> ChallengePart:
    source = rng.choice(SOURCES)
    names = {"orders": f"{source}_orders", "items": f"{source}_order_items", "refunds": f"{source}_refunds"}

    def hidden(edge_case: str, cases: Sequence[_Order]) -> HiddenDataset:
        return HiddenDataset(edge_case, _tables(rng, names, cases))

    return ChallengePart(
        statement=fill(_STATEMENT, names),
        starter_code=fill(_STARTER, names),
        expected_solution=fill(_SOLUTION, names),
        prepared_questions=tuple(fill(question, names) for question in _QUESTIONS),
        answer_points=_ANSWER_POINTS,
        content=SqlPartContent(
            visible_tables=_tables(rng, names, _VISIBLE),
            hidden_datasets=(
                hidden("several items and refunds of equal amounts in one order", _REPEATED),
                hidden("orders not paid, and a month with no other", _NOT_PAID),
                hidden("no refund at all, and orders with no items", _NO_REFUND),
                hidden("refunds made in a later month, and the same month of two years", _TWO_YEARS),
                hidden("refunds not paid yet, with no amount", _UNPAID_REFUNDS),
                hidden("every case together", (*_EVERY_CASE, *rng.choices(_EVERY_CASE, k=8))),
            ),
            row_order_matters=True,
        ),
    )


MONTHLY_REVENUE = Blueprint(blueprint_id="de-monthly-revenue", track=Track.DATA_ENGINEER, part=2, fill=_fill)
