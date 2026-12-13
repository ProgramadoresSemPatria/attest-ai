"""How a Blueprint's texts are filled.

Candidate-facing text is Portuguese; code, tables and columns are English. Texts are `Template` constants
apart from the code that draws the data, and `substitute` fails on a gap left unfilled.
"""

from string import Template


def fill(template: str, names: dict[str, str]) -> str:
    return Template(template).substitute(names)
