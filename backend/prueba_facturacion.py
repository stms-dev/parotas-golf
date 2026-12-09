"""Formato de facturación: los renglones cuadran con Ventas totales y el Excel sale completo.

    python prueba_facturacion.py
"""
import io
import os
import subprocess
import sys
from datetime import timedelta
from decimal import Decimal

if os.path.exists("las_parotas.db"):
    os.remove("las_parotas.db")
subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, capture_output=True)
subprocess.run([sys.executable, "seed.py"], check=True, capture_output=True)

import logging
logging.disable(logging.INFO)
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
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
               headers={"X-Forwarded-For": f"10.9.1.{_n[0]}"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


adm = entrar("admin@lasparotas.mx")
ops = entrar("operaciones@lasparotas.mx")
rec = entrar("recepcion@lasparotas.mx")
D = hoy()
dia = (D + timedelta(days=2)).isoformat()
directo = next(h for h in c.get("/api/catalog/hotels", headers=ops).json() if h.get("is_direct"))
usadas = []


def salida():
    libres = [s for s in c.get(f"/api/booking/availability?slot_date={dia}", headers=ops).json()["slots"]
              if s["status"] == "DISPONIBLE" and s["id"] not in usadas]
    usadas.append(libres[0]["id"])
    return libres[0]["id"]


def reservar(n, folio=None, modalidad="GRUPO"):
    d = {"tee_slot_id": salida(), "modality": modalidad, "holes": 18, "hotel_id": directo["id"],
         "holder_name": "Roberto Salinas", "holder_email": "roberto@ejemplo.com",
         "booked_by_name": "Operación de Prueba",
         "players": [{"full_name": f"Jugador Uno {i}", "age": 40, **({"is_holder": True} if i == 0 else {})} for i in range(n)]}
    if folio:
        d["cuponera_folio"] = folio
    r = c.post("/api/booking/reservations", json=d, headers=ops)
    assert r.status_code == 201, r.text[:200]
    return r.json()


def llegada(res, pagos):
    jug = c.get(f"/api/booking/reservations/{res['id']}", headers=rec).json()["players"]
    cuerpo = {"attended_by_name": "Recepcion de Prueba",
              "arrivals": [{"player_id": p["id"], "arrived": True} for p in jug], "payments": pagos}
    return c.post(f"/api/checkin/{res['id']}", json=cuerpo, headers=rec)


print("\n1. Se arma el día: cuponera, reserva con cuponera, reserva con tarjeta, efectivo con cambio, tienda y replay")
cp = c.post("/api/cuponeras", json={
    "titular_nombre": "Roberto Salinas", "pases_total": 10, "hoyos_18": True, "hoyos_9": False,
    "precio_total": "9000", "precio_lista": "12000", "vence_el": (D + timedelta(days=90)).isoformat(),
    "correo": None, "pagada": True, "pago_referencia": "SPEI 1"}, headers=ops).json()
a = reservar(4, cp["folio"])
jug = c.get(f"/api/booking/reservations/{a['id']}", headers=rec).json()["players"]
c.post(f"/api/checkin/{a['id']}/cuponera", json={"cuponera_folio": cp["folio"], "player_ids": [p["id"] for p in jug[:3]],
                                                 "attended_by_name": "Laura Pérez"}, headers=rec)
precio = Decimal(jug[0]["rate_applied"])
r = llegada(a, [{"currency": "MXN", "amount": str(precio + Decimal("100")), "method": "EFECTIVO"}])
check("Reserva con cuponera: el 4.º paga en efectivo y se le da cambio", r.status_code == 200, r.text[:120])
b = reservar(2, modalidad="PARTIDA_ABIERTA")
tot_b = Decimal(c.get(f"/api/checkin/{b['id']}/account", headers=rec).json()["total"]) if False else None
cuenta = c.get(f"/api/booking/reservations/{b['id']}", headers=rec).json()
tot_b = Decimal(cuenta["total"])
r = llegada(b, [{"currency": "MXN", "amount": str(tot_b), "method": "TARJETA", "card_type": "CREDITO", "reference": "V-1"}])
check("Reserva de 2 pagada con tarjeta", r.status_code == 200 and r.json()["status"] == "EN_JUEGO", r.text[:120])
r = c.get(f"/api/checkin/{b['id']}/replay-slots", headers=rec)
libre = r.json()[0]["id"] if r.status_code == 200 and r.json() else None
r = c.post(f"/api/checkin/{b['id']}/replay", json={"tee_slot_id": libre, "attended_by_name": "Laura Pérez",
           "payments": [{"currency": "MXN", "amount": "1200", "method": "TARJETA", "card_type": "CREDITO"}]}, headers=rec) if libre else None
check("Replay cobrado", bool(r) and r.status_code == 200, (r.text[:120] if r else "sin salida libre"))
prod = c.get("/api/tienda/productos", headers=rec).json()
p0 = next(p for p in prod if Decimal(p["precio"]) > 0)
r = c.post("/api/tienda/ventas", json={"lineas": [{"producto_id": p0["id"], "cantidad": 2}],
           "pagos": [{"metodo": "EFECTIVO", "monto": str(Decimal(p0["precio"]) * 2 + 50)}], "atendio": "Laura Pérez"}, headers=rec)
check("Venta de Tienda con cambio", r.status_code == 201, r.text[:120])

print("\n1b. Débito o crédito")
r = c.post("/api/tienda/ventas", json={"lineas": [{"producto_id": p0["id"], "cantidad": 1}],
           "pagos": [{"metodo": "TARJETA", "monto": p0["precio"]}], "atendio": "Laura Pérez"}, headers=rec)
check("Tienda: tarjeta sin elegir débito/crédito se rechaza", r.status_code == 422, r.text[:100])
r = c.post("/api/tienda/ventas", json={"lineas": [{"producto_id": p0["id"], "cantidad": 1}],
           "pagos": [{"metodo": "TARJETA", "tipo_tarjeta": "DEBITO", "monto": p0["precio"]}], "atendio": "Laura Pérez"}, headers=rec)
check("Tienda: tarjeta de débito se cobra", r.status_code == 201, r.text[:100])
c_ = {"currency": "MXN", "amount": "100", "method": "TARJETA"}
r = c.post(f"/api/checkin/{b['id']}/replay", json={"tee_slot_id": libre or 0, "attended_by_name": "Laura Pérez", "payments": [c_]}, headers=rec)
check("Check-in: tarjeta sin tipo se rechaza", r.status_code == 422, r.text[:100])

print("\n2. Los totales cuadran con Ventas totales")
q = {"start": D.isoformat(), "end": D.isoformat()}
ventas = c.get("/api/treasury/sales-breakdown", params=q, headers=ops).json()["totales"]["general"]
f = c.get("/api/treasury/facturacion", params={**q, "limite": 200}, headers=ops)
check("Operaciones consulta la facturación", f.status_code == 200, f.text[:100])
f = f.json()
check("El total de facturación = el total de Ventas totales", Decimal(f["total"]) == Decimal(ventas["total"]),
      f"facturación {f['total']} · ventas {ventas['total']}")
filas = f["filas"]
check("Hay renglones de cada tipo", {x["concepto"] for x in filas} >= {"Green Fee", "Cuponera", "Replay"} and
      any(x["concepto"] in ("Pro Shop", "Alimentos y bebidas") for x in filas), str(sorted({x["concepto"] for x in filas})))
check("El renglón de la cuponera es $9,000", any(x["concepto"] == "Cuponera" and Decimal(x["total"]) == 9000 for x in filas))
check("Solo se factura el jugador no cubierto por la cuponera",
      sum(int(x["cantidad"]) for x in filas if x["folio"] == a["folio"]) == 1)
check("Subtotal + IVA = Total en cada renglón", all(
    Decimal(x["subtotal"]) - Decimal(x["descuento"]) + Decimal(x["iva"]) == Decimal(x["total"]) for x in filas))
check("El efectivo va sin el cambio", sum(Decimal(x["total"]) for x in filas if x["folio"] == a["folio"]) == precio)
check("El resumen suma los renglones", Decimal(f["total"]) == sum(Decimal(x["total"]) for x in filas))
chico = c.get("/api/treasury/facturacion", params={**q, "limite": 3}, headers=ops).json()
check("El límite recorta la vista previa, no los totales", len(chico["filas"]) == 3 and chico["total"] == f["total"])

print("\n2b. El producto sale con su detalle, como en Tienda")
tienda = [x for x in filas if x["concepto"] in ("Pro Shop", "Alimentos y bebidas")]
check("El producto de Tienda trae marca/talla si existen", all(x["producto"] for x in tienda) and
      any(" · " in x["producto"] for x in tienda) or not any((p0.get("marca") or p0.get("talla")) for p0 in [p0]),
      str([x["producto"] for x in tienda]))

print("\n3. El Excel")
r = c.get("/api/treasury/facturacion/excel", params=q, headers=ops)
check("Descarga un .xlsx", r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
      and ".xlsx" in r.headers["content-disposition"], r.headers.get("content-disposition"))
wb = load_workbook(io.BytesIO(r.content))
ws = wb["Cobros"]
cab = [x.value for x in ws[1]]
check("Las 14 columnas del formato, en orden", cab == ["Fecha", "Cliente", "Concepto", "Producto", "Cantidad", "Precio", "Subtotal",
      "Descuento", "IVA", "Otros impuestos", "Total", "Método de pago", "Folio", "Estatus"], str(cab))
check("Una fila por renglón + el total", ws.max_row == len(filas) + 2, f"{ws.max_row}")
check("Trae las hojas Resumen por día y Notas", {"Resumen por día", "Notas"} <= set(wb.sheetnames))

print("\n3b. Ventas y avance (acumulado, con detalle)")
c.post("/api/cuponeras", json={
    "titular_nombre": "Cliente Pendiente", "pases_total": 4, "hoyos_18": True, "hoyos_9": False,
    "precio_total": "3000", "precio_lista": "4000", "vence_el": (D + timedelta(days=90)).isoformat(),
    "correo": None, "pagada": False}, headers=ops)
from app.core.database import SessionLocal  # noqa: E402
from app.modules.booking.models import Reservation  # noqa: E402
b2 = reservar(2, modalidad="PARTIDA_ABIERTA")
with SessionLocal() as _s:
    _s.query(Reservation).filter(Reservation.id == b2["id"]).update({"status": "CONFIRMADA"})
    _s.commit()
av = c.get("/api/treasury/executive-summary", params=q, headers=adm).json()["avance"]
fi = {x["concepto"]: x for x in av["filas"]}
cu = fi["Cuponeras"]
check("Cuponeras: solo la pagada (10 pases · $9,000)", (cu["vendido"]["cantidad"], cu["vendido"]["monto"]) == (10, 9000), str(cu["vendido"]))
check("Cuponeras: 3 pases usados = $2,700; faltan 7 = $6,300", (cu["utilizado"]["cantidad"], cu["utilizado"]["monto"], cu["por_utilizar"]["cantidad"], cu["por_utilizar"]["monto"]) == (3, 2700, 7, 6300))
check("Solo la cuponera pagada sale en el detalle", len(cu["detalle"]) == 1, str([d["nombre"] for d in cu["detalle"]]))
pcb = av["por_cobrar"]
check("Por cobrar incluye la cuponera sin pagar ($3,000)", any(x["tipo"] == "Cuponera" and x["monto"] == 3000 for x in pcb["detalle"]), str(pcb))
check("Por cobrar incluye la reserva confirmada sin pagar", any(x["tipo"] == "Reserva" and x["folio"] == b2["folio"] and x["monto"] > 0 for x in pcb["detalle"]), str(pcb))
check("Por cobrar: el total es la suma de su detalle", pcb["monto"] == sum(x["monto"] for x in pcb["detalle"]) and pcb["cantidad"] == len(pcb["detalle"]))
gf = fi["Green Fee"]
check("Green Fee: la reserva confirmada sin pagar NO cuenta (está en por cobrar)", gf["por_utilizar"]["cantidad"] == 0, str(gf["por_utilizar"]))
check("Green Fee no repite al jugador cubierto por cuponera (1 de la reserva con cuponera + 2 ya pagados)",
      gf["vendido"]["cantidad"] == 1 + 2, str(gf["vendido"]))
check("Replay: $1,200 todo utilizado", fi["Replay"]["vendido"]["monto"] == 1200 and fi["Replay"]["por_utilizar"]["monto"] == 0, str(fi.get("Replay")))
tie = [x for k, x in fi.items() if k.startswith("Tienda")]
check("Tienda: $480 + la venta con tarjeta, todo utilizado, con su producto en el detalle", sum(x["vendido"]["monto"] for x in tie) == 480 + float(p0["precio"]) and all(x["por_utilizar"]["monto"] == 0 for x in tie) and all(x["detalle"] for x in tie))
check("Vendido = utilizado + por utilizar, en cada fila y en el total",
      all(x["vendido"]["monto"] == x["utilizado"]["monto"] + x["por_utilizar"]["monto"] for x in av["filas"]) and
      av["total"]["vendido"] == av["total"]["utilizado"] + av["total"]["por_utilizar"], str(av["total"]))
check("Los detalles suman lo mismo que su concepto", all(sum(d["vendido"]["monto"] for d in x["detalle"]) == x["vendido"]["monto"] for x in av["filas"]))

print("\n4. Permisos y fechas")
check("Recepción no ve la facturación", c.get("/api/treasury/facturacion", params=q, headers=rec).status_code == 403)
check("Recepción no baja el Excel", c.get("/api/treasury/facturacion/excel", params=q, headers=rec).status_code == 403)
check("El administrador sí", c.get("/api/treasury/facturacion", params=q, headers=adm).status_code == 200)
check("Fechas al revés: error", c.get("/api/treasury/facturacion", params={"start": D.isoformat(), "end": (D - timedelta(days=1)).isoformat()}, headers=ops).status_code in (400, 422))
vacio = c.get("/api/treasury/facturacion", params={"start": "2020-01-01", "end": "2020-01-02"}, headers=ops).json()
check("Un periodo sin cobros sale vacío, no falla", vacio["renglones"] == 0 and vacio["filas"] == [])
r = c.get("/api/treasury/facturacion/excel", params={"start": "2020-01-01", "end": "2020-01-02"}, headers=ops)
check("Y su Excel también se descarga", r.status_code == 200 and len(load_workbook(io.BytesIO(r.content))["Cobros"]["A"]) == 1)

print("\n5. Método de pago con débito/crédito")
filas = c.get("/api/treasury/facturacion", params={**q, "limite": 200}, headers=ops).json()["filas"]
metodos = {x["metodo"] for x in filas}
check("Aparece «Tarjeta de crédito» (check-in)", "Tarjeta de crédito" in metodos, str(metodos))
check("Aparece «Tarjeta de débito» (Tienda)", "Tarjeta de débito" in metodos, str(metodos))

print("\n" + ("TODO BIEN" if not fallas else f"FALLARON {len(fallas)}: {fallas}"))
sys.exit(1 if fallas else 0)
