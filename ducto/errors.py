"""Errores del motor. La CLI los muestra como una línea, sin stack trace."""

from __future__ import annotations


class DuctoError(Exception):
    """Base de los errores esperables de ducto."""


class ConfigError(DuctoError):
    """Perfil, variable de entorno o secreto faltante o inválido."""


class SpecError(DuctoError):
    """Uno o más YAML de `pipelines/` no son válidos."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


class SchemaContractError(DuctoError):
    """El lote no cumple el contrato de esquema del source."""


class SourceError(DuctoError):
    """Falla al leer una fuente o al hablar con el almacenamiento o el catálogo."""
