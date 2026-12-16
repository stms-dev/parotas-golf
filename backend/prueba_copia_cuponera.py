"""Correo para copia en las cuponeras (CC visible, opcional, uno por cuponera).

    python prueba_copia_cuponera.py
"""
import os
import subprocess
import sys
from datetime import timedelta
from types import SimpleNamespace

if os.path.exists("las_parotas.db"):
    os.remove("las_parotas.db")
subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, capture_output=True)
subprocess.run([sys.executable, "seed.py"], check=True, capture_output=True)

import logging
logging.disable(logging.INFO)
from fastapi.testclient import TestClient  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.mailing.service import MailingService  # noqa: E402
from app.shared.tiempo import hoy  # noqa: E402

fallas = []


def check(nombre, ok, detalle=""):
    print(("  ✓ " if ok else "  ✗ ") + nombre + (f" · {detalle}" if detalle else ""))
    if not ok:
        fallas.append(nombre)


# --- 1. Cómo se arma el correo ---------------------------------------------
svc = MailingService.__new__(MailingService)
svc._piezas = lambda correo: ("texto", "<p>html</p>", None)
settings.MAIL_FROM = "club@ejemplo.com"


def correo(copia, para="cliente@ejemplo.com", cuponera=True):
    cup = SimpleNamespace(correo_copia=copia) if cuponera else None
    return SimpleNamespace(cuponera_id=7 if cuponera else None, cuponera=cup, to_email=para, subject="Su cuponera")


print("1. El correo que sale")
c = svc.cuerpo_resend(correo("  Copia@Ejemplo.com "))
check("Va en copia (CC), visible", c.get("cc") == ["Copia@Ejemplo.com"], str(c.get("cc")))
check("No va en copia oculta", "bcc" not in c)
check("El destinatario no cambia", c["to"] == ["cliente@ejemplo.com"])
check("Sin copia capturada: sale como antes", "cc" not in svc.cuerpo_resend(correo(None)))
check("Copia vacía: sale como antes", "cc" not in svc.cuerpo_resend(correo("   ")))
check("Si la copia es el mismo destinatario no se repite", "cc" not in svc.cuerpo_resend(correo("CLIENTE@ejemplo.com")))
check("Pase de partida (no cuponera): sin copia", "cc" not in svc.cuerpo_resend(correo("x@y.com", cuponera=False)))

# --- 2. Registro y edición por la API -------------------------------------
client = TestClient(app)
n = [0]


def entrar(mail):
    n[0] += 1
    r = client.post("/api/auth/login", json={"email": mail, "password": "Reserva2026*"},
                    headers={"X-Forwarded-For": f"10.7.1.{n[0]}"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


admin = entrar("admin@lasparotas.mx")
base = {"titular_nombre": "Brad Weatherill", "correo": "titular@ejemplo.com", "pases_total": 50,
        "precio_total": "100000", "vence_el": (hoy() + timedelta(days=365)).isoformat()}

print("2. Registro y edición")
r = client.post("/api/cuponeras", json={**base, "correo_copia": " otra@ejemplo.com "}, headers=admin)
check("Se registra con copia", r.status_code in (200, 201), r.text[:200])
cup = r.json()
check("Queda guardada sin espacios", cup.get("correo_copia") == "otra@ejemplo.com", str(cup.get("correo_copia")))

r = client.post("/api/cuponeras", json=base, headers=admin)
check("La copia es opcional: se registra sin ella", r.status_code in (200, 201) and r.json().get("correo_copia") is None, r.text[:200])

r = client.patch(f"/api/cuponeras/{cup['id']}", json={"correo_copia": "nueva@ejemplo.com", "nota_cambio": "Cambio de copia"}, headers=admin)
check("Se puede cambiar", r.status_code == 200 and r.json()["correo_copia"] == "nueva@ejemplo.com", r.text[:200])
r = client.patch(f"/api/cuponeras/{cup['id']}", json={"correo_copia": None, "nota_cambio": "Se quita la copia"}, headers=admin)
check("Se puede quitar", r.status_code == 200 and r.json()["correo_copia"] is None, r.text[:200])

print()
if fallas:
    print("FALLAS:", fallas)
    sys.exit(1)
print("TODO BIEN")
