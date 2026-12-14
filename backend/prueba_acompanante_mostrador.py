"""Acompañantes que se agregan en el mostrador: $800 cada uno, con nombre, sin ocupar lugar.

    python prueba_acompanante_mostrador.py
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
               headers={"X-Forwarded-For": f"10.9.3.{_n[0]}"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


ops = entrar("operaciones@lasparotas.mx")
rec = entrar("recepcion@lasparotas.mx")
D = hoy()
directo = next(h for h in c.get("/api/catalog/hotels", headers=ops).json() if h.get("is_direct"))
usadas = []


def salida(dia):
    libres = [s for s in c.get(f"/api/booking/availability?slot_date={dia}", headers=ops).json()["slots"]
              if s["status"] == "DISPONIBLE" and s["id"] not in usadas]
    usadas.append(libres[-1]["id"])
    return libres[-1]["id"]


def reservar(dia, n=2, acomp=0):
    d = {"tee_slot_id": salida(dia), "modality": "PARTIDA_ABIERTA", "holes": 18, "hotel_id": directo["id"],
         "holder_name": "Fernando Isla", "holder_email": "f@ejemplo.com", "booked_by_name": "Operación de Prueba",
         "players": [{"full_name": f"Jugador {i}", "age": 40, **({"is_holder": True} if i == 0 else {})} for i in range(n)],
         "companions": [{"full_name": f"Acompañante {i + 1}"} for i in range(acomp)]}
    r = c.post("/api/booking/reservations", json=d, headers=ops)
    assert r.status_code == 201, r.text[:200]
    return r.json()


def checkin(res, extra, pagar):
    cuerpo = {"attended_by_name": "Recepcion de Prueba",
              "arrivals": [{"player_id": p["id"], "arrived": True} for p in res["players"]],
              "companion_arrivals": [{"companion_id": a["id"], "arrived": True} for a in res.get("companions", [])],
              "payments": [{"currency": "MXN", "amount": pagar, "method": "EFECTIVO"}] if pagar else [],
              **extra}
    return c.post(f"/api/checkin/{res["id"]}", json=cuerpo, headers=rec)


def leer(res):
    return c.get(f"/api/booking/reservations/{res['id']}", headers=rec).json()


dia = (D + timedelta(days=3)).isoformat()

print("1. Reserva sin acompañantes, se suman 2 en el mostrador")
r1 = reservar(dia, n=2)
base = float(r1["total"])
ocupado_antes = next(s for s in c.get(f"/api/booking/availability?slot_date={dia}", headers=ops).json()["slots"]
                     if s["id"] == r1["tee_slot_id"])["occupied"]
x = checkin(r1, {"companions_added": [{"full_name": "Ana Lopez"}, {"full_name": "Beto Ruiz"}]}, base + 1600)
check("El check-in cobra con los 2 acompañantes", x.status_code == 200, x.text[:300])
res = leer(r1)
check("Quedan 2 acompañantes con nombre", sorted(a["full_name"] for a in res["companions"]) == ["Ana Lopez", "Beto Ruiz"],
      str([a["full_name"] for a in res["companions"]]))
check("Quedan marcados como llegados", all(a["arrived"] for a in res["companions"]))
check("El total sube $1,600", abs(float(res["total"]) - (base + 1600)) < 0.01, f"{base} -> {res['total']}")
lineas = [s for s in res["services"] if s["service_code"] == "ACOMPANANTE"]
check("Una línea de acompañante, 2 x $800", len(lineas) == 1 and lineas[0]["quantity"] == 2
      and float(lineas[0]["total"]) == 1600.0, str(lineas))
ocupado_despues = next(s for s in c.get(f"/api/booking/availability?slot_date={dia}", headers=ops).json()["slots"]
                       if s["id"] == r1["tee_slot_id"])["occupied"]
check("No ocupan lugar en la salida", ocupado_antes == ocupado_despues, f"{ocupado_antes} -> {ocupado_despues}")
check("Queda pagada completa", float(res["total_paid"]) >= float(res["total"]) - 0.01, str(res["total_paid"]))

print("2. Reserva que ya trae 1 acompañante, se suma otro")
r2 = reservar(dia, n=2, acomp=1)
base2 = float(r2["total"])
x = checkin(r2, {"companions_added": [{"full_name": "Carla Mena"}]}, base2 + 800)
check("Cobra el nuevo", x.status_code == 200, x.text[:300])
res2 = leer(r2)
lineas2 = [s for s in res2["services"] if s["service_code"] == "ACOMPANANTE"]
check("Quedan 2 acompañantes en total", len(res2["companions"]) == 2, str(len(res2["companions"])))
check("Sigue una sola línea, ahora x2", len(lineas2) == 1 and lineas2[0]["quantity"] == 2, str(lineas2))
check("El total sube $800 (el que ya venía no se cobra doble)", abs(float(res2["total"]) - (base2 + 800)) < 0.01, f"{base2} -> {res2['total']}")

print("3. Reglas")
r3 = reservar(dia, n=2)
x = checkin(r3, {"companions_added": [{"full_name": ""}]}, 0)
check("Sin nombre no pasa", x.status_code == 422, str(x.status_code))
x = checkin(r3, {"companions_added": [{"full_name": f"Persona {i}"} for i in range(9)]}, 0)
check("Más de 8 no pasa", x.status_code == 422, str(x.status_code))
x = checkin(r3, {}, float(r3["total"]))
check("Sin acompañantes todo sigue igual", x.status_code == 200, x.text[:200])
check("Y no se crea línea de acompañante",
      not [s for s in leer(r3)["services"] if s["service_code"] == "ACOMPANANTE"])

print()
if fallas:
    print("FALLAS:", fallas)
    sys.exit(1)
print("TODO BIEN")
