"""What the AI Engineer Blueprints share, their scenario included.

Each part's starter code works for a well-behaved model and fails for a real one, as the scenario says: a new
Blueprint keeps that. No part calls a real model: the tests give the code a fake one (BR-002).
"""

from collections.abc import Mapping
from random import Random

from src.application.blueprints.text import fill
from src.application.dto.challenge import SourceFile

# Read-only for the candidate, beside the contract of each part.
FAKE_MODEL = SourceFile(
    "fake_model.py",
    '''\
"""Modelo falso usado pelos testes. Só leitura."""


class FakeModel:
    """Devolve as respostas dadas, em ordem, e guarda os prompts que recebeu em `prompts`.

    Uma resposta que é uma exceção é levantada, como faria um modelo fora do ar.
    """

    def __init__(self, *answers: str | Exception) -> None:
        self.answers = answers
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        assert len(self.prompts) <= len(self.answers), "o modelo foi chamado vezes demais"
        answer = self.answers[len(self.prompts) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer
''',
)


def literals(values: Mapping[str, object]) -> dict[str, str]:
    """Each value as the Python literal that gives it back, ready to fill a gap in a test file."""
    return {name: repr(value) for name, value in values.items()}


def test_file(name: str, setup: str, body: str, names: dict[str, str]) -> SourceFile:
    """One pytest file: the drawn data in `setup`, then the tests of one or more cases."""
    return SourceFile(f"test_{name}.py", fill(f"{setup}\n\n{body}", names))


_SCENARIO = """\
A $company é uma empresa fictícia que cuida do atendimento ao cliente de outras empresas: lojas, clínicas, \
seguradoras e agências de viagem. Você acabou de entrar no time que usa um modelo de linguagem para ler as \
mensagens e responder às dúvidas. O código atual funciona quando o modelo se comporta bem, mas em produção \
ele responde fora do formato e inventa informação. Em cada parte você recebe um módulo em Python que roda, \
mas confia demais no modelo, e as regras que ele deveria seguir. Nenhum teste chama um modelo de verdade."""

_COMPANIES = (
    "Balaio Digital",
    "Caju Atende",
    "Coreto Sete",
    "Fala Mandacaru",
    "Girassol Norte",
    "Maritaca Azul",
    "Pitanga Onze",
    "Rede Sabiá-Mirim",
    "Varanda Clara",
    "Vento de Agosto",
)


def scenario(rng: Random) -> str:
    return fill(_SCENARIO, {"company": rng.choice(_COMPANIES)})
