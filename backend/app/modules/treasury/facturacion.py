"""Formato de facturación: lo cobrado, renglón por renglón, con IVA desglosado.

Es lo mismo que "Ventas totales" pero en el formato que pide quien factura:
una fila por concepto cobrado (Fecha, Cliente, Concepto, Producto, Cantidad,
Precio, Subtotal, Descuento, IVA, Otros impuestos, Total, Método de pago, Folio
y Estatus), listo para exportar a Excel.

Reglas que mantienen las cuentas cuadradas con "Ventas totales":
- Solo entra dinero **ya cobrado**, y se cuenta el día en que entró a caja (hora
  del campo). Los pagos anulados no cuentan; el efectivo va sin el cambio.
- Lo cubierto con una cuponera no es dinero nuevo: entró cuando se vendió la
  cuponera, que es su propio renglón.
- Los precios del sistema ya incluyen el IVA (16%). Aquí Precio y Subtotal van
  sin IVA, el IVA se desglosa y Total es lo que realmente se cobró.
- Para una reserva, los renglones salen de lo que se cobró: lo que hay de
  jugadores y servicios se reparte entre los pagos en orden. La suma de los
  renglones de un pago es siempre igual al pago.
"""
from __future__ import annotations

import io
import re
from collections import OrderedDict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.modules.billing.models import Payment
from app.modules.booking.models import Reservation
from app.modules.cuponeras.models import Cuponera
from app.modules.tienda.models import TiendaProducto, TiendaVenta
from app.modules.treasury.ventas import _fecha_local
from app.shared.money import ZERO, money

IVA = Decimal("0.16")
FACTOR = Decimal("1.16")
CENTAVO = Decimal("0.005")

MODALIDADES = {
    "PARTIDA_ABIERTA": "Partida abierta",
    "GRUPO": "En grupo",
    "PRACTICA": "Práctica",
    "INDIVIDUAL": "Individual",
}
CATEGORIAS = {"ADULTO": "Adulto", "INFANTIL": "Infantil"}
METODOS = {
    "PAGO_EN_LINEA": "Tarjeta (Stripe en línea)",
    "TARJETA": "Tarjeta (mostrador)",
    "TRANSFERENCIA": "Transferencia",
    "EFECTIVO": "Efectivo",
}
# En Tienda las bebidas y botanas se venden bajo «Accesorios»; se separan por
# nombre, igual que en el Excel que se venía haciendo a mano.
PALABRAS_ALIMENTOS = ("AGUA", "CERVEZA", "REFRESCO", "BOTANA", "CACAHUATE", "PAPAS", "TORCIDITO")

COLUMNAS = [
    "Fecha", "Cliente", "Concepto", "Producto", "Cantidad", "Precio", "Subtotal",
    "Descuento", "IVA", "Otros impuestos", "Total", "Método de pago", "Folio", "Estatus",
]


# --------------------------------------------------------------------- helpers
def _txt(valor) -> str:
    """Enum o texto, siempre como texto."""
    return str(valor.value if hasattr(valor, "value") else valor)


def _fila(*, fecha: date, cliente: str, concepto: str, producto: str, cantidad: int,
          total: Decimal, descuento: Decimal, metodo: str, folio: str,
          estatus: str = "Pagado", nota: str = "") -> Dict:
    """Un renglón. `total` y `descuento` llegan con IVA incluido, como en el sistema."""
    cantidad = max(int(cantidad or 1), 1)
    total = money(total)
    base = money(total / FACTOR)
    iva = total - base
    desc = money(descuento / FACTOR) if descuento else ZERO
    subtotal = base + desc
    return {
        "fecha": fecha, "cliente": cliente, "concepto": concepto, "producto": producto,
        "cantidad": cantidad, "precio": money(subtotal / cantidad), "subtotal": subtotal,
        "descuento": desc, "iva": iva, "otros_impuestos": ZERO, "total": total,
        "metodo": metodo, "folio": folio, "estatus": estatus, "nota": nota,
    }


TIPOS_DE_TARJETA = {"DEBITO": "débito", "CREDITO": "crédito", "PREPAGO": "prepago", "LINK": "Link"}


def _etiqueta_tarjeta(metodo: str, tipo: Optional[str]) -> str:
    """«Tarjeta de débito», «Tarjeta de crédito», «Pago en línea (crédito)»…

    Los cobros de antes del selector no traen tipo y se quedan «sin especificar».
    """
    palabra = TIPOS_DE_TARJETA.get(tipo or "")
    if metodo == "PAGO_EN_LINEA":
        return f"Pago en línea ({palabra})" if palabra else "Tarjeta (Stripe en línea)"
    return f"Tarjeta de {palabra}" if palabra else "Tarjeta (sin especificar)"


def _metodo(pago: Payment) -> str:
    metodo = _txt(pago.method)
    if metodo == "EFECTIVO" and _txt(pago.currency) == "USD":
        return "Efectivo (dólares)"
    if metodo in ("TARJETA", "PAGO_EN_LINEA"):
        return _etiqueta_tarjeta(metodo, getattr(pago, "tipo_tarjeta", None))
    return METODOS.get(metodo, metodo.replace("_", " ").capitalize())


# ------------------------------------------------------------------- reservas
def _lineas_de_reserva(r: Reservation) -> List[Dict]:
    """Lo que se debe de una reserva, por concepto, con IVA incluido."""
    modalidad = _txt(r.modality)
    paquete = MODALIDADES.get(modalidad, modalidad.replace("_", " ").capitalize())
    es_practica = modalidad == "PRACTICA"

    from app.modules.billing.cubierto import cubierto_por_cuponera

    cubierto = cubierto_por_cuponera(r)
    canjeados = any(getattr(p, "cuponera_uso_id", None) for p in r.players)
    agrupadas: "OrderedDict[tuple, Dict]" = OrderedDict()
    for p in r.players:
        # Apartada con cuponera y sin canjear todavía: tampoco se debe aquí.
        if cubierto > ZERO and not canjeados:
            continue
        # El jugador cubierto con cuponera no paga aquí: ya se cobró la cuponera.
        if getattr(p, "cuponera_uso_id", None):
            continue
        precio = money(p.rate_applied or 0)
        final = money(p.final_rate if p.final_rate is not None else precio)
        categoria = CATEGORIAS.get(_txt(p.category), _txt(p.category).capitalize())
        clave = ("Práctica" if es_practica else "Green Fee", f"{paquete} - {categoria}", precio, final)
        if clave not in agrupadas:
            agrupadas[clave] = {
                "concepto": clave[0], "producto": clave[1], "cantidad": 0,
                "total": ZERO, "descuento": ZERO,
            }
        g = agrupadas[clave]
        g["cantidad"] += 1
        g["total"] += final
        g["descuento"] += max(precio - final, ZERO)
    lineas = list(agrupadas.values())

    de_mostrador: List[Dict] = []
    for s in r.services:
        if (s.quantity or 0) <= 0:
            continue
        nombre = s.service.name if s.service else "Servicio"
        codigo = s.service.code if s.service else ""
        linea = {
            "concepto": "Práctica" if codigo == "PRACTICA" else "Servicio adicional",
            "producto": nombre, "cantidad": int(s.quantity),
            "total": money(s.total), "descuento": ZERO,
        }
        (de_mostrador if getattr(s, "added_at_counter", False) else lineas).append(linea)
    lineas += de_mostrador

    # El total de la reserva puede ser menor que la suma de los renglones
    # (código de descuento, PGA): esa diferencia es descuento.
    suma = sum((ln["total"] for ln in lineas), ZERO)
    debido = money(money(r.total or 0) - cubierto)
    if lineas and suma - debido > CENTAVO:
        extra = suma - debido
        lineas[0]["total"] -= extra
        lineas[0]["descuento"] += extra
    elif debido - suma > CENTAVO:
        lineas.append({
            "concepto": "Otros", "producto": "Otros cargos", "cantidad": 1,
            "total": debido - suma, "descuento": ZERO,
        })
    return [ln for ln in lineas if ln["total"] > 0]


def _filas_de_reserva(r: Reservation, en_rango) -> List[Dict]:
    """Los renglones de los pagos de una reserva que caen en el periodo."""
    pagos = sorted(
        (p for p in r.payments if not p.is_voided and p.replay_id is None and _txt(p.method) != "CUPONERA"),
        key=lambda p: (p.paid_at, p.id),
    )
    estatus_res = _txt(r.status)
    por_validar = estatus_res in ("CANCELADA", "NO_SHOW")
    nota = {
        "CANCELADA": "Reserva cancelada con cobro: ¿se reembolsó o se cambió por otra?",
        "NO_SHOW": "No se presentó: el cobro se queda por política, confirmar.",
    }.get(estatus_res, "")

    pendientes = [dict(ln) for ln in _lineas_de_reserva(r)]
    filas: List[Dict] = []
    for p in pagos:
        restante = p.neto_mxn
        dia = _fecha_local(p.paid_at)
        emitir = en_rango(dia)
        metodo = _metodo(p)

        def poner(ln: Dict, total: Decimal, descuento: Decimal, parcial: bool = False) -> None:
            if not emitir:
                return
            filas.append(_fila(
                fecha=dia, cliente=r.holder_name, concepto=ln["concepto"], producto=ln["producto"],
                cantidad=ln["cantidad"], total=total, descuento=descuento, metodo=metodo,
                folio=r.folio, estatus="Por validar" if por_validar else "Pagado",
                nota=(nota or ("Cobro parcial del renglón" if parcial else "")),
            ))

        while restante > CENTAVO and pendientes:
            ln = pendientes[0]
            if ln["total"] <= restante + CENTAVO:
                poner(ln, ln["total"], ln["descuento"])
                restante -= ln["total"]
                pendientes.pop(0)
            else:
                parte = restante / ln["total"]
                poner(ln, restante, money(ln["descuento"] * parte), parcial=True)
                ln["descuento"] = money(ln["descuento"] * (1 - parte))
                ln["total"] -= restante
                restante = ZERO
        if restante > CENTAVO:
            # Se cobró más de lo que dice el detalle de la reserva: se anota, no se pierde.
            poner({"concepto": "Otros", "producto": "Cobro sin detalle en la reserva", "cantidad": 1},
                  restante, ZERO)
    return filas


def _filas_de_replay(pago: Payment, dia: date) -> Dict:
    r = pago.reservation
    return _fila(
        fecha=dia, cliente=r.holder_name if r else "", concepto="Replay",
        producto="Replay · ronda extra de la partida", cantidad=1, total=pago.neto_mxn,
        descuento=ZERO, metodo=_metodo(pago), folio=r.folio if r else "",
    )


# --------------------------------------------------------------------- tienda
def _nombre_de_producto(linea, producto) -> str:
    """Producto con su detalle, como se ve en Tienda: «Cerveza Lata · Xxlager · 355 ml»."""
    nombre = linea.descripcion.title().replace("Marca:", "marca:")
    partes = [nombre]
    marca = (getattr(producto, "marca", None) or "").strip()
    talla = (getattr(producto, "talla", None) or "").strip()
    vacio = ("N/A", "NA", "-", "—")
    if marca.upper() in vacio:
        marca = ""
    if talla.upper() in vacio:
        talla = ""
    if marca and marca.lower() not in nombre.lower():
        partes.append(marca.title())
    if talla and talla.lower() not in nombre.lower():
        talla = re.sub(r"(?<=\d)\s*(ml|lt|l|kg|g|oz)\b", lambda m: " " + m.group(1).lower(), talla, flags=re.I)
        partes.append(talla if any(c.isdigit() for c in talla) else talla.title())
    return " · ".join(partes)


def _filas_de_tienda(v: TiendaVenta, productos: Dict) -> List[Dict]:
    lineas = [
        {
            "concepto": "Alimentos y bebidas"
            if any(w in l.descripcion.upper() for w in PALABRAS_ALIMENTOS) else "Pro Shop",
            "producto": _nombre_de_producto(l, productos.get(l.producto_id)),
            "cantidad": l.cantidad, "total": money(l.total), "descuento": ZERO,
        }
        for l in v.lineas
    ]
    suma = sum((ln["total"] for ln in lineas), ZERO)
    debido = money(v.total or 0)
    if lineas and suma - debido > CENTAVO:
        lineas[0]["total"] -= suma - debido
        lineas[0]["descuento"] += suma - debido
    metodos = []
    for pg in v.pagos:
        etiqueta = {"EFECTIVO": "Efectivo"}.get(pg.metodo) or (
            _etiqueta_tarjeta("TARJETA", pg.tipo_tarjeta) if pg.metodo == "TARJETA" else pg.metodo.capitalize()
        )
        if pg.metodo == "EFECTIVO" and pg.moneda == "USD":
            etiqueta = "Efectivo (dólares)"
        if etiqueta not in metodos:
            metodos.append(etiqueta)
    return [
        _fila(
            fecha=v.fecha, cliente=v.cliente or "Público en general", concepto=ln["concepto"],
            producto=ln["producto"], cantidad=ln["cantidad"], total=ln["total"],
            descuento=ln["descuento"], metodo=" + ".join(metodos) or "Efectivo", folio=v.folio,
        )
        for ln in lineas if ln["total"] > 0
    ]


# ------------------------------------------------------------------- consulta
def filas_de_facturacion(db: Session, inicio: date, fin: date) -> List[Dict]:
    """Todos los renglones cobrados entre dos fechas (incluyéndolas), en orden."""
    def en_rango(dia: date) -> bool:
        return inicio <= dia <= fin

    filas: List[Dict] = []

    # --- reservas: se trae un día de margen por lado, paid_at está en UTC
    desde = datetime.combine(inicio - timedelta(days=1), datetime.min.time())
    hasta = datetime.combine(fin + timedelta(days=2), datetime.min.time())
    pagos = db.execute(
        select(Payment).options(selectinload(Payment.reservation)).where(
            Payment.is_voided.is_(False), Payment.paid_at >= desde, Payment.paid_at < hasta
        )
    ).scalars().all()
    reservas: "OrderedDict[int, Reservation]" = OrderedDict()
    for p in pagos:
        if _txt(p.method) == "CUPONERA":
            continue
        dia = _fecha_local(p.paid_at)
        if not en_rango(dia):
            continue
        if p.replay_id is not None:
            filas.append(_filas_de_replay(p, dia))
        elif p.reservation is not None:
            reservas.setdefault(p.reservation.id, p.reservation)
    for r in reservas.values():
        filas += _filas_de_reserva(r, en_rango)

    # --- tienda
    ventas = db.execute(
        select(TiendaVenta).where(
            TiendaVenta.estado == "PAGADA", TiendaVenta.fecha >= inicio, TiendaVenta.fecha <= fin
        )
    ).scalars().all()
    ids = {l.producto_id for v in ventas for l in v.lineas}
    productos = {}
    if ids:
        productos = {p.id: p for p in db.execute(select(TiendaProducto).where(TiendaProducto.id.in_(ids))).scalars()}
    for v in ventas:
        filas += _filas_de_tienda(v, productos)

    # --- cuponeras: el dinero entra el día que se confirma el pago
    cuponeras = db.execute(
        select(Cuponera).where(
            Cuponera.pago_estado == "PAGADA", Cuponera.cancelada.is_(False),
            Cuponera.pagada_en >= desde, Cuponera.pagada_en < hasta,
        )
    ).scalars().all()
    for c in cuponeras:
        dia = _fecha_local(c.pagada_en)
        if not en_rango(dia):
            continue
        hoyos = 18 if c.hoyos_18 else 9
        filas.append(_fila(
            fecha=dia, cliente=(c.titular_nombre or "").replace(" | ", " / "), concepto="Cuponera",
            producto=f"Cuponera {c.pases_total} pases {hoyos} hoyos", cantidad=1,
            total=c.precio_total, descuento=ZERO,
            metodo="Efectivo" if c.pago_metodo == "EFECTIVO" else ("Factura Stripe" if c.pago_referencia else "Transferencia"), folio=c.folio,
        ))

    orden_concepto = {"Green Fee": 0, "Práctica": 1, "Servicio adicional": 2, "Replay": 3}
    filas.sort(key=lambda f: (f["fecha"], f["folio"], orden_concepto.get(f["concepto"], 9)))
    return filas


def resumen(filas: List[Dict]) -> Dict:
    def suma(campo: str) -> Decimal:
        return sum((f[campo] for f in filas), ZERO)

    return {
        "renglones": len(filas),
        "subtotal": str(suma("subtotal")),
        "descuento": str(suma("descuento")),
        "iva": str(suma("iva")),
        "total": str(suma("total")),
        "por_validar": sum(1 for f in filas if f["estatus"] == "Por validar"),
    }


def a_json(f: Dict) -> Dict:
    return {k: (v.isoformat() if isinstance(v, date) else str(v) if isinstance(v, Decimal) else v)
            for k, v in f.items()}


# ---------------------------------------------------------------------- Excel
def exportar_excel(filas: List[Dict], inicio: date, fin: date) -> bytes:
    """El Excel de facturación: «Cobros», «Resumen por día» y «Notas»."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Cobros"
    ws.append(COLUMNAS)
    ambar = PatternFill("solid", fgColor="FFF2B3")
    for f in filas:
        ws.append([
            f["fecha"].isoformat(), f["cliente"], f["concepto"], f["producto"], f["cantidad"],
            float(f["precio"]), float(f["subtotal"]), float(f["descuento"]), float(f["iva"]),
            float(f["otros_impuestos"]), float(f["total"]), f["metodo"], f["folio"], f["estatus"],
        ])
        if f["estatus"] == "Por validar":
            for celda in ws[ws.max_row]:
                celda.fill = ambar
    n = ws.max_row
    for fila in ws.iter_rows(min_row=2):
        for i in (5, 6, 7, 8, 9):
            fila[i].number_format = '$#,##0.00'
        fila[10].number_format = '$#,##0.00'
    if filas:
        ws.append(["Total", "", "", "", "", "", f"=SUM(G2:G{n})", f"=SUM(H2:H{n})",
                   f"=SUM(I2:I{n})", f"=SUM(J2:J{n})", f"=SUM(K2:K{n})"])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
            if 7 <= c.column <= 11:
                c.number_format = '$#,##0.00'
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E3D")
        c.alignment = Alignment(vertical="center")
    for i, w in enumerate([11, 34, 20, 48, 9, 12, 12, 11, 12, 10, 13, 24, 11, 12], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:N{max(n, 1)}"

    dias = sorted({f["fecha"] for f in filas})
    s = wb.create_sheet("Resumen por día")
    s.append(["Fecha de cobro", "Total cobrado", "De ese total: por validar"])
    for i, d in enumerate(dias, 2):
        s.append([
            d.isoformat(),
            f"=SUMIFS(Cobros!$K$2:$K${n},Cobros!$A$2:$A${n},A{i})",
            f'=SUMIFS(Cobros!$K$2:$K${n},Cobros!$A$2:$A${n},A{i},Cobros!$N$2:$N${n},"Por validar")',
        ])
    k = len(dias) + 2
    if dias:
        s.append(["Total", f"=SUM(B2:B{k - 1})", f"=SUM(C2:C{k - 1})"])
    for fila in s.iter_rows(min_row=2):
        fila[1].number_format = fila[2].number_format = '$#,##0.00'
    for c in s[1]:
        c.font = Font(bold=True)
    if dias:
        for c in s[k]:
            c.font = Font(bold=True)
    s.column_dimensions["A"].width = 16
    s.column_dimensions["B"].width = 16
    s.column_dimensions["C"].width = 26

    nt = wb.create_sheet("Notas")
    notas = [
        f"Periodo: del {inicio.isoformat()} al {fin.isoformat()}. Fecha = día en que se cobró (hora de México).",
        "Solo cobros ya pagados: reservas con pago registrado, replays, cuponeras pagadas (no canceladas) y ventas de Tienda pagadas. Lo cubierto con una cuponera no se repite: entró cuando se vendió la cuponera.",
        "Los precios del sistema ya incluyen IVA. Aquí Precio y Subtotal van sin IVA (precio entre 1.16), el IVA es el 16% y Total es lo que realmente se cobró.",
        "Otros impuestos: el sistema no maneja ninguno, va en 0.",
        "Las cuponeras no traen IVA desglosado en el sistema; se calculó igual que lo demás (con IVA incluido). Confirmar con contabilidad.",
        "Las filas en amarillo con Estatus «Por validar» son cobros de reservas canceladas o que no se presentaron: confirmar si se reembolsan o se quedan.",
        "El efectivo va sin el cambio entregado.",
    ]
    for t in notas:
        nt.append([t])
    validar = [f for f in filas if f["estatus"] == "Por validar"]
    if validar:
        nt.append([""])
        nt.append(["Por validar:"])
        nt["A" + str(nt.max_row)].font = Font(bold=True)
        for f in validar:
            nt.append([f"{f['folio']} · {f['fecha'].isoformat()} · {f['cliente']} · ${f['total']}: {f['nota']}"])
    nt.column_dimensions["A"].width = 150

    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()
