"""Part 1: a language model's raw text into validated data, asking again when it is invalid."""

from dataclasses import dataclass
from random import Random

from src.application.blueprints.ai_engineer.common import FAKE_MODEL, literals, test_file
from src.application.blueprints.text import fill
from src.application.dto.blueprint import Blueprint
from src.application.dto.challenge import ChallengePart, PythonPartContent, SourceFile
from src.domain.value_objects.track import Track

_STATEMENT = """\
A função $function recebe a mensagem de um cliente e um modelo de linguagem, e devolve um $record com os \
dados da mensagem. O modelo é uma função que recebe um prompt e devolve texto. Esse texto nem sempre vem \
certo: corrija solution.py para só devolver dados conferidos. Os tipos e os limites estão em contract.py.

1. Ler a resposta
- A resposta é o primeiro objeto JSON completo que aparece no texto. Pode haver texto ou uma cerca de \
código em volta, e chaves soltas que não formam um JSON são ignoradas.
- As chaves category, $level, summary e $code são obrigatórias. Chaves a mais são ignoradas.

2. Conferir os valores
- category é um dos textos de CATEGORIES. Diferença de maiúsculas e espaços nas pontas são aceitos, e o \
valor guardado é o da lista.
- $level é um número inteiro de 1 a MAX_LEVEL. O texto "1" e o valor true são inválidos.
- summary é um texto. Tire os espaços das pontas; depois disso ele precisa ter de 1 a MAX_SUMMARY \
caracteres.
- $code é null ou um código que aparece na mensagem do cliente, escrito igual. Se não aparece, o modelo \
inventou, e a resposta é inválida.
- Nunca troque um valor inválido por um valor padrão.

3. Perguntar de novo
- Se a resposta é inválida, chame o modelo outra vez, até MAX_CALLS chamadas no total. Na primeira resposta \
válida, pare.
- Todo prompt contém a mensagem do cliente, sem mudanças. A partir da segunda chamada, contém também o texto \
exato da última resposta recusada, para o modelo corrigir.
- Se nenhuma resposta for válida, levante InvalidModelOutput.
- Um erro levantado pelo próprio modelo, como uma falha de rede, não é uma resposta inválida: deixe passar, \
sem chamar de novo.

Você pode usar a biblioteca padrão e o Pydantic 2."""

_CONTRACT = '''\
"""Tipos e limites desta parte. Só leitura."""

from collections.abc import Callable
from dataclasses import dataclass

# Recebe o prompt e devolve o texto da resposta.
Model = Callable[[str], str]

CATEGORIES = $categories
MAX_LEVEL = $max_level
MAX_SUMMARY = $max_summary
MAX_CALLS = $max_calls


@dataclass(frozen=True)
class $record:
    """Não confere nada: os valores já chegam aqui conferidos."""

    category: str
    $level: int
    summary: str
    $code: str | None


class InvalidModelOutput(Exception):
    """Nenhuma das chamadas deu uma resposta válida."""
'''

_STARTER = """\
import json

from contract import CATEGORIES, $record, Model


def $function(message: str, model: Model) -> $record:
    # Código em uso hoje: funciona quando o modelo responde só com o JSON certo.
    prompt = (
        "Leia a mensagem do cliente e responda com um JSON com as chaves category, $level, summary e $code. "
        f"category é um destes valores: {', '.join(CATEGORIES)}.\\n\\n{message}"
    )
    answer = json.loads(model(prompt))
    return $record(
        category=answer["category"],
        $level=answer["$level"],
        summary=answer["summary"],
        $code=answer["$code"],
    )
"""

_SOLUTION = """\
import json

from contract import (
    CATEGORIES,
    MAX_CALLS,
    MAX_LEVEL,
    MAX_SUMMARY,
    $record,
    InvalidModelOutput,
    Model,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Answer(BaseModel):
    model_config = ConfigDict(strict=True, str_strip_whitespace=True)

    category: str
    $level: int = Field(ge=1, le=MAX_LEVEL)
    summary: str = Field(min_length=1, max_length=MAX_SUMMARY)
    $code: str | None

    @field_validator("category")
    @classmethod
    def _known(cls, value: str) -> str:
        known = value.lower()
        if known not in CATEGORIES:
            raise ValueError("categoria fora da lista")
        return known


def $function(message: str, model: Model) -> $record:
    prompt = _prompt(message)
    for _ in range(MAX_CALLS):
        raw = model(prompt)
        try:
            return _read(raw, message)
        except ValueError:  # o ValidationError do Pydantic é um ValueError
            prompt = _retry_prompt(message, raw)
    raise InvalidModelOutput("nenhuma resposta válida")


def _read(raw: str, message: str) -> $record:
    answer = _Answer.model_validate(_first_object(raw))
    if answer.$code is not None and answer.$code not in message:
        raise ValueError("código inventado")
    return $record(**answer.model_dump())


def _first_object(text: str) -> object:
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            return decoder.raw_decode(text, start)[0]
        except json.JSONDecodeError:
            start = text.find("{", start + 1)
    raise ValueError("nenhum objeto JSON")


def _prompt(message: str) -> str:
    return (
        "Leia a mensagem do cliente e responda só com um objeto JSON com estas chaves:\\n"
        f"- category: um destes valores: {', '.join(CATEGORIES)}\\n"
        f"- $level: número inteiro de 1 a {MAX_LEVEL}\\n"
        f"- summary: resumo com até {MAX_SUMMARY} caracteres\\n"
        "- $code: o código citado na mensagem, ou null se não houver\\n\\n"
        f"Mensagem do cliente:\\n{message}"
    )


def _retry_prompt(message: str, raw: str) -> str:
    return f"{_prompt(message)}\\n\\nEsta resposta foi recusada. Corrija:\\n{raw}"
"""

# The drawn data of one test file. `answer` gives the right answer with some values changed.
_SETUP = """\
import json

import pytest
from contract import MAX_CALLS, MAX_LEVEL, MAX_SUMMARY, $record, InvalidModelOutput
from fake_model import FakeModel
from solution import $function

MESSAGE = $message
FIELDS = $fields
RIGHT = json.dumps(FIELDS, ensure_ascii=False)
EXPECTED = $record(**FIELDS)


def answer(**changes):
    return json.dumps({**FIELDS, **changes}, ensure_ascii=False)


def check_refused(wrong):
    model = FakeModel(wrong, RIGHT)
    assert $function(MESSAGE, model) == EXPECTED
    assert len(model.prompts) == 2, f"deveria recusar: {wrong}"
"""

_VISIBLE = """\
def test_the_answer_is_only_the_json():
    assert $function(MESSAGE, FakeModel(RIGHT)) == EXPECTED


def test_text_around_the_json():
    raw = f"Claro! Aqui está:\\n```json\\n{RIGHT}\\n```"
    assert $function(MESSAGE, FakeModel(raw)) == EXPECTED


def test_asks_again_when_the_answer_is_invalid():
    check_refused("Desculpe, não entendi a mensagem.")


def test_gives_up_after_the_last_call():
    model = FakeModel(*["Não sei."] * MAX_CALLS)
    with pytest.raises(InvalidModelOutput):
        $function(MESSAGE, model)
    assert len(model.prompts) == MAX_CALLS
"""

_FORMAT = """\
def test_the_first_complete_object_wins():
    for raw in (
        f"Segue o resultado.\\n```\\n{RIGHT}\\n```\\nPosso ajudar em algo mais?",
        f"Preenchi o modelo {{categoria, resumo}} assim: {RIGHT}",
        f"{RIGHT}\\nObs.: deixei {{nome}} de fora.",
        f"{RIGHT}\\nOutra leitura possível: {answer(summary='Outra leitura')}",
    ):
        assert $function(MESSAGE, FakeModel(raw)) == EXPECTED


def test_braces_inside_a_text():
    summary = "Cliente citou {kit} e um } solto"
    assert $function(MESSAGE, FakeModel(answer(summary=summary))).summary == summary


def test_a_truncated_object_is_refused():
    check_refused(RIGHT[: len(RIGHT) // 2])
    check_refused(RIGHT[:-1])
"""

_TYPES = """\
def test_a_number_of_the_wrong_type_is_refused():
    for wrong in (str(FIELDS["$level"]), True, None):
        check_refused(answer($level=wrong))


def test_a_number_out_of_range_is_refused():
    check_refused(answer($level=0))
    check_refused(answer($level=MAX_LEVEL + 1))


def test_both_limits_are_accepted():
    for level in (1, MAX_LEVEL):
        assert $function(MESSAGE, FakeModel(answer($level=level))).$level == level


def test_a_missing_key_is_refused():
    for missing in FIELDS:
        check_refused(json.dumps({key: value for key, value in FIELDS.items() if key != missing}))


def test_an_extra_key_is_ignored():
    assert $function(MESSAGE, FakeModel(answer(confidence=0.9))) == EXPECTED
"""

_CATEGORY = """\
def test_capitals_and_spaces_are_accepted():
    for written in (FIELDS["category"].upper(), f"  {FIELDS['category'].capitalize()} "):
        assert $function(MESSAGE, FakeModel(answer(category=written))) == EXPECTED


def test_a_category_out_of_the_list_is_refused():
    for wrong in ("other", "", FIELDS["category"] + "_2", None):
        check_refused(answer(category=wrong))
"""

_SUMMARY = """\
def test_the_summary_is_trimmed_before_it_is_measured():
    longest = "a" * MAX_SUMMARY
    for summary in (longest, f"  {longest}\\n"):
        assert $function(MESSAGE, FakeModel(answer(summary=summary))).summary == longest


def test_a_summary_too_long_is_refused():
    check_refused(answer(summary="a" * (MAX_SUMMARY + 1)))


def test_a_blank_summary_is_refused():
    check_refused(answer(summary=""))
    check_refused(answer(summary="   "))
"""

_CODE = """\
def test_an_invented_code_is_refused():
    check_refused(answer($code=$invented))


def test_a_message_with_no_code():
    message = "Perdi o papel com o número, mas preciso de ajuda com isso hoje."
    model = FakeModel(RIGHT, answer($code=None))
    assert $function(message, model) == $record(**{**FIELDS, "$code": None})
    assert len(model.prompts) == 2
"""

_CALLS = """\
def test_every_prompt_carries_what_the_model_needs():
    wrong = answer(category="other")
    model = FakeModel(wrong, RIGHT)
    $function(MESSAGE, model)
    assert all(MESSAGE in prompt for prompt in model.prompts)
    assert wrong in model.prompts[1]


def test_a_right_answer_in_the_last_call():
    model = FakeModel(*[answer(summary="")] * (MAX_CALLS - 1), RIGHT)
    assert $function(MESSAGE, model) == EXPECTED


def test_no_call_after_the_last_one():
    model = FakeModel(*[answer(summary="")] * MAX_CALLS, RIGHT)
    with pytest.raises(InvalidModelOutput):
        $function(MESSAGE, model)
    assert len(model.prompts) == MAX_CALLS


def test_an_error_of_the_model_goes_through():
    model = FakeModel(ConnectionError("modelo fora do ar"), RIGHT)
    with pytest.raises(ConnectionError):
        $function(MESSAGE, model)
    assert len(model.prompts) == 1
"""

# The last file repeats every case with other data, so one mistake fails 2 of the 7 files: the part is not
# solved (BR-007). A new case goes in both.
_HIDDEN = {
    "format": _FORMAT,
    "types": _TYPES,
    "category": _CATEGORY,
    "summary": _SUMMARY,
    "code": _CODE,
    "calls": _CALLS,
    "every_case": "\n\n".join((_FORMAT, _TYPES, _CATEGORY, _SUMMARY, _CODE, _CALLS)),
}

_QUESTIONS = (
    (
        "Quando a resposta vem inválida, $function pergunta de novo em vez de trocar o valor por um padrão, "
        "como a primeira categoria da lista. O que daria errado com o valor padrão, e qual é o custo de "
        "perguntar de novo?"
    ),
    (
        "Seu código recusa um $code que não aparece na mensagem. Que erros do modelo ainda passam por todas "
        "as suas checagens, e como você descobriria, em produção, com que frequência eles acontecem?"
    ),
)

_ANSWER_POINTS = (
    (
        (
            "O valor padrão esconde o erro: o dado errado entra no sistema como se fosse certo, e ninguém "
            "percebe."
        ),
        "Cada nova chamada custa tempo e dinheiro, e por isso existe um limite de chamadas.",
        (
            "Quando o limite acaba, o erro fica visível e o caso pode ir para uma pessoa ou para uma fila de "
            "revisão."
        ),
    ),
    (
        (
            "Passa o que tem formato certo e conteúdo errado: uma categoria válida que não é a da mensagem, "
            "um número mal avaliado ou um resumo que diz outra coisa."
        ),
        "Mede com uma amostra conferida por pessoas, comparando a resposta do modelo com a certa.",
        (
            "Acompanha em produção quantas respostas são recusadas e quantas chamadas cada mensagem gasta, "
            "e repete a medição quando o prompt ou o modelo muda."
        ),
    ),
)


@dataclass(frozen=True, slots=True, kw_only=True)
class _Sector:
    """`messages`: the customer's message with a gap for the code, its category and its summary."""

    function: str
    record: str
    level: str
    code: str
    prefix: str
    categories: tuple[str, ...]
    messages: tuple[tuple[str, str, str], ...]


_SECTORS = (
    _Sector(
        function="extract_ticket",
        record="Ticket",
        level="priority",
        code="order_code",
        prefix="PD",
        categories=("delivery", "exchange", "payment", "warranty"),
        messages=(
            ("Oi, o pedido $ref chegou com um item a menos.", "delivery", "Faltou um item na entrega"),
            ("Fui cobrado duas vezes pelo pedido $ref.", "payment", "Cobrança em dobro"),
            ("Quero trocar a blusa do pedido $ref.", "exchange", "Troca de uma blusa"),
            ("O fone do pedido $ref parou em um mês.", "warranty", "Fone parou de funcionar"),
        ),
    ),
    _Sector(
        function="extract_claim",
        record="Claim",
        level="severity",
        code="policy_code",
        prefix="AP",
        categories=("accident", "fire", "glass", "theft"),
        messages=(
            ("Bati o carro ontem. Minha apólice é a $ref.", "accident", "Batida de carro ontem"),
            ("Levaram minha moto na rua, apólice $ref.", "theft", "Moto furtada na rua"),
            ("Uma pedra trincou o para-brisa. Apólice $ref.", "glass", "Para-brisa trincado"),
            ("A cozinha pegou fogo. Apólice $ref.", "fire", "Incêndio na cozinha"),
        ),
    ),
    _Sector(
        function="extract_travel_request",
        record="TravelRequest",
        level="urgency",
        code="booking_code",
        prefix="RV",
        categories=("baggage", "cancellation", "refund", "seat"),
        messages=(
            ("Minha mala da reserva $ref não apareceu.", "baggage", "Mala extraviada"),
            ("Preciso cancelar a reserva $ref por doença.", "cancellation", "Cancelamento por doença"),
            ("Na reserva $ref, quero sentar com meu filho.", "seat", "Assento ao lado do filho"),
            ("Ainda espero o dinheiro da reserva $ref.", "refund", "Reembolso atrasado"),
        ),
    ),
    _Sector(
        function="extract_patient_request",
        record="PatientRequest",
        level="urgency",
        code="visit_code",
        prefix="CN",
        categories=("billing", "prescription", "results", "scheduling"),
        messages=(
            ("Posso passar a consulta $ref para a tarde?", "scheduling", "Mudança de horário"),
            ("O exame da consulta $ref ainda não saiu.", "results", "Resultado de exame atrasado"),
            ("A receita da consulta $ref venceu.", "prescription", "Renovação de receita"),
            ("O recibo da consulta $ref veio errado.", "billing", "Recibo com erro"),
        ),
    ),
)


def _sample(rng: Random, sector: _Sector, max_level: int) -> dict[str, str]:
    """A message, its right answer and a code that is not in it."""
    message, category, summary = rng.choice(sector.messages)
    code, invented = (f"{sector.prefix}-{number}" for number in rng.sample(range(1000, 10_000), 2))
    fields = {
        "category": category,
        sector.level: rng.randint(1, max_level),
        "summary": summary,
        sector.code: code,
    }
    return literals({"message": fill(message, {"ref": code}), "fields": fields, "invented": invented})


def _fill(rng: Random) -> ChallengePart:
    sector = rng.choice(_SECTORS)
    max_level = rng.randint(3, 9)
    categories = rng.sample(sector.categories, len(sector.categories))
    names = {
        "function": sector.function,
        "record": sector.record,
        "level": sector.level,
        "code": sector.code,
        **literals(
            {
                "categories": tuple(categories),
                "max_level": max_level,
                "max_summary": rng.randrange(50, 101, 5),
                "max_calls": rng.randint(2, 4),
            }
        ),
    }

    def test(name: str, body: str) -> SourceFile:
        return test_file(name, _SETUP, body, names | _sample(rng, sector, max_level))

    return ChallengePart(
        statement=fill(_STATEMENT, names),
        starter_code=fill(_STARTER, names),
        expected_solution=fill(_SOLUTION, names),
        prepared_questions=tuple(fill(question, names) for question in _QUESTIONS),
        answer_points=_ANSWER_POINTS,
        content=PythonPartContent(
            files=(SourceFile("contract.py", fill(_CONTRACT, names)), FAKE_MODEL),
            visible_tests=(test("examples", _VISIBLE),),
            hidden_tests=tuple(test(name, body) for name, body in _HIDDEN.items()),
        ),
    )


VALIDATED_EXTRACTION = Blueprint(
    blueprint_id="ai-validated-extraction", track=Track.AI_ENGINEER, part=1, fill=_fill
)
