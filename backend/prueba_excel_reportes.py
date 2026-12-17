"""Todos los reportes se bajan como Excel con formato (ya no CSV).

    python prueba_excel_reportes.py            # prueba
    python prueba_excel_reportes.py muestra    # además deja ./muestra_*.xlsx para verlos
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
quiere_muestra = len(sys.argv) > 1 and sys.argv[1] == "muestra"


def check(nombre, ok, detalle=""):
    print(("  ✓ " if ok else "  ✗ ") + nombre + (f" · {detalle}" if detalle else ""))
    if not ok:
        fallas.append(nombre)


r0 = c.post("/api/auth/login", json={"email": "admin@lasparotas.mx", "password": "Reserva2026*"},
            headers={"X-Forwarded-For": "10.6.6.1"})
admin = {"Authorization": f"Bearer {r0.json()['access_token']}"}


def bajar(cuerpo, nombre_muestra=None):
    r = c.post("/api/exportar/excel", json=cuerpo, headers=admin)
    if quiere_muestra and nombre_muestra and r.status_code == 200:
        open(f"muestra_{nombre_muestra}.xlsx", "wb").write(r.content)
    return r


print("1. Ventas (una tabla, importes que llegan como texto)")
filas = [["Lunes 14 dic", "Reservas", "5600.00", "0.00", "0.00", "11200.00", "0.00", "5950.00", "22750.00"],
         ["Lunes 14 dic", "Tienda", "1200.5", "0", "0", "3845", "0", "0", "5045.5"],
         ["Martes 15 dic", "Reservas", 0, 100, 1850, 0, 0, 0, 1850]]
r = bajar({"archivo": "ventas-2026-12-14-a-2026-12-15.xlsx", "hoja": "Ventas", "bloques": [{
    "encabezado": ["Periodo", "Sección", "Efectivo MXN", "Dólares (USD)", "Dólares en MXN", "Tarjeta", "Transferencia", "Pago en línea", "Total"],
    "formatos": ["texto", "texto", "dinero", "decimal", "dinero", "dinero", "dinero", "dinero", "dinero"],
    "filas": filas}]}, "ventas")
check("Responde 200 y es .xlsx", r.status_code == 200 and "spreadsheetml" in r.headers["content-type"], r.text[:200])
check("Nombre de archivo .xlsx", 'filename="ventas-2026-12-14-a-2026-12-15.xlsx"' in r.headers["content-disposition"], r.headers["content-disposition"])
ws = load_workbook(BytesIO(r.content))["Ventas"]
check("Importe en texto pasa a número", ws["C2"].value == 5600 and isinstance(ws["C2"].value, (int, float)), repr(ws["C2"].value))
check("Decimales se conservan", ws["C3"].value == 1200.5, repr(ws["C3"].value))
check("Formato de dinero", ws["C2"].number_format == '"$"#,##0.00' and ws["I2"].number_format == '"$"#,##0.00')
check("Encabezado verde y fijo con filtros", ws["A1"].fill.fgColor.rgb.endswith("1F4E3D") and ws.freeze_panes == "A2" and ws.auto_filter.ref == "A1:I4")
check("Columnas con ancho útil", all(ws.column_dimensions[k].width >= 10 for k in "ABCDEFGHI"))

print("2. Reporte de tienda y finanzas (varios bloques, celdas con su propio formato)")
r = bajar({"archivo": "reporte-tienda.xlsx", "hoja": "Reporte de tienda", "bloques": [
    {"titulo": "Reporte de tienda · 2026-12-01 a 2026-12-17", "encabezado": ["Concepto", "Valor"], "negrita_primera": True,
     "filas": [["Ventas", {"v": 40, "f": "entero"}], ["Total", {"v": "8870.00", "f": "dinero"}], ["Margen", {"v": 35.5, "f": "porcentaje"}]]},
    {"titulo": "Por día", "encabezado": ["Fecha", "Ventas", "Total"], "formatos": ["texto", "entero", "dinero"], "filas": [["2026-12-16", 4, 845.5]]},
], }, "reporte")
wb = load_workbook(BytesIO(r.content)); ws = wb.active
valores = [[c_.value for c_ in fila] for fila in ws.iter_rows()]
check("Título, encabezado y datos en orden", valores[0][0].startswith("Reporte de tienda") and valores[1][:2] == ["Concepto", "Valor"] and valores[2][0] == "Ventas", str(valores[:4]))
check("Cada celda con su formato (entero / dinero / %)", ws["B3"].number_format == "#,##0" and ws["B4"].number_format == '"$"#,##0.00' and ws["B5"].number_format == '0.0"%"')
check("Bloques separados por una fila en blanco", valores[5] == [None, None] or all(v is None for v in valores[5]), str(valores[5]))
check("Hoja con nombre del reporte", ws.title == "Reporte de tienda")

print("3. Reglas")
r = bajar({"archivo": "../../etc/passwd", "hoja": "Ven/tas:[1]*?", "bloques": [{"encabezado": ["A"], "filas": [["x"]]}]})
check("Nombre de archivo limpio", r.status_code == 200 and ".." not in r.headers["content-disposition"] and "/" not in r.headers["content-disposition"].split("filename=")[1].strip('"'), r.headers.get("content-disposition", ""))
check("Nombre de hoja sin caracteres prohibidos", load_workbook(BytesIO(r.content)).active.title == "Ven tas  1   ", load_workbook(BytesIO(r.content)).active.title)
r = bajar({"archivo": "vacio", "bloques": [{"encabezado": ["A", "B"], "filas": []}]})
check("Sin filas baja solo el encabezado", r.status_code == 200 and len(list(load_workbook(BytesIO(r.content)).active.iter_rows())) == 1)
r = c.post("/api/exportar/excel", json={"archivo": "x", "bloques": []}, headers=admin)
check("Sin bloques se rechaza", r.status_code == 422, str(r.status_code))
r = c.post("/api/exportar/excel", json={"archivo": "x", "bloques": [{"encabezado": ["A"], "filas": [["x"]]}]})
check("Sin sesión no entra", r.status_code in (401, 403), str(r.status_code))

print()
if fallas:
    print("FALLAS:", fallas)
    sys.exit(1)
print("TODO BIEN")
