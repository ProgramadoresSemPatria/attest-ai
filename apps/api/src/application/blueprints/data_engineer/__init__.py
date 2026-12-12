"""The Data Engineer Blueprints and the scenario their parts share.

Each part's starter code runs and gives a wrong result, as the scenario says: a new Blueprint keeps that.
"""

from random import Random

from src.application.blueprints.data_engineer.common import fill
from src.application.blueprints.data_engineer.current_customers import CURRENT_CUSTOMERS
from src.application.blueprints.data_engineer.monthly_revenue import MONTHLY_REVENUE

BLUEPRINTS = (CURRENT_CUSTOMERS, MONTHLY_REVENUE)

_SCENARIO = """\
A $company é uma empresa fictícia que vende $product pela internet para todo o Brasil. Você acabou de entrar \
no time de dados. Os números que a diretoria recebe não batem com os dos sistemas de origem, e o problema \
está nas consultas que montam os relatórios. Em cada parte você recebe uma consulta que roda, mas dá o \
resultado errado, e as regras que ela deveria seguir."""

_COMPANIES = (
    "Aroeira Azul",
    "Bem-te-vi Norte",
    "Cajuína Digital",
    "Farol de Barro",
    "Ipê Quadrado",
    "Jangada Nove",
    "Lua de Juta",
    "Maré Mansa Sul",
    "Pedra Violeta",
    "Trilho Verde",
)
_PRODUCTS = (
    "artigos de papelaria",
    "bicicletas e peças",
    "café em grãos",
    "ferramentas",
    "instrumentos musicais",
    "livros usados",
    "móveis",
    "plantas e vasos",
)


def scenario(rng: Random) -> str:
    return fill(_SCENARIO, {"company": rng.choice(_COMPANIES), "product": rng.choice(_PRODUCTS)})
