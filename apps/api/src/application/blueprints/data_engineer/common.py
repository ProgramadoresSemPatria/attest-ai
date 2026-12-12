"""What the Data Engineer Blueprints share."""

from string import Template

# Candidate-facing text is Portuguese; code, tables and columns are English. Texts are `Template` constants
# apart from the code that draws the data, and `substitute` fails on a gap left unfilled.

# Prefix of a part's tables, drawn for each part.
SOURCES = (
    "app",
    "checkout",
    "commerce",
    "crm",
    "erp",
    "legacy",
    "market",
    "online",
    "portal",
    "retail",
    "shop",
    "site",
    "store",
    "web",
)


def fill(template: str, names: dict[str, str]) -> str:
    return Template(template).substitute(names)
