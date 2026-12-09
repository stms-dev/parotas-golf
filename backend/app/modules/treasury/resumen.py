"""Resumen ejecutivo: lo cobrado por día y por concepto, con el número de partidas.

Es una vista de lectura para la dirección. Reúne en una sola tabla lo que
`ventas.py` separa por sección y forma de pago, pero agrupado como se
conversa el negocio:

- Cuponeras ......... el día que se confirmó el pago de la cuponera
- Reservas en línea . Green Fee pagado por el sitio (Stripe)
- Transferencias .... Green Fee pagado por transferencia
- Pro Shop .......... tienda, sin alimentos ni bebidas
- Alimentos y bebidas  tienda, lo que se come o se bebe
- Otros ............. efectivo y tarjeta de mostrador, replay y servicios

Se cuenta lo que entró (el día del cobro), con el cambio ya descontado, en
pesos y sin centavos. «Partidas» es el número de reservas distintas detrás del
ingreso; en cuponeras son los pases vendidos.
"""
from collections import OrderedDict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Set

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.billing.models import Payment
from app.modules.cuponeras.models import Cuponera
from app.modules.tienda.models import TiendaVenta
from app.modules.treasury.ventas import _fecha_local
from app.shared.money import ZERO, money

CONCEPTOS = [
    ("CUPONERAS", "Cuponeras"),
    ("RESERVAS_EN_LINEA", "Reservas en línea"),
    ("TRANSFERENCIAS", "Transferencias"),
    ("PRO_SHOP", "Pro Shop"),
    ("ALIMENTOS_BEBIDAS", "Alimentos y bebidas"),
    ("OTROS", "Reservas en mostrador"),
]

# La tienda no separa los alimentos en una categoría propia (todo cae en
# «Accesorios»), así que se reconocen por el nombre del producto. Si algún día
# se crea la categoría «Alimentos y bebidas», también se respeta.
CATEGORIAS_DE_COMIDA = {"alimentos y bebidas", "alimentos", "bebidas"}
PALABRAS_DE_COMIDA = (
    "agua", "cerveza", "refresco", "botana", "cacahuate", "papas", "torcidito",
    "jugo", "gatorade", "powerade", "electrolit", "café", "cafe",
    "sandwich", "sándwich", "torta", "hot dog", "hamburguesa", "snack", "galleta",
    "chocolate", "fruta", "agua mineral", "vino", "tequila", "michelada",
    "coca cola", "coca-cola", "sprite", "fanta", "pepsi", "topo chico", "red bull", "energizante",
)


def es_comida(categoria: str, descripcion: str) -> bool:
    if (categoria or "").strip().lower() in CATEGORIAS_DE_COMIDA:
        return True
    texto = (descripcion or "").lower()
    return any(p in texto for p in PALABRAS_DE_COMIDA)


def _vacio() -> Dict:
    return {"monto": ZERO, "partidas": 0}


def avance_acumulado(db: Session) -> dict:
    """Lo vendido desde la apertura, por concepto, y cuánto ya se utilizó o falta por utilizar.

    Cada concepto trae su total y su detalle (cada cuponera, cada producto, cada
    servicio). Reglas:

    Solo cuenta lo que ya se cobró; lo confirmado y aún sin pagar sale aparte en
    «por cobrar» y entra a las ventas el día que se paga.

    - Cuponeras: cada pase vale el precio entre los pases. Un pase sin usar de
      una cuponera vencida ya no se espera y cuenta como utilizado.
    - Green Fee, Práctica y Servicios: lo de una reserva confirmada que aún no
      llega queda por utilizar; el resto ya se utilizó. Lo que no se presentó o
      se canceló cuenta por lo que pagó (y se da por utilizado). El jugador cubierto por cuponera no se repite aquí.
    - Replay y Tienda se entregan al cobrarse: todo está utilizado.
    """
    from collections import OrderedDict as OD

    from app.modules.billing.models import ReplayTicket
    from app.modules.booking.models import Reservation
    from app.modules.tienda.models import TiendaProducto
    from app.modules.treasury.facturacion import _lineas_de_reserva, _nombre_de_producto
    from app.shared.tiempo import hoy

    estado = lambda r: r.status.value if hasattr(r.status, "value") else str(r.status)  # noqa: E731
    conceptos: "OD[str, dict]" = OD()

    def grupo(nombre: str, unidad: str) -> dict:
        return conceptos.setdefault(nombre, {"concepto": nombre, "unidad": unidad, "detalle": OD(),
                                             "v": [0, ZERO], "u": [0, ZERO]})

    def sumar(g: dict, item: str, cant: int, vendido: Decimal, cant_ut: int, utilizado: Decimal, extra: str = "") -> None:
        d = g["detalle"].setdefault(item, {"nombre": item, "extra": extra, "v": [0, ZERO], "u": [0, ZERO]})
        for x in (g, d):
            x["v"][0] += cant
            x["v"][1] += vendido
            x["u"][0] += cant_ut
            x["u"][1] += utilizado
        if extra and not d["extra"]:
            d["extra"] = extra

    for nombre, unidad in (("Cuponeras", "pases"), ("Green Fee", "jugadores"), ("Práctica", "jugadores"),
                           ("Servicios adicionales", "servicios"), ("Replay", "jugadores"),
                           ("Tienda · Pro Shop", "piezas"), ("Tienda · Alimentos y bebidas", "piezas")):
        grupo(nombre, unidad)

    # --- cuponeras
    g = grupo("Cuponeras", "pases")
    hoy_ = hoy()
    por_cobrar: list = []
    for cp in db.execute(select(Cuponera).where(Cuponera.cancelada.is_(False)).order_by(Cuponera.created_at)).scalars():
        if cp.pago_estado != "PAGADA":
            por_cobrar.append({"folio": cp.folio, "cliente": cp.titular_nombre, "fecha": None,
                               "tipo": "Cuponera", "monto": money(cp.precio_total)})
            continue
        total = cp.pases_total or 0
        usados = min(cp.pases_usados or 0, total)
        monto = money(cp.precio_total)
        por_pase = money(monto / total) if total else ZERO
        vencida = cp.vence_el < hoy_
        sumar(g, f"{cp.folio} · {cp.titular_nombre}", total, monto,
              total if vencida else usados, monto if vencida else money(por_pase * usados),
              f"Vence {cp.vence_el.strftime('%d/%m/%Y')}")

    # --- reservas: green fee, práctica y servicios
    for rv in db.execute(select(Reservation)).scalars():
        est = estado(rv)
        lineas = _lineas_de_reserva(rv)
        if any(getattr(pl, "cuponera_uso_id", None) for pl in rv.players):
            # Lo de los jugadores cubiertos con cuponera ya está en Cuponeras, no se repite aquí.
            lineas = [ln for ln in lineas if ln["concepto"] != "Otros"]
        suma = sum((ln["total"] for ln in lineas), ZERO)
        pagado = sum((money((p.amount_mxn or ZERO) - (p.change_mxn or ZERO))
                      for p in rv.payments
                      if not p.is_voided and p.replay_id is None and str(getattr(p.method, "value", p.method)) != "CUPONERA"), ZERO)
        if est in ("CONFIRMADA", "CHECK_IN", "EN_JUEGO", "COMPLETADA") and suma - pagado > 1:
            por_cobrar.append({"folio": rv.folio if hasattr(rv, "folio") else str(rv.id), "cliente": rv.holder_name,
                               "fecha": rv.tee_slot.slot_date if rv.tee_slot else None, "tipo": "Reserva",
                               "monto": money(suma - pagado)})
        factor = min(Decimal("1"), (pagado / suma) if suma else ZERO)
        if factor <= 0:
            continue
        hecho = est not in ("PENDIENTE", "CONFIRMADA")
        for ln in lineas:
            nombre = {"Green Fee": "Green Fee", "Práctica": "Práctica",
                      "Servicio adicional": "Servicios adicionales"}.get(ln["concepto"], "Green Fee")
            monto = money(ln["total"] * factor)
            cant = int(ln["cantidad"] or 0)
            gr = grupo(nombre, "servicios" if nombre.startswith("Servicios") else "jugadores")
            sumar(gr, ln["producto"], cant, monto, cant if hecho else 0, monto if hecho else ZERO)

    # --- replay
    g = grupo("Replay", "jugadores")
    for rp in db.execute(select(ReplayTicket)).scalars():
        sumar(g, "Replay", rp.players_count or 0, money(rp.total), rp.players_count or 0, money(rp.total))

    # --- tienda
    ventas = db.execute(select(TiendaVenta).where(TiendaVenta.estado == "PAGADA")).scalars().all()
    ids = {l.producto_id for v in ventas for l in v.lineas}
    productos = {}
    if ids:
        productos = {p.id: p for p in db.execute(select(TiendaProducto).where(TiendaProducto.id.in_(ids))).scalars()}
    for v in ventas:
        bruto = sum((l.total for l in v.lineas), ZERO)
        factor = (v.total / bruto) if bruto else Decimal("1")
        for l in v.lineas:
            gr = grupo("Tienda · Alimentos y bebidas" if es_comida(l.categoria, l.descripcion) else "Tienda · Pro Shop", "piezas")
            monto = money(l.total * factor)
            sumar(gr, _nombre_de_producto(l, productos.get(l.producto_id)), l.cantidad, monto, l.cantidad, monto)

    def salida(x: dict) -> dict:
        return {
            "vendido": {"cantidad": x["v"][0], "monto": int(x["v"][1])},
            "utilizado": {"cantidad": x["u"][0], "monto": int(x["u"][1])},
            "por_utilizar": {"cantidad": x["v"][0] - x["u"][0], "monto": int(x["v"][1] - x["u"][1])},
        }

    filas = []
    for x in conceptos.values():
        if x["v"][0] == 0 and x["v"][1] == 0:
            continue
        detalle = [{"nombre": d["nombre"], "extra": d["extra"], **salida(d)}
                   for d in sorted(x["detalle"].values(), key=lambda d: -d["v"][1])]
        filas.append({"concepto": x["concepto"], "unidad": x["unidad"], **salida(x), "detalle": detalle})
    vend = sum(f["vendido"]["monto"] for f in filas)
    util = sum(f["utilizado"]["monto"] for f in filas)
    por_cobrar.sort(key=lambda x: (x["fecha"] is None, x["fecha"] or date.min, x["folio"]))
    return {"filas": filas, "total": {"vendido": vend, "utilizado": util, "por_utilizar": vend - util},
            "por_cobrar": {"cantidad": len(por_cobrar), "monto": int(sum((x["monto"] for x in por_cobrar), ZERO)),
                           "detalle": [{**x, "monto": int(x["monto"]),
                                        "fecha": x["fecha"].isoformat() if x["fecha"] else None} for x in por_cobrar]}}


def resumen(db: Session, inicio: date, fin: date) -> dict:
    dias: "OrderedDict[date, dict]" = OrderedDict()
    reservas_de: Dict[tuple, Set[int]] = {}

    cur = inicio
    while cur <= fin:
        dias[cur] = {c: _vacio() for c, _ in CONCEPTOS}
        cur += timedelta(days=1)

    def sumar(dia: date, concepto: str, monto: Decimal, partidas: int = 0) -> None:
        if dia in dias:
            dias[dia][concepto]["monto"] += monto
            dias[dia][concepto]["partidas"] += partidas

    # --- cobros de reservas
    desde = datetime.combine(inicio - timedelta(days=1), datetime.min.time())
    hasta = datetime.combine(fin + timedelta(days=2), datetime.min.time())
    pagos = db.execute(
        select(Payment).where(
            Payment.is_voided.is_(False), Payment.paid_at >= desde, Payment.paid_at < hasta
        )
    ).scalars()
    for p in pagos:
        dia = _fecha_local(p.paid_at)
        if dia not in dias:
            continue
        metodo = p.method.value if hasattr(p.method, "value") else str(p.method)
        if metodo == "CUPONERA":
            continue  # el dinero entró cuando se vendió la cuponera
        neto = money((p.amount_mxn or ZERO) - (p.change_mxn or ZERO))
        if metodo == "PAGO_EN_LINEA":
            concepto = "RESERVAS_EN_LINEA"
        elif metodo == "TRANSFERENCIA":
            concepto = "TRANSFERENCIAS"
        else:
            concepto = "OTROS"
        sumar(dia, concepto, neto)
        if p.reservation_id is not None:
            reservas_de.setdefault((dia, concepto), set()).add(p.reservation_id)
    for (dia, concepto), ids in reservas_de.items():
        dias[dia][concepto]["partidas"] += len(ids)

    # --- tienda: cada línea a su concepto, con el descuento repartido
    ventas = db.execute(
        select(TiendaVenta).where(
            TiendaVenta.estado == "PAGADA", TiendaVenta.fecha >= inicio, TiendaVenta.fecha <= fin
        )
    ).scalars()
    for v in ventas:
        bruto = sum((l.total for l in v.lineas), ZERO)
        factor = (v.total / bruto) if bruto else Decimal("1")
        for l in v.lineas:
            concepto = "ALIMENTOS_BEBIDAS" if es_comida(l.categoria, l.descripcion) else "PRO_SHOP"
            sumar(v.fecha, concepto, money(l.total * factor))

    # --- cuponeras vendidas
    cups = db.execute(
        select(Cuponera).where(
            Cuponera.pago_estado == "PAGADA", Cuponera.cancelada.is_(False),
            Cuponera.pagada_en.is_not(None),
        )
    ).scalars()
    for c in cups:
        dia = _fecha_local(c.pagada_en)
        sumar(dia, "CUPONERAS", money(c.precio_total), c.pases_total or 0)

    # --- salida: pesos sin decimales
    def entero(x: Decimal) -> int:
        return int(Decimal(x).quantize(Decimal("1")))

    lista: List[dict] = []
    totales = {c: _vacio() for c, _ in CONCEPTOS}
    for dia, fila in dias.items():
        total = ZERO
        partidas = 0
        por_concepto = {}
        for c, _ in CONCEPTOS:
            m, n = fila[c]["monto"], fila[c]["partidas"]
            total += m
            partidas += n
            totales[c]["monto"] += m
            totales[c]["partidas"] += n
            por_concepto[c] = {"monto": entero(m), "partidas": n}
        lista.append({"fecha": dia, "por_concepto": por_concepto, "total": entero(total), "partidas": partidas})

    total_general = sum((totales[c]["monto"] for c, _ in CONCEPTOS), ZERO)
    partidas_general = sum(totales[c]["partidas"] for c, _ in CONCEPTOS)
    return {
        "inicio": inicio,
        "fin": fin,
        "conceptos": [{"clave": c, "nombre": n} for c, n in CONCEPTOS],
        "dias": lista,
        "avance": avance_acumulado(db),
        "totales": {
            "por_concepto": {c: {"monto": entero(totales[c]["monto"]), "partidas": totales[c]["partidas"]}
                             for c, _ in CONCEPTOS},
            "total": entero(total_general),
            "partidas": partidas_general,
        },
    }
