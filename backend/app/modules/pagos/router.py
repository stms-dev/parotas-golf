"""Las rutas que el sitio del club puede llamar sin cuenta.

Todo lo demás del sistema pide sesión. Estas cinco no, porque del otro lado
hay un turista que nunca va a tener usuario. Eso obliga a dos cuidados que no
hacen falta puertas adentro:

- **No se devuelve nada de nadie.** De una salida ocupada solo se sabe que
  está ocupada, nunca quién la tomó ni de qué hotel.
- **Se cuentan los intentos.** Sin un tope, un script aparta todas las salidas
  del mes en diez minutos y deja el campo vacío y vendido. El tope es simple y
  vive en memoria; para producción lo que corresponde es un captcha (Cloudflare
  Turnstile, que es gratis y el club ya está en Cloudflare).
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import List, Literal, Optional

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request, status
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import BusinessRuleError
from app.core.ip import ip_del_cliente
from app.modules.pagos import stripe_gateway
from app.modules.pagos.service import ReservaPublicaService

router = APIRouter(prefix="/public", tags=["Sitio público"])


# ------------------------------------------------------------------ contratos
class ExtraOut(BaseModel):
    code: str
    nombre: str
    descripcion: Optional[str] = None
    precio: Decimal
    # De viernes a domingo, si cuesta distinto (la zona de práctica).
    precio_fin: Optional[Decimal] = None
    pago_directo: bool = False


class TarifaOut(BaseModel):
    modalidad: str
    hoyos: int
    categoria: str
    dia: str
    franja: str
    precio: Decimal


class PaqueteOut(BaseModel):
    """Cuánta gente admite cada paquete. El sitio no lo trae escrito: lo pide,
    para que el día que el club mueva el mínimo no haya que tocar el sitio."""

    modalidad: str
    minimo: int
    maximo: int
    descripcion: str = ""


class PracticaOut(BaseModel):
    precio: Decimal
    precio_fin: Optional[Decimal] = None
    descripcion: Optional[str] = None


class ContactoOut(BaseModel):
    telefono: str
    correo: str
    domicilio: str


class HotelOut(BaseModel):
    id: int
    nombre: str


class CampoOut(BaseModel):
    hoteles: List[HotelOut] = []
    # Textos que el administrador cambió, por idioma: {"es": {...}, "en": {...}}.
    textos: dict = {}
    primera_salida: Optional[time] = None
    ultima_salida: Optional[time] = None
    intervalo_minutos: Optional[int] = None
    cupo_por_salida: int = 4
    cierre_de_campo: Optional[time] = None
    twilight_desde: Optional[time] = None
    tipo_de_cambio: Decimal
    tarifas: List[TarifaOut] = []
    extras: List[ExtraOut] = []
    paquetes: List[PaqueteOut] = []
    minimo_grupo: int = 4
    cupo_partida_abierta: int = 4
    apartado_minutos: int = 15
    # Si el cobro en línea está prendido. Con esto el sitio sabe si mandar al
    # huésped a pagar o decirle que el club le va a llamar.
    cobro_disponible: bool = False
    # Cómo se cobra: "stripe" manda a la página de Stripe; "simulado" pide la
    # tarjeta en el sitio y no cobra nada. El sitio pinta distinto cada caso
    # para que nadie crea que pagó cuando no.
    pasarela: Optional[str] = None
    # Precio del paquete Práctica (zona de práctica), por persona.
    practica: Optional[PracticaOut] = None
    # Teléfono, correo y domicilio que el sitio muestra; se editan en Configuración.
    contacto: Optional[ContactoOut] = None
    # Políticas y Reglamento en español e inglés, que el sitio muestra antes de pagar.
    politicas: Optional[dict] = None
    # El día del campo y hasta qué hora se reserva para hoy; el interruptor PGA.
    hoy: Optional[date] = None
    limite_mismo_dia: Optional[str] = None
    pga_activo: bool = False


class SalidaOut(BaseModel):
    id: int
    hora: time
    libres: int
    ocupados: int = 0
    capacidad: int = 4
    abierta: bool = False
    twilight: bool = False


class DisponibilidadOut(BaseModel):
    fecha: date
    dia_cerrado: bool = False
    admite_partida_abierta: bool = True
    admite_grupo: bool = True
    cierre_de_campo: Optional[time] = None
    twilight_desde: Optional[time] = None
    salidas: List[SalidaOut] = []


class JugadorIn(BaseModel):
    """Un jugador, con lo mismo que pide el mostrador menos lo del hotel.

    El primero de la lista es el titular: el correo y el teléfono de la reserva
    son los suyos, y a él le llega el pase.
    """

    nombre: str = Field(min_length=3, max_length=180)
    edad: Optional[int] = Field(default=None, ge=1, le=120)
    pga: Optional[str] = Field(default=None, max_length=40)
    # Un solo campo para los dos: el jugador da su hándicap o su credencial
    # GHIN, y lo que el club necesita es tenerlo anotado.
    handicap: Optional[str] = Field(default=None, max_length=24)
    # Vacío si trae sus bastones; DIESTRO o ZURDO si los renta.
    bastones: Optional[str] = Field(default=None, pattern="^(DIESTRO|ZURDO)$")
    # Vive en Huatulco: tarifa local donde aplica. Enseña credencial al llegar.
    local: bool = False
    # Quiere pase a la zona de práctica.
    practica: bool = False


class AcompananteIn(BaseModel):
    """Quien acompaña y no juega: no toma lugar en la salida ni paga Green Fee,
    pero sí paga su lugar en el carrito (servicio ACOMPANANTE, por persona)."""

    nombre: str = Field(min_length=3, max_length=180)
    edad: Optional[int] = Field(default=None, ge=1, le=120)


class CotizarIn(BaseModel):
    tee_slot_id: int
    modalidad: str
    hoyos: int = Field(default=18)
    jugadores: List[JugadorIn] = Field(min_length=1, max_length=10)
    acompanantes: List[AcompananteIn] = Field(default_factory=list, max_length=10)


class RenglonOut(BaseModel):
    nombre: str
    categoria: str
    green_fee: Decimal


class CotizacionOut(BaseModel):
    modalidad: str
    hoyos: int
    fecha: date
    hora: time
    twilight: bool = False
    jugadores: List[RenglonOut] = []
    green_fees: Decimal
    sets_bastones: int = 0
    precio_bastones: Decimal
    subtotal_bastones: Decimal
    pases_practica: int = 0
    precio_practica: Optional[Decimal] = None
    subtotal_practica: Decimal = Decimal("0")
    acompanantes: int = 0
    precio_acompanante: Optional[Decimal] = None
    subtotal_acompanantes: Decimal = Decimal("0")
    total: Decimal
    caddie_por_persona: Optional[Decimal] = None


class ApartarIn(BaseModel):
    tee_slot_id: int
    fecha: date
    modalidad: str
    hoyos: int = Field(default=18)
    jugadores: List[JugadorIn] = Field(min_length=1, max_length=10)
    acompanantes: List[AcompananteIn] = Field(default_factory=list, max_length=10)
    correo: EmailStr
    # El teléfono es obligatorio en toda reserva del sitio: es con lo que el club
    # localiza al cliente si algo cambia (lluvia, reprogramación).
    telefono: str = Field(min_length=7, max_length=40)
    # Si el huésped viene de un hotel con convenio: cuál y, si quiere, su
    # habitación. Solo se guarda de dónde salió la reserva; el precio y la
    # comisión no cambian.
    hotel_id: Optional[int] = None
    habitacion: Optional[str] = Field(default=None, max_length=60)
    # "Comentario adicional" del cliente: 50 caracteres.
    comentario: Optional[str] = Field(default=None, max_length=50)
    # Idioma del sitio con el que reservó: define el idioma del pase.
    idioma: Literal["es", "en"] = "es"
    # Que leyó las Políticas y Reglamento. El sitio no deja avanzar sin esto y el
    # servidor tampoco lo da por hecho.
    acepto_politicas: bool = False
    # Que marcó haber leído el Aviso de Privacidad (el sitio muestra el PDF).
    acepto_privacidad: bool = False

    @field_validator("telefono")
    @classmethod
    def _telefono_con_digitos(cls, valor: str) -> str:
        valor = valor.strip()
        if sum(c.isdigit() for c in valor) < 7:
            raise ValueError("Escriba un teléfono válido")
        return valor

    @model_validator(mode="after")
    def _hotel_y_habitacion(self):
        self.habitacion = (self.habitacion or "").strip() or None
        self.comentario = (self.comentario or "").strip() or None
        if self.hotel_id is None:
            self.habitacion = None
        if not self.acepto_politicas:
            raise ValueError("Confirme que leyó las Políticas y Reglamento")
        if not self.acepto_privacidad:
            raise ValueError("Confirme que leyó el Aviso de Privacidad")
        return self


class ApartadoOut(BaseModel):
    folio: str
    # La llave del huésped: se entrega aquí, una sola vez, y las rutas públicas
    # la piden en la cabecera X-Reserva-Token junto con el folio.
    token: str
    total: Decimal
    vence: Optional[datetime] = None
    modalidad: str
    fecha: date
    hora: time
    jugadores: int


class TarjetaIn(BaseModel):
    """Los datos de la tarjeta. No se guardan: de aquí solo sobreviven la
    marca y los últimos cuatro dígitos, igual que en un recibo."""

    numero: str = Field(min_length=12, max_length=32)
    mes: int = Field(ge=1, le=12)
    anio: int = Field(ge=24, le=2100)
    cvv: str = Field(min_length=3, max_length=4)
    nombre: str = Field(min_length=3, max_length=120)


class CheckoutOut(BaseModel):
    """A dónde mandar al huésped para que pague."""

    url: str
    folio: str


class CobroOut(BaseModel):
    """El resultado del cobro simulado, que solo corre en desarrollo."""

    aprobado: bool
    motivo: Optional[str] = None
    folio: Optional[str] = None
    referencia: Optional[str] = None
    marca: Optional[str] = None
    ultimos4: Optional[str] = None
    total: Optional[Decimal] = None
    vence: Optional[datetime] = None


class EstadoOut(BaseModel):
    folio: str
    estado: str
    fecha: Optional[date] = None
    hora: Optional[time] = None
    jugadores: int = 0
    modalidad: Optional[str] = None
    titular: str
    total: Decimal
    vence: Optional[datetime] = None


# -------------------------------------------------------- tope de intentos
# En memoria a propósito: es una contención, no una cerradura. Si el servidor
# se reinicia se olvida, y eso está bien — lo que de verdad frena a un robot
# es el captcha, que se pone cuando esto salga a producción.
_INTENTOS: dict = defaultdict(list)


def _frenar(request: Request, cuantos: int) -> None:
    quien = ip_del_cliente(request)
    ahora = datetime.utcnow()
    hace_una_hora = ahora - timedelta(hours=1)
    _INTENTOS[quien] = [t for t in _INTENTOS[quien] if t > hace_una_hora]
    if len(_INTENTOS[quien]) >= cuantos:
        raise BusinessRuleError(
            "Demasiados intentos desde esta conexión. Espere un momento o "
            "llame al club para reservar."
        )
    _INTENTOS[quien].append(ahora)


def _token(x_reserva_token: Optional[str] = Header(default=None, max_length=128)) -> Optional[str]:
    """El token que el sitio guardó al apartar, tomado de la cabecera."""
    return x_reserva_token


# ---------------------------------------------------------------- endpoints
@router.get("/campo", response_model=CampoOut)
def campo(db: Session = Depends(get_db)):
    """Horario, tarifas, servicios y reglas: lo que el sitio pinta al abrir."""
    return ReservaPublicaService(db).campo()


@router.get("/disponibilidad", response_model=DisponibilidadOut)
def disponibilidad(
    fecha: date = Query(..., description="Día que se quiere jugar"),
    modalidad: Optional[str] = Query(None, description="PRACTICA para horas de llegada a la zona de práctica"),
    db: Session = Depends(get_db),
):
    """Las salidas de un día. De las ocupadas solo se dice que lo están."""
    return ReservaPublicaService(db).salidas(fecha, modalidad)


@router.post("/cotizacion", response_model=CotizacionOut)
def cotizacion(payload: CotizarIn, db: Session = Depends(get_db)):
    """Lo que va a costar, según el servidor.

    No aparta nada ni cobra nada: solo resuelve la tarifa. Existe para que el
    número que ve el huésped sea exactamente el que va a pasar por Stripe, en
    lugar de uno que el navegador calculó por su cuenta.
    """
    return ReservaPublicaService(db).cotizar(payload)


@router.post(
    "/reservas", response_model=ApartadoOut, status_code=status.HTTP_201_CREATED
)
def apartar(payload: ApartarIn, request: Request, db: Session = Depends(get_db)):
    """Aparta la salida mientras el huésped paga.

    La reserva nace pendiente, con hora de vencimiento. Si no se completa el
    pago, se cancela sola y el horario vuelve a la venta.
    """
    _frenar(request, settings.PUBLICO_INTENTOS_POR_HORA)

    ip = ip_del_cliente(request)
    reserva = ReservaPublicaService(db).apartar(payload, ip=ip)
    slot = reserva.tee_slot
    return ApartadoOut(
        folio=reserva.folio,
        token=reserva.public_token,
        total=reserva.total,
        vence=reserva.hold_expires_at,
        modalidad=reserva.modality,
        fecha=slot.slot_date,
        hora=slot.slot_time,
        jugadores=len(reserva.players),
    )


@router.post("/reservas/{folio}/checkout", response_model=CheckoutOut)
def checkout(folio: str, request: Request, db: Session = Depends(get_db), token: Optional[str] = Depends(_token)):
    """Abre la página de pago de Stripe y devuelve a dónde mandar al huésped.

    El monto lo calcula el servidor a partir de la reserva. Nada de lo que
    mande el navegador toca el precio.
    """
    _frenar(request, settings.PUBLICO_INTENTOS_POR_HORA * 3)
    return ReservaPublicaService(db).iniciar_cobro(folio, token)


def _como_diccionario(objeto) -> dict:
    """Aplana lo que manda Stripe a un diccionario de toda la vida.

    Los objetos de la biblioteca de Stripe se parecen a un diccionario pero no
    lo son, y tratarlos como tal revienta. Un diccionario de verdad, en cambio,
    pasa derecho — así la función sirve igual para lo que llega por la red que
    para lo que arman las pruebas.
    """
    if isinstance(objeto, dict):
        return objeto
    for metodo in ("to_dict_recursive", "to_dict"):
        convertir = getattr(objeto, metodo, None)
        if callable(convertir):
            return convertir()
    return dict(objeto)


@router.post("/reservas/{folio}/soltar", response_model=EstadoOut)
def soltar(folio: str, request: Request, db: Session = Depends(get_db), token: Optional[str] = Depends(_token)):
    """Suelta un apartado que nunca se pagó.

    La llama el sitio cuando el huésped vuelve de Stripe sin haber pagado. No
    hace falta que nadie se identifique: lo único que esta ruta puede hacer es
    cancelar un apartado en espera de pago, y solo con el token que se entregó
    al apartar: con el folio solo, cualquiera podría cancelar apartados
    ajenos. El tope de intentos por conexión sigue aplicando.
    """
    _frenar(request, settings.PUBLICO_INTENTOS_POR_HORA * 3)
    servicio = ReservaPublicaService(db)
    servicio.soltar(folio, token)
    return servicio.estado(folio, token)


@router.post("/stripe/webhook", include_in_schema=False)
async def webhook_de_stripe(
    request: Request, tareas: BackgroundTasks, db: Session = Depends(get_db),
):
    """Stripe avisa que un pago se completó. **Esto es lo que confirma.**

    Que el huésped vuelva a la página de "listo" no prueba nada: esa dirección
    se puede teclear. Lo único que confirma una reserva es este aviso, y solo
    después de comprobar que la firma es de Stripe.

    El aviso tiene que ser rápido: se verifica, se registra el pago, se confirma
    y se contesta. Todo eso es trabajo bloqueante (base de datos, correo), así
    que corre en un hilo aparte para no frenar a los demás visitantes. Lo que
    es solo adorno —saber con qué tarjeta se pagó— se pide DESPUÉS de contestar.
    """
    cuerpo = await request.body()
    firma = request.headers.get("stripe-signature", "")
    return await run_in_threadpool(_procesar_aviso, cuerpo, firma, db, tareas)


def _procesar_aviso(cuerpo: bytes, firma: str, db: Session, tareas: BackgroundTasks) -> dict:
    evento = stripe_gateway.leer_evento(cuerpo, firma)

    if evento["type"] != "checkout.session.completed":
        # Stripe manda muchos tipos de aviso; de los demás no hay nada que
        # hacer, pero se contesta 200 para que no los reintente en vano.
        return {"recibido": True}

    # Stripe no entrega un diccionario: entrega un objeto `Session` de su
    # biblioteca, y desde la versión 8 ese objeto se niega a propósito a
    # responder `.get()` — contesta "'get' is a dict method, but a Session is
    # not a dict". Así que primero se convierte.
    #
    # Esto rompió el primer pago de verdad en producción, y la prueba no lo
    # vio porque el doble que usaba devolvía un diccionario: demasiado amable
    # con el código. Ahora la prueba arma un evento de Stripe auténtico.
    sesion = _como_diccionario(evento["data"]["object"])
    folio = (sesion.get("metadata") or {}).get("folio")
    if not folio:
        return {"recibido": True, "nota": "aviso sin folio"}

    # `payment_status` puede quedar pendiente con algunos métodos de pago: la
    # reserva solo se confirma cuando el dinero ya está.
    if sesion.get("payment_status") != "paid":
        return {"recibido": True, "nota": "todavía sin pagar"}

    intento = str(sesion["payment_intent"]) if sesion.get("payment_intent") else None
    referencia = str(intento or sesion.get("id"))
    resultado = ReservaPublicaService(db).confirmar_pago(
        folio=folio,
        referencia=referencia,
        monto_centavos=int(sesion.get("amount_total") or 0),
        payment_intent=intento,
        moneda=str(sesion.get("currency") or "mxn"),
    )
    if intento and resultado.get("estado") in ("confirmada", "monto_distinto"):
        tareas.add_task(_anotar_tarjeta, referencia, intento)
    return {"recibido": True, **resultado}


def _anotar_tarjeta(referencia: str, payment_intent: str) -> None:
    """Agrega al pago la marca y los últimos 4 dígitos, ya contestado el aviso.

    Es solo para el comprobante: si Stripe no responde o la llave no tiene
    permiso, el pago se queda como estaba y no pasa nada.
    """
    try:
        tarjeta = stripe_gateway.datos_de_tarjeta(payment_intent)
        if not tarjeta.get("marca"):
            return
        from app.core.database import SessionLocal
        from app.modules.billing.models import Payment

        with SessionLocal() as s:
            pago = s.query(Payment).filter(Payment.reference == referencia).first()
            if pago:
                if pago.notes:
                    # Link no trae dígitos: se anota solo «Link».
                    anotacion = (
                        f"{tarjeta['marca']} ····{tarjeta['ultimos4']}"
                        if tarjeta.get("ultimos4") else tarjeta["marca"]
                    )
                    pago.notes = pago.notes.replace("tarjeta ····----", anotacion, 1)
                # Débito o crédito, según Stripe. Es para nosotros: el cliente no lo ve.
                if tarjeta.get("tipo") and not pago.tipo_tarjeta:
                    pago.tipo_tarjeta = tarjeta["tipo"]
                s.commit()
    except Exception:  # noqa: BLE001 — adorno: nunca debe molestar
        logging.getLogger("parotas.pagos").warning(
            "No se pudo anotar la tarjeta del pago %s", referencia, exc_info=True
        )


@router.post("/reservas/{folio}/pago", response_model=CobroOut)
def pagar_simulado(
    folio: str, tarjeta: TarjetaIn, request: Request, db: Session = Depends(get_db),
    token: Optional[str] = Depends(_token),
):
    """El cobro de mentiras, para desarrollar sin tocar Stripe.

    Con Stripe configurado esta ruta se niega: el camino bueno es /checkout.
    """
    _frenar(request, settings.PUBLICO_INTENTOS_POR_HORA * 3)
    return ReservaPublicaService(db).cobrar_simulado(folio, tarjeta, token)


@router.get("/reservas/{folio}", response_model=EstadoOut)
def estado(folio: str, request: Request, db: Session = Depends(get_db), token: Optional[str] = Depends(_token)):
    """Cómo va una reserva. Sin el QR ni los datos de los demás jugadores.

    Pide el token de la reserva; sin él, o con uno equivocado, contesta igual
    que si el folio no existiera. También cuenta intentos: es la ruta que un
    script usaría para probar tokens.
    """
    _frenar(request, settings.PUBLICO_INTENTOS_POR_HORA * 6)
    return ReservaPublicaService(db).estado(folio, token)
