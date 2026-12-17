"""Excel genérico para todos los reportes que se descargan.

Cada pantalla manda sus datos en bloques (título, encabezado, filas) y aquí se
arma un .xlsx de verdad: encabezado verde, dinero con formato, columnas del
ancho justo y listo para filtrar o imprimir. Así ningún reporte depende de cómo
tenga configurado el separador de listas el Excel de cada computadora, que es lo
que hacía que un CSV se abriera todo en una sola columna.
"""
from io import BytesIO
from typing import Any, Dict, List, Optional

VERDE = "1F4E3D"
FORMATOS = {
    "dinero": '"$"#,##0.00',
    "entero": "#,##0",
    "decimal": "#,##0.00",
    "porcentaje": '0.0"%"',
    "texto": "@",
}
NUMERICOS = {"dinero", "entero", "decimal", "porcentaje"}


def _numero(valor: Any) -> Any:
    """Los importes llegan a veces como texto ('1200.00'): se vuelven número."""
    if isinstance(valor, bool) or valor is None:
        return valor
    if isinstance(valor, (int, float)):
        return valor
    try:
        n = float(str(valor).replace(",", "").replace("$", "").strip())
    except ValueError:
        return valor
    return int(n) if n.is_integer() and "." not in str(valor) else n


def libro_excel(hoja: str, bloques: List[Dict[str, Any]]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = (hoja or "Reporte")[:31].translate({ord(c): " " for c in '[]:*?/\\'})
    fino = Side(style="thin", color="D9D9D9")
    anchos: Dict[int, int] = {}
    primera_con_encabezado: Optional[int] = None
    ultimo_encabezado: Optional[int] = None
    max_cols = 1

    def medir(col: int, valor: Any) -> None:
        largo = len(str(valor)) if valor is not None else 0
        anchos[col] = max(anchos.get(col, 0), min(largo, 48))

    for i, b in enumerate(bloques):
        if i > 0:
            ws.append([])
        if b.get("titulo"):
            ws.append([b["titulo"]])
            f = ws.max_row
            ws.cell(f, 1).font = Font(bold=True, size=13, color=VERDE)
        enc = b.get("encabezado") or []
        formatos = b.get("formatos") or []
        if enc:
            ws.append(enc)
            f = ws.max_row
            ultimo_encabezado = f
            primera_con_encabezado = primera_con_encabezado or f
            for c in ws[f]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor=VERDE)
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.row_dimensions[f].height = 28
            for j, t in enumerate(enc, 1):
                medir(j, t)
            max_cols = max(max_cols, len(enc))
        for fila in b.get("filas") or []:
            celdas = []
            for j, valor in enumerate(fila):
                fmt = formatos[j] if j < len(formatos) else None
                if isinstance(valor, dict):  # {"v": 12.5, "f": "porcentaje"}
                    fmt = valor.get("f", fmt)
                    valor = valor.get("v")
                if fmt in NUMERICOS:
                    valor = _numero(valor)
                    if valor == "":
                        valor = None
                elif fmt == "texto" and valor is not None:
                    valor = str(valor)
                celdas.append((valor, fmt))
            ws.append([v for v, _ in celdas])
            f = ws.max_row
            for j, (valor, fmt) in enumerate(celdas, 1):
                c = ws.cell(f, j)
                c.border = Border(bottom=fino)
                c.alignment = Alignment(vertical="center")
                if fmt in FORMATOS:
                    c.number_format = FORMATOS[fmt]
                if fmt in NUMERICOS and not enc:
                    c.alignment = Alignment(horizontal="right", vertical="center")
                if b.get("negrita_primera") and j == 1:
                    c.font = Font(bold=True)
                medir(j, valor)
            max_cols = max(max_cols, len(celdas))

    for col in range(1, max_cols + 1):
        ws.column_dimensions[get_column_letter(col)].width = max(10, min(anchos.get(col, 10) + 3, 50))
    if len(bloques) == 1 and primera_con_encabezado == 1:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(max_cols)}{max(ws.max_row, 1)}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    if ultimo_encabezado == 1:
        ws.print_title_rows = "1:1"

    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()
