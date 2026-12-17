"""API de la tienda. Todo bajo /api/tienda; los hoteles no tienen acceso."""
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import RequirePermission
from app.core.exceptions import NotFoundError
from app.core.permissions import Permission
from app.modules.identity.models import User
from app.modules.tienda.schemas import (
    AbrirCorteIn,
    ArqueoIn,
    CancelarVentaIn,
    CerrarCorteIn,
    ConteoIn,
    FondoIn,
    CorteOut,
    MermaIn,
    MermaMotivoIn,
    MermaNotaIn,
    MermaOut,
    MovimientoIn,
    MovimientoOut,
    PrecioMasivoIn,
    ProductoIn,
    ProductoOut,
    ProductoUpdate,
    ResumenInventario,
    VentaIn,
    VentaOut,
)
from app.modules.tienda.mermas import MOTIVOS, MermasTienda
from app.modules.tienda.service import CajaTienda, CatalogoTienda, VentasTienda
from app.shared.tiempo import hoy

router = APIRouter(prefix="/tienda", tags=["Tienda"])

VENDER = RequirePermission(Permission.TIENDA_VENDER)
ADMINISTRAR = RequirePermission(Permission.TIENDA_ADMINISTRAR)
AUTORIZAR_MERMA = RequirePermission(Permission.TIENDA_AUTORIZAR_MERMA)


# ------------------------------------------------------------------ productos
@router.get("/productos", response_model=List[ProductoOut])
def productos(
    q: Optional[str] = Query(None),
    categoria: Optional[str] = Query(None),
    por_surtir: bool = Query(False),
    sin_precio: bool = Query(False),
    inactivos: bool = Query(False),
    db: Session = Depends(get_db),
    _: User = Depends(VENDER),
):
    return CatalogoTienda(db).listar(
        termino=q, categoria=categoria, por_surtir=por_surtir, inactivos=inactivos, sin_precio=sin_precio
    )


class ExportarInventarioIn(BaseModel):
    """Los productos que se ven en pantalla (ya con sus filtros)."""

    ids: List[int] = Field(max_length=20000)


@router.post("/productos/exportar")
def exportar_inventario(datos: ExportarInventarioIn, db: Session = Depends(get_db), _: User = Depends(VENDER)):
    from app.modules.catalog.service import SettingsService
    from app.modules.tienda.exportar import inventario_excel

    quiere = set(datos.ids)
    productos = [p for p in CatalogoTienda(db).listar(inactivos=True) if p.id in quiere]
    contenido = inventario_excel(productos, SettingsService(db).tienda_iva_pct())
    return Response(
        content=contenido,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="inventario-tienda-{hoy().isoformat()}.xlsx"'},
    )


@router.get("/productos/codigo/{codigo}", response_model=ProductoOut)
def por_codigo(codigo: str, db: Session = Depends(get_db), _: User = Depends(VENDER)):
    producto = CatalogoTienda(db).por_codigo(codigo)
    if not producto:
        raise NotFoundError(f"No hay ningún producto con el código {codigo}")
    return producto


@router.get("/resumen", response_model=ResumenInventario)
def resumen(db: Session = Depends(get_db), _: User = Depends(VENDER)):
    return CatalogoTienda(db).resumen()


@router.post("/productos", response_model=ProductoOut, status_code=status.HTTP_201_CREATED)
def crear(
    data: ProductoIn,
    atendio: str = Query(..., min_length=3),
    db: Session = Depends(get_db),
    user: User = Depends(ADMINISTRAR),
):
    return CatalogoTienda(db).crear(data, user, atendio.strip())


@router.patch("/productos/{producto_id}", response_model=ProductoOut)
def actualizar(producto_id: int, data: ProductoUpdate, db: Session = Depends(get_db),
               user: User = Depends(ADMINISTRAR)):
    return CatalogoTienda(db).actualizar(producto_id, data.model_dump(exclude_unset=True), user)


@router.post("/productos/precio-por-margen")
def precio_por_margen(data: PrecioMasivoIn, db: Session = Depends(get_db),
                      user: User = Depends(ADMINISTRAR)):
    return {"actualizados": CatalogoTienda(db).precio_masivo(data, user)}


@router.post("/productos/conteo")
def conteo(data: ConteoIn, db: Session = Depends(get_db), user: User = Depends(ADMINISTRAR)):
    return CatalogoTienda(db).conteo(data, user)


@router.post("/productos/{producto_id}/movimientos", response_model=ProductoOut)
def mover(producto_id: int, data: MovimientoIn, db: Session = Depends(get_db),
          user: User = Depends(ADMINISTRAR)):
    return CatalogoTienda(db).mover(producto_id, data, user)


@router.get("/movimientos", response_model=List[MovimientoOut])
def movimientos(
    producto_id: Optional[int] = Query(None),
    tipo: Optional[str] = Query(None),
    limite: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
    _: User = Depends(ADMINISTRAR),
):
    from app.modules.tienda.models import TiendaVenta

    lista = CatalogoTienda(db).movimientos(producto_id=producto_id, tipo=tipo, limite=limite)
    folios = {}
    ids = {m.venta_id for m in lista if m.venta_id}
    if ids:
        for v in db.query(TiendaVenta).filter(TiendaVenta.id.in_(ids)).all():
            folios[v.id] = v.folio
    salida = []
    for m in lista:
        out = MovimientoOut.model_validate(m)
        out.producto_codigo = m.producto.codigo if m.producto else None
        out.producto_descripcion = m.producto.descripcion if m.producto else None
        out.usuario_nombre = m.usuario.full_name if m.usuario else None
        out.venta_folio = folios.get(m.venta_id)
        salida.append(out)
    return salida


# ---------------------------------------------------------------------- caja
@router.get("/caja/actual")
def caja_actual(
    atiende: Optional[str] = None,
    db: Session = Depends(get_db),
    user: User = Depends(VENDER),
):
    """La caja de hoy. Si no hay ninguna y todavía es horario, se abre sola.

    `atiende` es el nombre que quedará como quien la abrió; sin él, el de la cuenta.
    """
    from app.core.cierre_cajas import en_horario_de_caja, hora_de_cierre

    caja = CajaTienda(db)
    corte = caja.abierto()
    if not corte and en_horario_de_caja(db):
        corte = caja.abierto_o_abrir(user, atiende)
    return {
        "abierta": bool(corte),
        "corte": CorteOut(**caja.salida(corte)) if corte else None,
        "cierra_a": hora_de_cierre(db).strftime("%H:%M"),
        "fuera_de_horario": not corte and not en_horario_de_caja(db),
    }


@router.post("/caja/abrir", response_model=CorteOut)
def caja_abrir(data: AbrirCorteIn, db: Session = Depends(get_db), user: User = Depends(VENDER)):
    caja = CajaTienda(db)
    return CorteOut(**caja.salida(caja.abrir(data.fondo_inicial, data.atendio, user)))


@router.put("/caja/fondo", response_model=CorteOut)
def caja_fondo(data: FondoIn, db: Session = Depends(get_db), user: User = Depends(VENDER)):
    caja = CajaTienda(db)
    return CorteOut(**caja.salida(caja.cambiar_fondo(data.fondo_inicial, user)))


@router.post("/caja/cerrar", response_model=CorteOut)
def caja_cerrar(data: CerrarCorteIn, db: Session = Depends(get_db), user: User = Depends(VENDER)):
    caja = CajaTienda(db)
    return CorteOut(**caja.salida(caja.cerrar(data, user)))


@router.get("/caja/cortes", response_model=List[CorteOut])
def caja_cortes(db: Session = Depends(get_db), _: User = Depends(ADMINISTRAR)):
    caja = CajaTienda(db)
    return [CorteOut(**caja.salida(c)) for c in caja.historial()]


@router.get("/caja/cortes/{corte_id}", response_model=CorteOut)
def caja_corte(corte_id: int, db: Session = Depends(get_db), _: User = Depends(VENDER)):
    caja = CajaTienda(db)
    return CorteOut(**caja.salida(caja.obtener(corte_id)))


@router.post("/caja/cortes/{corte_id}/arqueo", response_model=CorteOut)
def caja_arqueo(corte_id: int, data: ArqueoIn, db: Session = Depends(get_db), user: User = Depends(VENDER)):
    caja = CajaTienda(db)
    return CorteOut(**caja.salida(caja.arqueo(corte_id, data, user)))


# -------------------------------------------------------------------- ventas
@router.post("/ventas", response_model=VentaOut, status_code=status.HTTP_201_CREATED)
def vender(data: VentaIn, db: Session = Depends(get_db), user: User = Depends(VENDER)):
    return VentasTienda(db).vender(data, user)


@router.get("/ventas", response_model=List[VentaOut])
def ventas(
    desde: Optional[date] = Query(None),
    hasta: Optional[date] = Query(None),
    estado: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    corte_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(VENDER),
):
    return VentasTienda(db).listar(desde=desde, hasta=hasta, estado=estado, termino=q, corte_id=corte_id)


@router.get("/ventas/folio/{folio}", response_model=VentaOut)
def venta_por_folio(folio: str, db: Session = Depends(get_db), _: User = Depends(VENDER)):
    return VentasTienda(db).por_folio(folio)


@router.get("/ventas/{venta_id}", response_model=VentaOut)
def venta(venta_id: int, db: Session = Depends(get_db), _: User = Depends(VENDER)):
    return VentasTienda(db).obtener(venta_id)


@router.post("/ventas/{venta_id}/cancelar", response_model=VentaOut)
def cancelar(venta_id: int, data: CancelarVentaIn, db: Session = Depends(get_db),
             user: User = Depends(ADMINISTRAR)):
    return VentasTienda(db).cancelar(venta_id, data, user)


# ------------------------------------------------------------------ reportes
@router.get("/reportes")
def reportes(
    desde: Optional[date] = Query(None),
    hasta: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(ADMINISTRAR),
):
    fin = hasta or hoy()
    inicio = desde or fin.replace(day=1)
    return VentasTienda(db).reporte(inicio, fin)


# ---------------------------------------------------------------------- merma
def _merma_out(m) -> MermaOut:
    out = MermaOut.model_validate(m)
    out.producto_codigo = m.producto.codigo if m.producto else None
    out.producto_descripcion = m.producto.descripcion if m.producto else None
    out.motivo_nombre = MOTIVOS.get(m.motivo_tipo, m.motivo_tipo)
    out.tiene_evidencia = bool(m.evidencia_tipo)
    if m.costo_unitario is not None:
        out.costo_total = m.costo_unitario * m.cantidad
    return out


@router.get("/mermas", response_model=List[MermaOut])
def mermas(
    estado: Optional[str] = Query(None),
    desde: Optional[date] = Query(None),
    hasta: Optional[date] = Query(None),
    producto_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(VENDER),
):
    return [_merma_out(m) for m in MermasTienda(db).listar(
        estado=estado, desde=desde, hasta=hasta, producto_id=producto_id)]


@router.post("/mermas", response_model=MermaOut, status_code=status.HTTP_201_CREATED)
def solicitar_merma(data: MermaIn, db: Session = Depends(get_db), user: User = Depends(VENDER)):
    return _merma_out(MermasTienda(db).solicitar(data, user))


@router.get("/mermas/{merma_id}/evidencia")
def evidencia_merma(merma_id: int, db: Session = Depends(get_db), _: User = Depends(VENDER)):
    datos, tipo, nombre = MermasTienda(db).evidencia(merma_id)
    return Response(content=datos, media_type=tipo, headers={
        "Content-Disposition": f'inline; filename="{nombre}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=300",
    })


@router.post("/mermas/{merma_id}/autorizar", response_model=MermaOut)
def autorizar_merma(merma_id: int, data: MermaNotaIn, db: Session = Depends(get_db),
                    user: User = Depends(AUTORIZAR_MERMA)):
    return _merma_out(MermasTienda(db).autorizar(merma_id, data.nota, user))


@router.post("/mermas/{merma_id}/rechazar", response_model=MermaOut)
def rechazar_merma(merma_id: int, data: MermaMotivoIn, db: Session = Depends(get_db),
                   user: User = Depends(AUTORIZAR_MERMA)):
    return _merma_out(MermasTienda(db).rechazar(merma_id, data.nota, user))


@router.post("/mermas/{merma_id}/cancelar", response_model=MermaOut)
def cancelar_merma(merma_id: int, data: MermaMotivoIn, db: Session = Depends(get_db),
                   user: User = Depends(AUTORIZAR_MERMA)):
    return _merma_out(MermasTienda(db).cancelar(merma_id, data.nota, user))
