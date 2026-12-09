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
    ("OTROS", "Otros"),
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
    """Lo vendido desde la apertura y cuánto de eso ya se utilizó o falta por utilizarse.

    - Cuponeras: las vendidas (no canceladas). Cada pase vale el precio entre los
      pases; se utilizaron los que ya se canjearon. Un pase sin usar de una
      cuponera vencida ya no se espera y cuenta como utilizado.
    - Reservas: las que valen (no pendientes ni canceladas). Ya se utilizó la que
      llegó a jugar; falta la confirmada que aún no llega. La que no se presentó
      cuenta como utilizada por lo que pagó: el club lo conserva.
    Aparte se avisa lo que aún no se paga.
    """
    from app.modules.booking.models import Reservation
    from app.shared.tiempo import hoy

    estado = lambda r: r.status.value if hasattr(r.status, "value") else str(r.status)  # noqa: E731
    pendientes: List[dict] = []
    sin_pagar = {"monto": ZERO, "operaciones": 0}

    # --- cuponeras
    c = {"n": 0, "pases": 0, "usados": 0, "vendido": ZERO, "hecho": ZERO}
    hoy_ = hoy()
    for cp in db.execute(select(Cuponera).where(Cuponera.cancelada.is_(False))).scalars():
        total = cp.pases_total or 0
        usados = min(cp.pases_usados or 0, total)
        monto = money(cp.precio_total)
        por_pase = money(monto / total) if total else ZERO
        vencida = cp.vence_el < hoy_
        hecho = monto if vencida else money(por_pase * usados)
        c["n"] += 1
        c["pases"] += total
        c["usados"] += total if vencida else usados
        c["vendido"] += monto
        c["hecho"] += hecho
        pagada = cp.pago_estado == "PAGADA" and cp.pagada_en is not None
        if not pagada:
            sin_pagar["monto"] += monto
            sin_pagar["operaciones"] += 1
        restantes = total - usados
        if restantes > 0 and not vencida:
            pendientes.append({
                "tipo": "Cuponera", "folio": cp.folio, "cliente": cp.titular_nombre,
                "fecha": cp.vence_el.isoformat(), "cantidad": restantes, "unidad": "pases",
                "monto": int(monto - hecho),
                "nota": "Vence" + ("" if pagada else " · pago por confirmar"),
            })

    # --- reservas
    r = {"n": 0, "hechas": 0, "vendido": ZERO, "hecho": ZERO}
    for rv in db.execute(select(Reservation)).scalars():
        est = estado(rv)
        if est in ("PENDIENTE", "CANCELADA"):
            continue
        pagado = sum(
            (money((p.amount_mxn or ZERO) - (p.change_mxn or ZERO))
             for p in rv.payments if not p.is_voided and p.replay_id is None), ZERO)
        debido = money(rv.total or 0)
        vendido = pagado if est == "NO_SHOW" else debido
        r["n"] += 1
        r["vendido"] += vendido
        if est == "CONFIRMADA":
            pendientes.append({
                "tipo": "Reserva", "folio": rv.folio, "cliente": rv.holder_name,
                "fecha": rv.tee_slot.slot_date.isoformat(), "cantidad": rv.player_count,
                "unidad": "jugadores", "monto": int(vendido),
                "nota": "Pagada" if pagado >= vendido else "Con saldo por cobrar",
            })
        else:
            r["hechas"] += 1
            r["hecho"] += vendido
        if vendido > pagado:
            sin_pagar["monto"] += vendido - pagado
            sin_pagar["operaciones"] += 1

    def grupo(cantidad, utilizada, vendido, hecho):
        return {
            "total": {"cantidad": cantidad, "monto": int(vendido)},
            "utilizado": {"cantidad": utilizada, "monto": int(hecho)},
            "por_utilizar": {"cantidad": cantidad - utilizada, "monto": int(vendido - hecho)},
            "avance": round(float(hecho / vendido * 100), 1) if vendido else 0.0,
        }

    pendientes.sort(key=lambda x: x["fecha"])
    return {
        "cuponeras": {**grupo(c["pases"], c["usados"], c["vendido"], c["hecho"]),
                      "unidad": "pases", "documentos": c["n"], "documento": "cuponeras"},
        "reservas": {**grupo(r["n"], r["hechas"], r["vendido"], r["hecho"]),
                     "unidad": "reservas", "documentos": r["n"], "documento": "reservas"},
        "sin_pagar": {"monto": int(sin_pagar["monto"]), "operaciones": sin_pagar["operaciones"]},
        "pendientes": pendientes[:200],
    }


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
