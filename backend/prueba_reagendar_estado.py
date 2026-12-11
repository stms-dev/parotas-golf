"""Reagendar una reserva pagada y corregir su estado a mano.

    python prueba_reagendar_estado.py
"""
import os
import subprocess
import sys
from datetime import datetime, timedelta
from unittest import mock

if os.path.exists("las_parotas.db"):
    os.remove("las_parotas.db")
subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, capture_output=True)
subprocess.run([sys.executable, "seed.py"], check=True, capture_output=True)

import logging
logging.disable(logging.INFO)
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.shared.tiempo import hoy  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.modules.booking.models import Reservation, TeeSlot  # noqa: E402

c = TestClient(app)
fallas = []
_n = [0]


def check(nombre, ok, detalle=""):
    print(("  ✓ " if ok else "  ✗ ") + nombre + (f" · {detalle}" if detalle else ""))
    if not ok:
        fallas.append(nombre)


def entrar(correo):
    _n[0] += 1
    r = c.post("/api/auth/login", json={"email": correo, "password": "Reserva2026*"},
               headers={"X-Forwarded-For": f"10.8.3.{_n[0]}"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


ops = entrar("operaciones@lasparotas.mx")
rec = entrar("recepcion@lasparotas.mx")
adm = entrar("admin@lasparotas.mx")
D = hoy()
directo = next(h for h in c.get("/api/catalog/hotels", headers=ops).json() if h.get("is_direct"))
usadas = []


def salida(dia, primera=False):
    libres = [s for s in c.get(f"/api/booking/availability?slot_date={dia}", headers=ops).json()["slots"]
              if s["status"] == "DISPONIBLE" and s["id"] not in usadas]
    s = libres[0] if primera else libres[-1]
    usadas.append(s["id"])
    return s["id"]


def reservar(dia, n=4, primera=False):
    d = {"tee_slot_id": salida(dia, primera), "modality": "GRUPO", "holes": 18, "hotel_id": directo["id"],
         "holder_name": "Fernando Isla", "holder_email": "f@ejemplo.com", "booked_by_name": "Operación de Prueba",
         "players": [{"full_name": f"Jugador {i}", "age": 40, **({"is_holder": True} if i == 0 else {})} for i in range(n)]}
    r = c.post("/api/booking/reservations", json=d, headers=ops)
    assert r.status_code == 201, r.text[:200]
    return r.json()


def pagar(res):
    r = c.post(f"/api/checkin/{res['id']}/pago-anticipado", headers=rec, json={
        "attended_by_name": "Recepcion de Prueba",
        "payments": [{"currency": "MXN", "amount": float(res["total"]), "method": "TARJETA", "card_type": "DEBITO"}]})
    assert r.status_code == 200, r.text[:200]


def ver(res):
    return c.get(f"/api/booking/reservations/{res['id']}", headers=ops).json()


def cambiar_fecha(res, slot_id, h=ops):
    return c.post(f"/api/booking/reservations/{res['id']}/cambiar-fecha", json={"tee_slot_id": slot_id}, headers=h)


def cambiar_estado(res, estado, h, nota="Revisado con el personal"):
    return c.post(f"/api/booking/reservations/{res['id']}/cambiar-estado", json={"estado": estado, "nota": nota}, headers=h)


def dia_con(wd_fin):
    """Primer día (desde dentro de 5) que sea fin de semana (o no)."""
    for i in range(5, 40):
        d = D + timedelta(days=i)
        if (d.weekday() >= 5) == wd_fin:
            return d
    raise RuntimeError


entre_semana = dia_con(False)
if entre_semana.weekday() in (2,):  # miércoles: suele estar cerrado
    entre_semana += timedelta(days=1)
fin_semana = dia_con(True)
otro_entre_semana = entre_semana + timedelta(days=7)

print("1. Reagendar")
sinpagar = reservar(entre_semana.isoformat())
x = cambiar_fecha(sinpagar, salida(otro_entre_semana.isoformat()))
check("Sin pagar no se puede reagendar", x.status_code in (409, 422), x.text[:110])

r1 = reservar(entre_semana.isoformat())
pagar(r1)
viejo = ver(r1)["tee_slot_id"]
nuevo = salida(otro_entre_semana.isoformat())
x = cambiar_fecha(r1, nuevo, h=rec)
check("Recepción no puede reagendar", x.status_code == 403, str(x.status_code))
x = cambiar_fecha(r1, nuevo)
check("Pagada: se reagenda a un día de la misma tarifa", x.status_code == 200, x.text[:150])
v = ver(r1)
check("Misma reserva, misma fecha nueva, mismo folio", v["folio"] == r1["folio"] and v["tee_slot_id"] == nuevo, str(v["slot_date"]))
check("Sigue pagada", float(v["total_paid"]) == float(r1["total"]), str(v.get("total_paid")))
dispo = [s["id"] for s in c.get(f"/api/booking/availability?slot_date={entre_semana}", headers=ops).json()["slots"]
         if s["status"] == "DISPONIBLE"]
check("La salida anterior queda libre", viejo in dispo)
x = cambiar_fecha(r1, salida(otro_entre_semana.isoformat(), primera=True))
check("Solo una vez", x.status_code in (409, 422), x.text[:110])

r2 = reservar(entre_semana.isoformat())
pagar(r2)
x = cambiar_fecha(r2, salida(fin_semana.isoformat()))
check("Otra tarifa (entre semana → fin de semana): no deja", x.status_code in (409, 422), x.text[:130])

r3 = reservar((entre_semana + timedelta(days=1)).isoformat(), primera=True)
pagar(r3)
fecha3 = ver(r3)["slot_date"]
hora3 = ver(r3)["slot_time"] if "slot_time" in ver(r3) else "07:00:00"
with mock.patch("app.modules.booking.service.ahora_local",
                return_value=datetime.fromisoformat(f"{fecha3}T{hora3}") - timedelta(hours=5)):
    x = cambiar_fecha(r3, salida((entre_semana + timedelta(days=8)).isoformat()))
check("Con menos de 24 h de aviso: no deja", x.status_code in (409, 422), x.text[:110])

print("2. Cambiar estado")
def clonar_salida(db, original, dia):
    columnas = {k.key: getattr(original, k.key) for k in TeeSlot.__mapper__.column_attrs
                if k.key not in ("id", "created_at", "updated_at")}
    columnas.update(slot_date=dia, event_id=None, occupied=0)
    nueva = TeeSlot(**columnas)
    db.add(nueva)
    db.flush()
    return nueva.id


with SessionLocal() as db:
    modelo = db.query(TeeSlot).first()
    hoy_id = clonar_salida(db, modelo, D)
    pasado_id = clonar_salida(db, modelo, D - timedelta(days=3))
    db.commit()


def mover(res, slot_id, estado):
    with SessionLocal() as db:
        r = db.get(Reservation, res["id"])
        r.tee_slot_id = slot_id
        r.status = estado
        db.commit()


h1 = reservar((D + timedelta(days=6)).isoformat())
mover(h1, hoy_id, "NO_SHOW")
x = cambiar_estado(h1, "CONFIRMADA", rec, nota="x")
check("La nota es obligatoria (mínimo 3 letras)", x.status_code == 422, str(x.status_code))
x = cambiar_estado(h1, "EN_JUEGO", rec)
check("Un estado de a medias no se puede elegir", x.status_code == 422, str(x.status_code))
x = cambiar_estado(h1, "CONFIRMADA", rec)
check("Mismo día: recepción la regresa a confirmada", x.status_code == 200 and x.json()["status"] == "CONFIRMADA", x.text[:150])
check("La salida vuelve a quedar tomada", ver(h1)["status"] == "CONFIRMADA")

h2 = reservar((D + timedelta(days=7)).isoformat())
mover(h2, pasado_id, "NO_SHOW")
pagar_ok = True
# se paga por la vía de la base de datos: un cobro del día en que jugó
with SessionLocal() as db:
    from app.modules.billing.models import Payment
    from app.shared.enums import PaymentMethod
    ref = db.get(Reservation, h2["id"])
    db.add(Payment(reservation_id=ref.id, currency="MXN", amount=ref.total, exchange_rate_applied=1,
                   amount_mxn=ref.total, method=PaymentMethod.TARJETA, received_by_id=1,
                   paid_at=datetime.utcnow() - timedelta(days=3)))
    db.commit()
x = cambiar_estado(h2, "COMPLETADA", rec)
check("Otro día: recepción no puede", x.status_code in (403, 409, 422), x.text[:110])
x = cambiar_estado(h2, "COMPLETADA", ops)
check("Otro día: operaciones tampoco", x.status_code in (403, 409, 422), x.text[:110])
x = cambiar_estado(h2, "COMPLETADA", adm)
check("Otro día: el administrador sí (queda completada)", x.status_code == 200 and x.json()["status"] == "COMPLETADA", x.text[:150])
check("Los jugadores quedan marcados como que llegaron", all(p["arrived"] for p in ver(h2)["players"]))

h3 = reservar((D + timedelta(days=8)).isoformat())
mover(h3, pasado_id, "NO_SHOW")  # sin pago y de otro día
x = cambiar_estado(h3, "CONFIRMADA", adm)
check("No pagada y de otro día: solo consulta, ni el admin la edita", x.status_code in (409, 422), x.text[:130])

print()
print("TODO BIEN" if not fallas else f"FALLÓ: {fallas}")
sys.exit(1 if fallas else 0)
