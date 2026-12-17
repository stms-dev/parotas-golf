"""El inventario de la tienda se baja como Excel de verdad, ordenado y con formato.

    python prueba_inventario_excel.py            # prueba
    python prueba_inventario_excel.py muestra    # además deja el archivo en ./inventario_muestra.xlsx
"""
import os
import subprocess
import sys
from io import BytesIO

if os.path.exists("las_parotas.db"):
    os.remove("las_parotas.db")
subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, capture_output=True)
subprocess.run([sys.executable, "seed.py"], check=True, capture_output=True)

import logging
logging.disable(logging.INFO)
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)
fallas = []


def check(nombre, ok, detalle=""):
    print(("  ✓ " if ok else "  ✗ ") + nombre + (f" · {detalle}" if detalle else ""))
    if not ok:
        fallas.append(nombre)


def entrar(correo, n):
    r = c.post("/api/auth/login", json={"email": correo, "password": "Reserva2026*"},
               headers={"X-Forwarded-For": f"10.5.5.{n}"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


admin = entrar("admin@lasparotas.mx", 1)
muestra = [
    ("7501086543210", "AGUA EMBOTELLADA", "Accesorios", "EPURA", "600ML", 9.25, 25, 12, 0, 24, 6),
    ("7501055307906", "BOTANA PAPAS ORIGINAL", "Accesorios", "PRINGLES", "35G", 20, 43.1, 8, 4, 10, 20),
    ("5810400751", "BEBIDA REHIDRATANTE NARANJA", "Accesorios", "GATORADE", "600ML", 18, 43.1, 0, 0, 6, 12),
    ("2000", "GUANTE DURASOFT LADIES", "Golf", "FOOTJOY", "MEDIUM", 351, 850, 3, 6, 4, 8),
    ("SIN-PRECIO-1", "PRODUCTO SIN PRECIO", "Golf", None, None, 100, None, 1, 0, 0, 0),
]
ids = []
for cod, desc, cat, marca, talla, costo, precio, tienda, bodega, minimo, maximo in muestra:
    r = c.post("/api/tienda/productos", headers=admin, params={"atendio": "Prueba"}, json={
        "codigo": cod, "descripcion": desc, "categoria": cat, "marca": marca, "talla": talla,
        "costo": costo, "precio": precio, "minimo": minimo, "maximo": maximo,
        "existencia_inicial": tienda, "bodega_inicial": bodega})
    assert r.status_code == 201, r.text[:300]
    ids.append(r.json()["id"])

print("1. Descarga")
r = c.post("/api/tienda/productos/exportar", json={"ids": ids}, headers=admin)
check("Responde 200", r.status_code == 200, r.text[:200] if r.status_code != 200 else "")
check("Es un .xlsx", r.headers["content-type"].startswith("application/vnd.openxmlformats"))
check("Con nombre del día", "inventario-tienda-" in r.headers.get("content-disposition", "") and ".xlsx" in r.headers.get("content-disposition", ""))
if len(sys.argv) > 1 and sys.argv[1] == "muestra":
    open("inventario_muestra.xlsx", "wb").write(r.content)

wb = load_workbook(BytesIO(r.content))
ws = wb["Inventario"]
filas = list(ws.iter_rows(values_only=True))
encabezado = list(filas[0])
print("2. Contenido")
check("Una fila por producto", len(filas) - 1 == len(ids), str(len(filas) - 1))
check("Encabezados en español", encabezado[:3] == ["Código", "Descripción", "Categoría"] and "Precio sin IVA" in encabezado, str(encabezado))
datos = {f[0]: f for f in filas[1:]}
agua = datos["7501086543210"]
check("El código largo queda como texto", isinstance(agua[0], str) and ws.cell(2, 1).number_format == "@")
check("Precio sin IVA = precio / 1.16", abs(agua[7] - round(25 / 1.16, 2)) < 0.01, str(agua[7]))
check("Sin precio queda vacío", datos["SIN-PRECIO-1"][6] is None and datos["SIN-PRECIO-1"][7] is None)
check("Total = tienda + bodega", agua[11] == agua[8] + agua[9], f"{agua[8]}+{agua[9]}={agua[11]}")
check("Marca vacía no sale como 'None'", datos["SIN-PRECIO-1"][3] in ("", None))
print("3. Formato")
check("Encabezado fijo al desplazarse", ws.freeze_panes == "C2")
check("Tiene filtros", ws.auto_filter.ref is not None and ws.auto_filter.ref.startswith("A1:P"))
check("Costo y precios como dinero", ws.cell(2, 6).number_format == '"$"#,##0.00' and ws.cell(2, 7).number_format == '"$"#,##0.00')
check("Encabezado verde con letra blanca", ws.cell(1, 1).fill.fgColor.rgb.endswith("1F4E3D") and ws.cell(1, 1).font.bold)
check("Hoja lista para imprimir (horizontal)", ws.page_setup.orientation == "landscape")

print("4. Solo lo que se ve en pantalla")
r2 = c.post("/api/tienda/productos/exportar", json={"ids": ids[:2]}, headers=admin)
check("Con 2 productos baja 2 filas", len(list(load_workbook(BytesIO(r2.content))["Inventario"].iter_rows())) == 3)
r3 = c.post("/api/tienda/productos/exportar", json={"ids": []}, headers=admin)
check("Sin productos baja solo el encabezado", r3.status_code == 200 and len(list(load_workbook(BytesIO(r3.content))["Inventario"].iter_rows())) == 1)
r4 = c.post("/api/tienda/productos/exportar", json={"ids": ids})
check("Sin sesión no entra", r4.status_code in (401, 403), str(r4.status_code))

print()
if fallas:
    print("FALLAS:", fallas)
    sys.exit(1)
print("TODO BIEN")
