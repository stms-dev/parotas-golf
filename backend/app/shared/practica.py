"""Temporada en que la zona de práctica está cerrada (pedido del campo)."""
from datetime import date

from app.core.exceptions import BusinessRuleError

# Ambos días incluidos. Fuera del rango se reserva como siempre.
CERRADA_DESDE = date(2026, 12, 27)
CERRADA_HASTA = date(2027, 1, 11)


def revisar_practica_abierta(dia) -> None:
    if dia and CERRADA_DESDE <= dia <= CERRADA_HASTA:
        raise BusinessRuleError(
            "La zona de práctica no está disponible del 27 de diciembre al 11 de enero"
        )
