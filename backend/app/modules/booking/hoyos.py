"""Por qué hoyo sale cada reserva (regla del campo).

En un mismo horario no salen más de cinco personas por hoyo. Hasta cinco van por
el hoyo 1. De 6 a 9, cuatro por el 1 y el resto por el 10; 10 son 5 y 5. Se
respeta el orden en que se apartó: quien llegó primero conserva el hoyo 1.
"""
from sqlalchemy.orm import object_session

from app.modules.booking.repository import ReservationRepository

POR_HOYO = 5


def repartir(tamanos):
    """[personas de cada reserva] -> [(en el hoyo 1, en el hoyo 10) o None]."""
    libre1 = libre10 = POR_HOYO
    salida = []
    for n in tamanos:
        if n <= libre1:
            a, b = n, 0
        elif n <= libre10:
            a, b = 0, n
        elif n <= libre1 + libre10:
            # Tabla del campo: de 6 a 9 salen cuatro por el 1; 10 son 5 y 5.
            a = min(libre1, 5 if n >= 10 else 4)
            b = n - a
            if b > libre10:
                a, b = n - libre10, libre10
        else:
            salida.append(None)
            continue
        libre1 -= a
        libre10 -= b
        salida.append((a, b))
    return salida


def hoyos_de_salida(reserva, idioma: str = "es"):
    """Texto para la reserva y su correo, o None si no aplica."""
    db = object_session(reserva)
    modalidad = str(getattr(reserva.modality, "value", reserva.modality))
    if db is None or not reserva.tee_slot_id or modalidad == "PRACTICA" or not reserva.players:
        return None
    vivas = sorted(
        ReservationRepository(db).active_reservations_in_slot(reserva.tee_slot_id),
        key=lambda r: r.id,
    )
    vivas = [r for r in vivas if str(getattr(r.modality, "value", r.modality)) != "PRACTICA"]
    ids = [r.id for r in vivas]
    if reserva.id not in ids:
        return None
    parte = repartir([len(r.players) for r in vivas])[ids.index(reserva.id)]
    if parte is None:
        return None
    a, b = parte
    if idioma == "en":
        def gente(n):
            return f"{n} player" + ("" if n == 1 else "s")
        if a and b:
            return f"{gente(a)} start on hole 1 and {gente(b)} on hole 10"
        return f"Start on hole {1 if a else 10}"
    def gente(n):
        return f"{n} persona" + (" sale" if n == 1 else "s salen")
    if a and b:
        return f"{gente(a)} en el hoyo 1 y {gente(b)} en el hoyo 10"
    return f"Salida en el hoyo {1 if a else 10}"
