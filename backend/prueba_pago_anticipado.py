"""Pago anticipado: se cobra hoy una reserva de otro día; la llegada se registra después.

    python prueba_pago_anticipado.py
"""
import os
import subprocess
import sys
from datetime import timedelta

if os.path.exists("las_parotas.db"):
    os.remove("las_parotas.db")
subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, capture_output=True)
subprocess.run([sys.executable, "seed.py"], check=True, capture_output=True)

import logging
logging.disable(logging.INFO)
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.shared.tiempo import hoy  # noqa: E402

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
               headers={"X-Forwarded-For": f"10.9.2.{_n[0]}"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


ops = entrar("operaciones@lasparotas.mx")
rec = entrar("recepcion@lasparotas.mx")
adm = entrar("admin@lasparotas.mx")
D = hoy()
directo = next(h for h in c.get("/api/catalog/hotels", headers=ops).json() if h.get("is_direct"))
usadas = []


def salida(dia):
    libres = [s for s in c.get(f"/api/booking/availability?slot_date={dia}", headers=ops).json()["slots"]
              if s["status"] == "DISPONIBLE" and s["id"] not in usadas]
    usadas.append(libres[-1]["id"])
    return libres[-1]["id"]


def reservar(dia, n=4):
    d = {"tee_slot_id": salida(dia), "modality": "GRUPO", "holes": 18, "hotel_id": directo["id"],
         "holder_name": "Fernando Isla", "holder_email": "f@ejemplo.com", "booked_by_name": "Operación de Prueba",
         "players": [{"full_name": f"Jugador {i}", "age": 40, **({"is_holder": True} if i == 0 else {})} for i in range(n)]}
    r = c.post("/api/booking/reservations", json=d, headers=ops)
    assert r.status_code == 201, r.text[:200]
    return r.json()


def pagar(res, cuerpo, h=rec):
    return c.post(f"/api/checkin/{res['id']}/pago-anticipado", json=cuerpo, headers=h)


dia = (D + timedelta(days=5)).isoformat()
r1 = reservar(dia)
total = float(r1["total"])
print(f"Reserva {r1['folio']} para {dia}, total ${total}")

print("1. Validaciones")
x = pagar(r1, {"attended_by_name": "Recepcion de Prueba",
               "payments": [{"currency": "MXN", "amount": total - 100, "method": "EFECTIVO"}]})
check("No deja cobrar de menos (todo se cobra de una)", x.status_code in (409, 422), x.text[:120])
x = pagar(r1, {"attended_by_name": "Recepcion de Prueba",
               "payments": [{"currency": "MXN", "amount": total, "method": "TARJETA"}]})
check("La tarjeta exige débito o crédito", x.status_code in (409, 422), x.text[:120])

print("2. Cobro con tarjeta de débito")
x = pagar(r1, {"attended_by_name": "Recepcion de Prueba",
               "payments": [{"currency": "MXN", "amount": total, "method": "TARJETA", "card_type": "DEBITO"}]})
check("Cobra el total", x.status_code == 200, x.text[:200])
j = x.json()
check("Queda pagada, sin saldo", float(j["total_paid"]) == total and float(j["balance"]) == 0, str(j))
res = c.get(f"/api/booking/reservations/{r1['id']}", headers=rec).json()
check("La reserva sigue confirmada, sin llegada", res["status"] == "CONFIRMADA" and not any(p["arrived"] for p in res["players"]), res["status"])
check("La fecha de juego no cambió", str(res["slot_date"]) == dia, str(res["slot_date"]))

print("3. El dinero cuenta HOY")
resumen = c.get(f"/api/treasury/executive-summary?start={D}&end={D}", headers=adm)
check("Resumen del día responde", resumen.status_code == 200, resumen.text[:100])
tot = resumen.json()["totales"]["total"]
check("El pago aparece en las ventas de hoy", float(tot) >= total, str(tot))
caja = c.get("/api/treasury/cash/current", headers=rec).json()
check("Entra a la caja de hoy (tarjeta)", float(caja.get("card_mxn", 0)) >= total, str(caja)[:200])

print("4. No se cobra dos veces ni si es de hoy")
x = pagar(r1, {"attended_by_name": "Recepcion de Prueba",
               "payments": [{"currency": "MXN", "amount": 100, "method": "EFECTIVO"}]})
check("Ya pagada: no deja cobrar otra vez", x.status_code in (409, 422), x.text[:120])
rhoy = reservar(D.isoformat())
x = pagar(rhoy, {"attended_by_name": "Recepcion de Prueba",
                 "payments": [{"currency": "MXN", "amount": float(rhoy["total"]), "method": "EFECTIVO"}]})
check("Una reserva de hoy se cobra con la llegada, no por aquí", x.status_code in (409, 422), x.text[:120])

print("5. El día de juego solo falta la llegada")
from app.core.database import SessionLocal  # noqa: E402
from app.modules.booking.models import TeeSlot, Reservation  # noqa: E402
with SessionLocal() as db:
    libre = db.query(TeeSlot).filter(TeeSlot.slot_date == D, TeeSlot.id.notin_(usadas)).first()
    db.get(Reservation, r1["id"]).tee_slot_id = libre.id
    db.commit()
jug = c.get(f"/api/booking/reservations/{r1['id']}", headers=rec).json()["players"]
x = c.post(f"/api/checkin/{r1['id']}", json={
    "attended_by_name": "Recepcion de Prueba",
    "arrivals": [{"player_id": p["id"], "arrived": True} for p in jug], "payments": []}, headers=rec)
check("Registra la llegada sin cobrar de nuevo", x.status_code == 200 and x.json()["status"] == "EN_JUEGO", x.text[:200])

print("6. Con efectivo y cambio")
r2 = reservar((D + timedelta(days=6)).isoformat())
t2 = float(r2["total"])
x = pagar(r2, {"attended_by_name": "Recepcion de Prueba",
               "payments": [{"currency": "MXN", "amount": t2 + 100, "method": "EFECTIVO"}]})
check("Efectivo de más: calcula el cambio", x.status_code == 200 and float(x.json()["change_mxn"]) == 100, x.text[:160])

print()
print("TODO BIEN" if not fallas else f"FALLÓ: {fallas}")
sys.exit(1 if fallas else 0)
