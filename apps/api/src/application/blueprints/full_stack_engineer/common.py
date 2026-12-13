"""What the Full Stack Engineer Blueprints share, their scenario included.

Each part's starter code works when everything goes right and fails in production, as the scenario says: a new
Blueprint keeps that. No part uses a package, the DOM, a clock or the network: what the code depends on is an
argument, and the tests give it a fake one (BR-002).
"""

import json
from collections.abc import Mapping
from random import Random

from src.application.blueprints.text import fill
from src.application.dto.challenge import SourceFile


def literals(values: Mapping[str, object]) -> dict[str, str]:
    """Each value as the TypeScript literal that gives it back, ready to fill a gap."""
    return {name: json.dumps(value, ensure_ascii=False) for name, value in values.items()}


def test_file(name: str, setup: str, body: str, names: dict[str, str]) -> SourceFile:
    """One Vitest file: the drawn data in `setup`, then the tests of one or more cases."""
    return SourceFile(f"{name}.test.ts", fill(f"{setup}\n{body}", names))


_SCENARIO = """\
A $company é uma empresa fictícia que mantém o site e a API que outras empresas usam para atender os \
próprios clientes: lojas, clínicas, teatros e hospedagens. Você acabou de entrar no time que cuida da API, \
escrita em TypeScript. O código atual funciona quando tudo dá certo, mas em produção chegam pedidos \
errados, uma pessoa vê os dados de outra e a rede cai no meio de uma operação. Em cada parte você recebe um \
módulo que roda, mas confia demais em quem chama, e as regras que ele deveria seguir. \
Nenhum teste usa rede ou banco de verdade."""

_COMPANIES = (
    "Andorinha Sistemas",
    "Araucária Web",
    "Bem-te-vi Digital",
    "Cajuína Softwares",
    "Dunas Tecnologia",
    "Ipê Dezessete",
    "Jangada Online",
    "Lobo-Guará Apps",
    "Mirante do Sul",
    "Rio de Dentro",
)


def scenario(rng: Random) -> str:
    return fill(_SCENARIO, {"company": rng.choice(_COMPANIES)})
