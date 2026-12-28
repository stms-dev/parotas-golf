"""Lo que de una reserva va por cuenta de una cuponera.

Ese dinero entró cuando se vendió la cuponera: la reserva solo aparta lugares,
así que en finanzas no cuenta ni como venta, ni como cobro, ni como pendiente.
"""
from app.shared.money import ZERO, money


def _metodo(pago) -> str:
    return str(getattr(pago.method, "value", pago.method))


def cubierto_por_cuponera(r):
    pagos = [p for p in r.payments if not p.is_voided and p.replay_id is None]
    canjeado = money(sum((p.neto_mxn for p in pagos if _metodo(p) == "CUPONERA"), start=ZERO))
    if canjeado > ZERO:
        return canjeado
    if not r.cuponera_id:
        return ZERO
    # Apartada y todavía sin canjear: el Green Fee se pagará con pases. Si al
    # final lo pagaron con dinero, ese dinero sí cuenta.
    green_fee = money(r.total) - money(sum((money(s.total) for s in r.services), start=ZERO))
    pagado = money(sum((p.neto_mxn for p in pagos), start=ZERO))
    return money(max(min(green_fee, money(r.total) - pagado), ZERO))


def venta_de(r):
    """El total de la reserva sin lo que cubre una cuponera."""
    return money(money(r.total) - cubierto_por_cuponera(r))


def es_cobro_en_dinero(pago) -> bool:
    return not pago.is_voided and _metodo(pago) != "CUPONERA"
