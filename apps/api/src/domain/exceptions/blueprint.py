class BlueprintCatalogError(Exception):
    """The catalog cannot build a challenge for a track: a part has no Blueprint (BR-002). Internal."""


class InvalidFilledPart(Exception):
    """A Blueprint filled a part that breaks BR-002 or BR-006. Internal: never shown to a client as is."""
