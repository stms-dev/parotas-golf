"""Excel del inventario de la tienda: una hoja ordenada, lista para filtrar e imprimir."""
from decimal import Decimal
from io import BytesIO
from typing import List


def inventario_excel(productos: List, iva_pct: Decimal) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Inventario"

    columnas = [
        ("Código", 16), ("Descripción", 42), ("Categoría", 16), ("Marca", 16), ("Talla", 9),
        ("Costo", 12), ("Precio (con IVA)", 14), ("Precio sin IVA", 14),
        ("Tienda", 9), ("Bodega", 9), ("Merma", 9), ("Total", 9),
        ("Mínimo", 9), ("Máximo", 9), ("Comprar", 10), ("Activo", 9),
    ]
    ws.append([c for c, _ in columnas])
    tasa = Decimal(1) + Decimal(iva_pct) / Decimal(100)

    for p in productos:
        sin_iva = round(float(Decimal(p.precio) / tasa), 2) if p.precio is not None else None
        ws.append([
            str(p.codigo), p.descripcion, p.categoria, p.marca or "", p.talla or "",
            float(p.costo), float(p.precio) if p.precio is not None else None, sin_iva,
            p.existencia, p.existencia_bodega, p.merma_total, p.existencia_total,
            p.minimo, p.maximo, p.compra_sugerida, "Sí" if p.activo else "No",
        ])

    # Encabezado
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E3D")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 32

    fino = Side(style="thin", color="D9D9D9")
    ambar = PatternFill("solid", fgColor="FFF2B3")
    gris = Font(color="8C8C8C")
    for fila in ws.iter_rows(min_row=2):
        for c in fila:
            c.border = Border(bottom=fino)
            c.alignment = Alignment(vertical="center")
        fila[0].number_format = "@"  # el código es texto: Excel no lo vuelve 7.5E+12
        for i in (5, 6, 7):
            fila[i].number_format = '"$"#,##0.00'
        for i in range(8, 15):
            fila[i].alignment = Alignment(horizontal="center", vertical="center")
        fila[15].alignment = Alignment(horizontal="center", vertical="center")
        if fila[14].value:  # hay que comprar
            fila[14].fill = ambar
            fila[14].font = Font(bold=True)
        if fila[15].value == "No":
            for c in fila:
                c.font = gris

    for i, (_, ancho) in enumerate(columnas, 1):
        ws.column_dimensions[get_column_letter(i)].width = ancho
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columnas))}{max(ws.max_row, 1)}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:1"

    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()
