"""Reserva hecha desde el sitio del club, sin cuenta.

Quien reserva por internet no es un concierge ni un recepcionista: es el
huésped. Eso cambia tres cosas respecto a una reserva del mostrador:

1. **No hay quién la levante.** Se usa una cuenta del sistema, "Reservas en
   línea", que no puede iniciar sesión. Existe para que la reserva tenga autor
   en la bitácora y para que caiga en público general con cero comisión —
   exactamente como la que levanta recepción cuando llega alguien sin hotel.

2. **Se aparta la salida mientras paga.** Entre que le da a pagar y que el
   banco responde pasan minutos. Si en ese rato la salida sigue a la venta,
   dos personas pagan el mismo tee time. Así que se crea la reserva en
   PENDIENTE —que ya toma el cupo— con hora de vencimiento. Si no paga, se
   cancela sola y el horario vuelve.

3. **El cobro no pasa por la caja.** Un cobro en línea no entra al cajón del
   mostrador, así que su pago se guarda sin turno de caja. El corte del día
   sigue cuadrando contra lo que de verdad hay en el cajón.

Las reglas del negocio NO se repiten aquí: se reusa `ReservationService_`,
que es donde viven el mínimo de cuatro para grupo, el cupo de la partida
abierta, las tarifas de twilight y el caddie que no se cobra. Este módulo solo
traduce entre el mundo público y ese servicio.
"""
import secrets
import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.shared.politicas import POLITICAS
from app.core.config import settings
from app.shared.practica import grupo_web_cerrado, revisar_grupo_web, revisar_practica_abierta
from app.core.exceptions import BusinessRuleError, NotFoundError, ValidationError
from app.modules.billing.models import Payment
from app.modules.booking.models import Reservation
from app.modules.booking.schemas import CompanionIn, PlayerIn, ReservationCreate
from app.modules.booking.service import AvailabilityService, ReservationService_
from app.modules.catalog.service import (
    AdditionalServiceService,
    ExchangeRateService,
    PricingService,
    ScheduleService,
    SettingsService,
)
from app.modules.identity.models import User
from app.modules.pagos import simulador, stripe_gateway
from app.shared.enums import (
    BookingModality,
    Currency,
    PaymentMethod,
    ReservationStatus,
    UserRole,
)
from app.shared.money import ZERO, money
from app.shared.tiempo import hoy as hoy_local, ya_paso

# Correo de la cuenta con la que quedan firmadas las reservas del sitio.
CUENTA_DEL_SITIO = "sitio@parotasgolf.com"

# Lo que se escribe en "quién levantó la reserva". No es un nombre inventado
# de persona a propósito: quien la levantó fue el huésped desde el sitio, y
# eso es lo que tiene que leer el operador en la pantalla.
QUIEN_RESERVA = "Reserva en línea"


logger = logging.getLogger("parotas.pagos")

class ReservaPublicaService:
    def __init__(self, db: Session):
        self.db = db
        self.reservas = ReservationService_(db)
        self.disponibilidad = AvailabilityService(db)
        self.ajustes = SettingsService(db)
        self.horarios = ScheduleService(db)
        self.precios = PricingService(db)
        self.servicios = AdditionalServiceService(db)
        self.cambio = ExchangeRateService(db)

    # ------------------------------------------------------------ la cuenta
    def cuenta_del_sitio(self) -> User:
        """La cuenta a cuyo nombre quedan las reservas del sitio.

        Levanta reservas como lo hace recepción (a quien llega sin hotel), pero
        su rol es SISTEMA: no tiene permiso para nada. Y está desactivada, así
        que nadie puede iniciar sesión con ella aunque adivinara la contraseña.
        Si alguien la reactivara o le cambiara el rol por error, aquí mismo se
        corrige en la siguiente reserva.

        Se da de alta sola la primera vez que alguien reserva. El sembrado
        también la crea, pero el sembrado solo corre con la base en blanco: en
        una base que ya estaba trabajando antes de que existiera el sitio, esa
        cuenta nunca aparecería, y la primera reserva del primer huésped
        moriría pidiendo que alguien entre al servidor a correr un script. La
        contraseña es basura aleatoria que nadie conoce ni necesita.
        """
        cuenta = self.db.execute(
            select(User).where(User.email == CUENTA_DEL_SITIO)
        ).scalars().first()
        if cuenta is not None:
            if cuenta.is_active or str(cuenta.role) != UserRole.SISTEMA.value:
                cuenta.is_active = False
                cuenta.role = UserRole.SISTEMA
                self.db.flush()
            return cuenta

        from app.core.security import hash_password

        cuenta = User(
            email=CUENTA_DEL_SITIO,
            full_name="Reservas en línea",
            hashed_password=hash_password(secrets.token_urlsafe(32)),
            role=UserRole.SISTEMA,
            is_active=False,
        )
        self.db.add(cuenta)
        self.db.flush()
        return cuenta

    # ------------------------------------------- apartados que ya vencieron
    def liberar_apartados_vencidos(self) -> int:
        """Devuelve a la venta las salidas de quien nunca terminó de pagar.

        Se llama antes de consultar disponibilidad y antes de apartar: así no
        hace falta un proceso aparte corriendo en segundo plano, y el horario
        se libera justo cuando alguien lo está buscando, que es cuando importa.
        """
        vencidas = self.db.execute(
            select(Reservation).where(
                Reservation.hold_expires_at.is_not(None),
                Reservation.hold_expires_at < datetime.utcnow(),
                Reservation.status == ReservationStatus.PENDIENTE,
            )
        ).scalars().all()

        cuenta = self.cuenta_del_sitio() if vencidas else None
        for reserva in vencidas:
            self.reservas.cancel(
                reserva.id,
                "Apartado vencido: no se completó el pago en línea",
                cuenta,
            )
        return len(vencidas)

    # ---------------------------------------------------------- el catálogo
    # Lo que el sitio muestra si nadie ha escrito otra cosa en Configuración.
    CONTACTO_BASE = {
        "telefono": "+52 55 2721 9345",
        "correo": "reservas@parotasgolf.com",
        "domicilio": "Bahías de Huatulco, Oaxaca",
    }

    def contacto(self) -> dict:
        """Teléfono, correo y domicilio del club, editables desde el sistema."""
        return {
            campo: (self.ajustes.get(f"contacto_{campo}") or base).strip()
            for campo, base in self.CONTACTO_BASE.items()
        }

    def hoteles_del_sitio(self) -> list:
        """Los hoteles con convenio, para que el huésped diga de cuál viene."""
        from app.modules.catalog.models import Hotel

        filas = self.db.execute(
            select(Hotel)
            .where(Hotel.is_active.is_(True), Hotel.is_direct.is_(False))
            .order_by(Hotel.name)
        ).scalars().all()
        return [{"id": h.id, "nombre": h.name} for h in filas]

    def textos_del_sitio(self) -> dict:
        """Lo que el administrador escribió para el sitio, por idioma. Un texto
        vacío no se manda: el sitio usa el de fábrica."""
        from app.modules.catalog.textos_sitio import IDIOMAS, TEXTOS_EDITABLES, clave_ajuste, idiomas_de

        salida = {}
        for idioma in IDIOMAS:
            propios = {}
            for clave in TEXTOS_EDITABLES:
                if idioma not in idiomas_de(clave):
                    continue
                valor = (self.ajustes.get(clave_ajuste(idioma, clave)) or "").strip()
                if valor:
                    propios[clave] = valor
            salida[idioma] = propios
        return salida

    def campo(self) -> dict:
        """Todo lo que el sitio necesita para pintar sus pantallas, de un jalón.

        Va en una sola llamada porque el sitio lo pide todo al abrir: partirlo
        en cinco endpoints solo haría cinco viajes para lo mismo.
        """
        configs = self.horarios.list_configs()
        config = configs[0] if configs else None

        tarifas = []
        for plan in self.precios.list_rates(active_only=True):
            # Individual ya no se vende; si queda alguna tarifa vieja, no se
            # publica para no ofrecer algo que el sistema va a rechazar.
            if plan.modality == BookingModality.INDIVIDUAL.value:
                continue
            tarifas.append({
                "modalidad": plan.modality,
                "hoyos": plan.holes,
                "categoria": plan.category,
                "dia": plan.day_type,
                "franja": plan.time_band,
                "precio": money(plan.price),
            })

        extras = []
        for s in self.servicios.list(active_only=True):
            if s.code == "REPLAY":
                continue  # el replay se vende en el mostrador, no por internet
            extras.append({
                "code": s.code,
                "nombre": s.name,
                "descripcion": s.description,
                "precio": money(s.price),
                "precio_fin": money(s.weekend_price) if s.weekend_price is not None else None,
                # El caddie no lo cobra el club: se le paga directo a él. El
                # precio se publica para que nadie llegue sin saber cuánto traer.
                "pago_directo": s.code == "CADDIE",
            })

        return {
            "hoteles": self.hoteles_del_sitio(),
            "textos": self.textos_del_sitio(),
            "primera_salida": config.start_time if config else None,
            "ultima_salida": config.end_time if config else None,
            "intervalo_minutos": config.interval_minutes if config else None,
            "cupo_por_salida": config.slot_capacity if config else 4,
            "cierre_de_campo": self.ajustes.cierre_de_campo(),
            "twilight_desde": self.ajustes.twilight_desde(),
            "tipo_de_cambio": self.cambio.current_rate(),
            "tarifas": tarifas,
            "extras": extras,
            "paquetes": self.paquetes(),
            "practica": self._precio_practica(),
            "contacto": self.contacto(),
            # Políticas y Reglamento, en los dos idiomas: el sitio las muestra
            # antes de pagar y el correo las repite.
            "politicas": POLITICAS,
            # El día de hoy del campo y hasta qué hora se reserva para hoy: el
            # sitio no debe adivinarlos con el reloj del navegador.
            "hoy": hoy_local(),
            "limite_mismo_dia": self.ajustes.hora_limite_del_dia().strftime("%H:%M"),
            "pga_activo": self.ajustes.pga_activo(),
            "minimo_grupo": self.PAQUETES[BookingModality.GRUPO]["minimo"],
            "cupo_partida_abierta": self.PAQUETES[BookingModality.PARTIDA_ABIERTA]["maximo"],
            "apartado_minutos": settings.APARTADO_MINUTOS,
            # Stripe le gana al simulador: si las dos están configuradas, se
            # cobra de verdad. Tener el simulador activo en un servidor con
            # Stripe sería la forma más fácil de confirmar reservas con
            # tarjetas inventadas.
            "cobro_disponible": stripe_gateway.disponible() or settings.PAGOS_SIMULADOS,
            "pasarela": (
                "stripe" if stripe_gateway.disponible()
                else "simulado" if settings.PAGOS_SIMULADOS
                else None
            ),
        }

    # ------------------------------------------------------ disponibilidad
    def salidas(self, dia: date, modalidad: Optional[str] = None) -> dict:
        """Las salidas de un día, con lo mínimo que el público puede saber.

        De una salida ocupada solo se dice que está ocupada. Ni quién reservó,
        ni de qué hotel, ni cuánta gente va: eso es de la operación del campo,
        y esta respuesta la puede pedir cualquiera.
        """
        self.liberar_apartados_vencidos()

        if dia < hoy_local():
            raise BusinessRuleError("Esa fecha ya pasó")
        if dia > hoy_local() + timedelta(days=settings.DISPONIBILIDAD_DIAS_MAX):
            raise BusinessRuleError("Todavía no abrimos reservaciones para esa fecha")

        admite_abiertas = self.reservas.dia_admite_abiertas(dia)
        twilight = self.ajustes.twilight_desde()
        limite = self.ajustes.hora_limite_del_dia()

        from app.shared.tiempo import dia_cerrado

        cerrado = (not settings.horarios_libres) and dia_cerrado(dia, limite)

        pedida = str(modalidad or "").upper()
        practica = pedida == BookingModality.PRACTICA.value
        if practica:
            revisar_practica_abierta(dia)
        tope_practica = self.PAQUETES[BookingModality.PRACTICA]["maximo"]

        salidas = []
        for slot in self.disponibilidad.day(dia):
            vencida = (not settings.horarios_libres) and ya_paso(slot.slot_date, slot.slot_time)
            libres = max(slot.capacity - slot.occupied, 0)
            # Una partida abierta cerrada a mano ya no admite a nadie aunque
            # le sobren lugares.
            if slot.open_closed:
                libres = 0
            # La práctica no toma la salida de golf: cualquier hora que no
            # esté bloqueada por un evento sirve como hora de llegada.
            from app.shared.enums import SlotStatus

            if slot.status == SlotStatus.BLOQUEADO:
                libres = 0
            elif practica:
                libres = 0 if slot.status == SlotStatus.BLOQUEADO else tope_practica
            elif pedida == BookingModality.GRUPO.value:
                # Un grupo toma la salida completa: solo sirve una salida sin
                # nadie, y su tamaño no lo limita el cupo de la franja.
                libres = (
                    self.PAQUETES[BookingModality.GRUPO]["maximo"]
                    if slot.status == SlotStatus.DISPONIBLE and not slot.open_closed
                    and not grupo_web_cerrado(dia)
                    else 0
                )
            elif pedida == BookingModality.PARTIDA_ABIERTA.value:
                # Una partida abierta solo se junta con otras abiertas: una
                # salida ya tomada por un grupo no se ofrece.
                if slot.status not in (SlotStatus.DISPONIBLE, SlotStatus.ABIERTA):
                    libres = 0
            salidas.append({
                "id": slot.id,
                "hora": slot.slot_time,
                "libres": 0 if (vencida or cerrado) else libres,
                # Salida con una partida abierta ya empezada: el sitio la marca
                # para que quien entra sepa que se junta con otros jugadores.
                "ocupados": slot.occupied if pedida == BookingModality.PARTIDA_ABIERTA.value else 0,
                "capacidad": slot.capacity,
                "abierta": bool(
                    pedida == BookingModality.PARTIDA_ABIERTA.value
                    and slot.status == SlotStatus.ABIERTA
                    and libres > 0
                    and not (vencida or cerrado)
                ),
                "twilight": bool(twilight and slot.slot_time >= twilight),
            })

        return {
            "fecha": dia,
            "dia_cerrado": cerrado,
            "admite_partida_abierta": admite_abiertas,
            "admite_grupo": not grupo_web_cerrado(dia),
            "cierre_de_campo": self.ajustes.cierre_de_campo(),
            "twilight_desde": twilight,
            "salidas": salidas,
        }

    # --------------------------------------------- el paquete y los límites
    # Lo mismo que ofrece el mostrador. Se escribe aquí y el sitio lo lee de
    # /campo en lugar de traerlo repetido en su propio código: el día que el
    # club cambie el mínimo de un grupo, cambia en los dos lados a la vez.
    PAQUETES = {
        BookingModality.GRUPO: {"minimo": 4, "maximo": 10},
        # La partida abierta se comparte: nunca puede pedir más que el cupo de
        # la franja, porque los demás lugares son de quien se junte.
        BookingModality.PARTIDA_ABIERTA: {"minimo": 1, "maximo": 4},
        # Zona de práctica: la hora es solo la de llegada, no toma la salida.
        BookingModality.PRACTICA: {"minimo": 1, "maximo": 8},
    }

    def _precio_practica(self) -> Optional[dict]:
        servicio = self.reservas.servicio_practica()
        if servicio is None:
            return None
        return {
            "precio": money(servicio.price),
            "precio_fin": money(servicio.weekend_price) if servicio.weekend_price is not None else None,
            "descripcion": servicio.description,
        }

    def paquetes(self) -> list:
        return [
            {
                "modalidad": m.value,
                "minimo": t["minimo"],
                "maximo": t["maximo"],
                "descripcion": self.ajustes.detalle_paquete(m.value),
            }
            for m, t in self.PAQUETES.items()
        ]

    def _modalidad(self, valor) -> BookingModality:
        try:
            return BookingModality(str(valor))
        except ValueError:
            raise ValidationError("Ese paquete no existe")

    def _revisar_paquete(self, modalidad: BookingModality, cuantos: int, dia: date) -> None:
        """Las dos reglas del paquete, antes de cotizar o de apartar.

        Se revisan aquí además de en `ReservationService_` para que el aviso
        salga mientras se llena el formulario, y no después de que el huésped
        ya le dio a pagar.
        """
        if modalidad == BookingModality.PRACTICA:
            revisar_practica_abierta(dia)
        if modalidad == BookingModality.GRUPO:
            revisar_grupo_web(dia)
        topes = self.PAQUETES[modalidad]
        if cuantos < topes["minimo"]:
            raise BusinessRuleError(
                f"Ese paquete necesita al menos {topes['minimo']} "
                f"jugador{'es' if topes['minimo'] > 1 else ''}."
            )
        if cuantos > topes["maximo"]:
            raise BusinessRuleError(
                f"Ese paquete admite hasta {topes['maximo']} jugadores."
            )
        if modalidad == BookingModality.PARTIDA_ABIERTA and not self.reservas.dia_admite_abiertas(dia):
            raise BusinessRuleError(
                "Ese día el campo no está armando partidas abiertas. Reserve "
                "con cuatro jugadores o elija otra fecha."
            )

    # ------------------------------------------------------- la cotización
    def cotizar(self, datos) -> dict:
        """Lo que va a costar, calculado por el servidor.

        El sitio **no** saca este número por su cuenta. La tarifa que aplica
        sale de una cascada de cuatro niveles —franja, día, modalidad, edad—
        que vive en `PricingService`; una copia de esa cascada en JavaScript
        se desincroniza el día que el club mueva un precio, y entonces el
        huésped vería un total y Stripe le cobraría otro. Así que la pantalla
        pregunta y pinta la respuesta.
        """
        slot = self.disponibilidad.slots.get(datos.tee_slot_id)
        if slot is None:
            raise NotFoundError("Esa salida no existe")
        modalidad = self._modalidad(datos.modalidad)
        self._revisar_paquete(modalidad, len(datos.jugadores), slot.slot_date)

        renglones = []
        green_fees = ZERO
        for i, j in enumerate(datos.jugadores):
            precio, categoria = self._tarifa(
                modalidad=modalidad,
                hoyos=datos.hoyos,
                edad=j.edad,
                local=j.local,
                slot=slot,
            )
            renglones.append({
                "nombre": (j.nombre or "").strip() or f"Jugador {i + 1}",
                "categoria": categoria.value,
                "green_fee": money(precio),
            })
            green_fees += money(precio)

        sets = sum(1 for j in datos.jugadores if j.bastones)
        bastones = self._servicio("BASTONES")
        precio_sets = money(bastones.price) * sets if bastones else ZERO

        caddie = self._servicio("CADDIE")

        # Zona de práctica: un pase por jugador que la marque.
        practica = None if modalidad == BookingModality.PRACTICA else self._servicio("PRACTICA")
        pases = sum(1 for j in datos.jugadores if j.practica) if practica else 0
        if pases:
            revisar_practica_abierta(slot.slot_date)
        precio_practica = money(practica.price_on(slot.slot_date)) if practica else ZERO
        subtotal_practica = precio_practica * pases

        # Quien acompaña y no juega: $800 por persona (servicio ACOMPANANTE).
        acompanantes = len(getattr(datos, "acompanantes", None) or [])
        servicio_acomp = self._servicio("ACOMPANANTE")
        precio_acomp = money(servicio_acomp.price) if servicio_acomp else ZERO
        subtotal_acomp = precio_acomp * acompanantes if servicio_acomp else ZERO

        return {
            "modalidad": modalidad.value,
            "hoyos": 0 if modalidad == BookingModality.PRACTICA else datos.hoyos,
            "fecha": slot.slot_date,
            "hora": slot.slot_time,
            "twilight": bool(
                self.ajustes.twilight_desde()
                and slot.slot_time >= self.ajustes.twilight_desde()
            ),
            "jugadores": renglones,
            "green_fees": green_fees,
            "sets_bastones": sets,
            "precio_bastones": money(bastones.price) if bastones else ZERO,
            "subtotal_bastones": precio_sets,
            "pases_practica": pases,
            "precio_practica": precio_practica if practica else None,
            "subtotal_practica": subtotal_practica,
            "acompanantes": acompanantes if servicio_acomp else 0,
            "precio_acompanante": precio_acomp if servicio_acomp else None,
            "subtotal_acompanantes": subtotal_acomp,
            "total": green_fees + precio_sets + subtotal_practica + subtotal_acomp,
            # Aparte del total a propósito: el club no cobra el caddie, se le
            # paga directo a él. Va en la respuesta solo para que el sitio
            # pueda decir cuánto traer.
            "caddie_por_persona": money(caddie.price) if caddie else None,
        }

    def _tarifa(self, *, modalidad: BookingModality, hoyos: int, edad, local: bool, slot):
        """La tarifa que aplica, con un aviso que un huésped pueda leer.

        Si falta la combinación en el tarifario, `PricingService` contesta
        "dela de alta en Control del sistema › Tarifas", que es la frase
        correcta para quien administra el campo y una grosería para un turista
        que solo quiere jugar. Pasa de verdad: hoy no hay precio de menor a 9
        hoyos. Así que aquí se traduce.
        """
        categoria = self._categoria(edad)
        try:
            # Devuelve (precio, categoría con la que se cobra): la de local si
            # aplica ese día, si no la de adulto. La práctica cobra el precio
            # de la zona de práctica.
            return self.reservas.tarifa_jugador(
                modality=modalidad,
                holes=hoyos,
                age=edad,
                category=categoria,
                is_local=local,
                on_date=slot.slot_date,
                at_time=slot.slot_time,
            )
        except NotFoundError:
            quien = "los junior" if str(categoria).endswith("INFANTIL") else "esa categoría"
            raise BusinessRuleError(
                f"Todavía no vendemos {hoyos} hoyos para {quien} por internet. "
                f"Elija el recorrido completo o llámenos y lo acomodamos."
            )

    def _categoria(self, edad: Optional[int]):
        """La misma regla que usa el mostrador: 16 años o menos es junior."""
        from app.shared.enums import PlayerCategory, es_junior

        return PlayerCategory.INFANTIL if es_junior(edad) else PlayerCategory.ADULTO

    def _servicio(self, code: str):
        return next(
            (s for s in self.servicios.list(active_only=True) if s.code == code),
            None,
        )

    # ------------------------------------------------------- apartar salida
    def apartar(self, datos, ip: Optional[str] = None) -> Reservation:
        """Crea la reserva en PENDIENTE y le pone hora de vencimiento.

        A partir de aquí la salida ya es suya, pero solo por unos minutos.
        """
        self.liberar_apartados_vencidos()

        cuenta = self.cuenta_del_sitio()
        modalidad = self._modalidad(datos.modalidad)
        self._revisar_paquete(modalidad, len(datos.jugadores), datos.fecha)

        # Se revisa el tarifario antes de crear nada. `ReservationService_`
        # lo vuelve a resolver, pero si falta una combinación contesta con la
        # frase del administrador; aquí se adelanta para que el huésped lea
        # algo que le sirva.
        slot = self.disponibilidad.slots.get(datos.tee_slot_id)
        if slot is None:
            raise NotFoundError("Esa salida no existe")
        if modalidad == BookingModality.GRUPO:
            revisar_grupo_web(slot.slot_date)
        for j in datos.jugadores:
            self._tarifa(
                modalidad=modalidad,
                hoyos=datos.hoyos,
                edad=j.edad,
                local=j.local,
                slot=slot,
            )

        # El primero de la lista es el titular: es quien pone el correo y a
        # quien le llega el pase. El sitio lo manda siempre en primer lugar.
        es_practica = modalidad == BookingModality.PRACTICA
        players = []
        for i, j in enumerate(datos.jugadores):
            players.append(
                PlayerIn(
                    full_name=j.nombre.strip(),
                    age=j.edad,
                    is_holder=(i == 0),
                    # En práctica no hay hándicap, GHIN ni PGA que anotar.
                    pga_code=None if es_practica else (j.pga or None),
                    # Un solo dato: el jugador da su hándicap o su GHIN, y lo
                    # que el club necesita es tenerlo anotado.
                    handicap=None if es_practica else (j.handicap or None),
                    club_hand=(j.bastones or None),
                    is_local=False if es_practica else j.local,
                )
            )

        sets = sum(1 for j in datos.jugadores if j.bastones)
        servicios = []
        if sets:
            bastones = self._servicio("BASTONES")
            if bastones:
                servicios.append({"service_id": bastones.id, "quantity": sets})
        pases = 0 if es_practica else sum(1 for j in datos.jugadores if j.practica)
        if pases:
            practica = self._servicio("PRACTICA")
            if practica:
                servicios.append({"service_id": practica.id, "quantity": pases})

        titular = datos.jugadores[0]
        cuerpo = ReservationCreate(
            tee_slot_id=datos.tee_slot_id,
            modality=modalidad,
            holes=datos.hoyos,
            holder_name=titular.nombre.strip(),
            holder_email=datos.correo,
            holder_phone=datos.telefono,
            holder_room=(datos.habitacion or "").strip() or None,
            booked_by_name=QUIEN_RESERVA,
            players=players,
            companions=[
                CompanionIn(full_name=a.nombre.strip(), age=a.edad)
                for a in (getattr(datos, "acompanantes", None) or [])
            ],
            services=servicios,
            notes=(
                f"Reserva desde el sitio del club{f' · {ip}' if ip else ''}"
                " · Aceptó políticas y aviso de privacidad"
                + (f"\nComentario del cliente: {datos.comentario}" if datos.comentario else "")
            ),
        )

        # Sin pase todavía: esto es un apartado, no una reserva. El QR sale
        # cuando el dinero entra.
        reserva = self.reservas.create(
            cuerpo, cuenta, mandar_pase=False, hotel_de_origen_id=datos.hotel_id
        )

        # El apartado. Se escribe después de crear porque hasta aquí ya se sabe
        # que la salida estaba libre y que el cupo se tomó.
        reserva.hold_expires_at = datetime.utcnow() + timedelta(
            minutes=settings.APARTADO_MINUTOS
        )
        # La llave del huésped. El folio solo no alcanza: se adivina.
        reserva.public_token = secrets.token_urlsafe(24)
        reserva.idioma = datos.idioma
        self.db.commit()
        self.db.refresh(reserva)
        return reserva

    # --------------------------------------------------------------- cobro
    # --------------------------------------------------------------- cobro
    def _reserva(self, folio: str) -> Reservation:
        reserva = self.db.execute(
            select(Reservation).where(Reservation.folio == folio.upper().strip())
        ).scalars().first()
        if reserva is None:
            raise NotFoundError("No encontramos esa reserva")
        return reserva

    def _reserva_del_huesped(self, folio: str, token: Optional[str]) -> Reservation:
        """La reserva, pero solo si quien pregunta trae su token.

        Folio inexistente, token ausente y token equivocado contestan lo mismo:
        así nadie puede recorrer folios para ver cuáles existen. La comparación
        es de tiempo constante.
        """
        reserva = self.db.execute(
            select(Reservation).where(Reservation.folio == folio.upper().strip())
        ).scalars().first()
        guardado = getattr(reserva, "public_token", None) if reserva else None
        if not guardado or not token or not secrets.compare_digest(
            guardado.encode(), token.strip().encode()
        ):
            raise NotFoundError("No encontramos esa reserva")
        return reserva

    def _apartado_vigente(self, reserva: Reservation) -> None:
        """Revisa que la salida siga siendo suya antes de dejarlo pagar."""
        estado = ReservationStatus(str(reserva.status))
        if estado == ReservationStatus.CANCELADA:
            raise BusinessRuleError(
                "El apartado de esa salida venció y el horario volvió a la "
                "venta. Elija otra salida."
            )
        if estado != ReservationStatus.PENDIENTE:
            raise BusinessRuleError("Esa reserva ya está confirmada")
        if reserva.hold_expires_at and reserva.hold_expires_at < datetime.utcnow():
            # Se cancela en el momento, para que el horario no se quede trabado
            # esperando al barrido de la siguiente consulta.
            self.reservas.cancel(
                reserva.id,
                "Apartado vencido: no se completó el pago en línea",
                self.cuenta_del_sitio(),
            )
            raise BusinessRuleError(
                "Se acabó el tiempo para pagar y la salida volvió a la venta. "
                "Vuelva a elegir un horario."
            )

    def soltar(self, folio: str, token: Optional[str]) -> dict:
        """Deshace un apartado que nunca se pagó.

        Es lo que pasa cuando el huésped le da para atrás en la página de
        Stripe. Antes la salida se quedaba apartada hasta que venciera el
        plazo, y el sitio le decía «su salida quedó apartada, le llamamos» —
        una promesa que nadie pidió y que además dejaba el horario muerto
        media hora.

        Solo suelta apartados: una reserva ya confirmada o una del mostrador
        no se tocan desde aquí, aunque alguien teclee su folio. Y es seguro
        llamarla dos veces, porque la segunda ya la encuentra cancelada.
        """
        reserva = self._reserva_del_huesped(folio, token)
        estado = ReservationStatus(str(reserva.status))

        if estado == ReservationStatus.CANCELADA:
            return {"estado": "CANCELADA", "folio": reserva.folio}

        if estado != ReservationStatus.PENDIENTE or reserva.hold_expires_at is None:
            raise BusinessRuleError(
                "Esa reserva ya no se puede soltar desde el sitio. "
                "Comuníquese con el club."
            )

        self.reservas.cancel(
            reserva.id,
            "El huésped no completó el pago en línea",
            self.cuenta_del_sitio(),
        )
        return {"estado": "CANCELADA", "folio": reserva.folio}

    def iniciar_cobro(self, folio: str, token: Optional[str]) -> dict:
        """Abre la página de pago de Stripe para una reserva apartada.

        Devuelve la dirección a la que hay que mandar al huésped. El monto sale
        de la reserva, nunca de lo que mande el navegador.
        """
        reserva = self._reserva_del_huesped(folio, token)
        self._apartado_vigente(reserva)

        if not stripe_gateway.disponible():
            raise BusinessRuleError(
                "El cobro en línea todavía no está configurado. Comuníquese "
                "con el club para confirmar su reserva."
            )

        slot = reserva.tee_slot
        cuando = (
            f"{slot.slot_date.strftime('%d/%m/%Y')} a las "
            f"{slot.slot_time.strftime('%H:%M')}"
            if slot else ""
        )
        jugadores = len(reserva.players)

        sesion = stripe_gateway.crear_sesion(
            folio=reserva.folio,
            total=money(reserva.total),
            descripcion=(
                (
                    f"Zona de práctica · {jugadores} persona{'s' if jugadores > 1 else ''}"
                    if str(reserva.modality) == BookingModality.PRACTICA.value
                    else f"{jugadores} jugador{'es' if jugadores > 1 else ''}"
                )
                + f" · {cuando} · Las Parotas, Club de Golf Huatulco"
            ),
            correo=reserva.holder_email,
            # La sesión de pago caduca junto con el apartado de la salida.
            vence_en=int(reserva.hold_expires_at.replace(tzinfo=timezone.utc).timestamp()),
            token=reserva.public_token,
        )
        reserva.stripe_session_id = sesion["id"]
        self.db.commit()
        return {"url": sesion["url"], "folio": reserva.folio}

    # ------------------------------------------------- lo que avisa Stripe
    def confirmar_pago(self, *, folio: str, referencia: str, monto_centavos: int,
                       marca: Optional[str] = None, ultimos4: Optional[str] = None,
                       payment_intent: Optional[str] = None,
                       moneda: str = "mxn") -> dict:
        """Registra el cobro y confirma la reserva. Lo llama el webhook.

        Tiene que aguantar que lo llamen dos veces con lo mismo: Stripe reintenta
        sus avisos si no contestamos rápido, y cobrar dos veces la misma partida
        sería peor que perder el aviso.
        """
        reserva = self._reserva(folio)

        ya_registrado = self.db.execute(
            select(Payment).where(
                Payment.reservation_id == reserva.id,
                Payment.reference == referencia,
            )
        ).scalars().first()
        if ya_registrado:
            return {"estado": "ya_estaba", "folio": reserva.folio}

        estado = ReservationStatus(str(reserva.status))

        # El caso feo: el pago entró justo cuando el apartado ya había vencido y
        # la salida volvió a la venta. Quedarse con el dinero de una partida que
        # el huésped no va a poder jugar no es una opción, así que se devuelve.
        if estado == ReservationStatus.CANCELADA:
            devolucion = None
            if payment_intent:
                try:
                    devolucion = stripe_gateway.devolver(payment_intent)
                except Exception:   # noqa: BLE001 — se registra y sigue
                    devolucion = None
            self.db.add(Payment(
                reservation_id=reserva.id,
                cash_session_id=None,
                currency=Currency.MXN,
                amount=money(Decimal(monto_centavos) / Decimal(100)),
                exchange_rate_applied=reserva.exchange_rate_applied,
                amount_mxn=money(Decimal(monto_centavos) / Decimal(100)),
                change_mxn=ZERO,
                method=PaymentMethod.PAGO_EN_LINEA,
                reference=referencia,
                notes=(
                    "Pago recibido con el apartado ya vencido. "
                    + (f"Devuelto: {devolucion}" if devolucion
                       else "NO SE PUDO DEVOLVER AUTOMÁTICAMENTE — revisar en Stripe")
                ),
                received_by_id=self.cuenta_del_sitio().id,
            ))
            try:
                self.db.commit()
            except IntegrityError:
                self.db.rollback()
                return {"estado": "ya_estaba", "folio": reserva.folio}
            return {"estado": "devuelto", "folio": reserva.folio}

        monto = money(Decimal(monto_centavos) / Decimal(100))

        # Lo cobrado tiene que ser lo que la reserva vale. Si no coincide, el
        # dinero se registra (existe, y hay que poder verlo) pero la reserva NO
        # se confirma: queda pendiente y marcada para que una persona decida.
        # Se le quita el vencimiento para que no se cancele sola con el dinero
        # ya cobrado.
        esperado = money(Decimal(reserva.total))
        distinto = (str(moneda).lower() != "mxn") or (monto != esperado)

        notas = f"Pago en línea · {marca or 'tarjeta'} ····{ultimos4 or '----'}"
        if distinto:
            notas = (
                f"REVISAR: se cobró {monto} {str(moneda).upper()} y la reserva vale "
                f"{esperado} MXN. La reserva no se confirmó sola. · {notas}"
            )
        self.db.add(Payment(
            reservation_id=reserva.id,
            # Sin turno de caja: un cobro por internet no entra al cajón del
            # mostrador, y mezclarlo descuadraría el corte del día.
            cash_session_id=None,
            currency=Currency.MXN,
            amount=monto,
            exchange_rate_applied=reserva.exchange_rate_applied,
            amount_mxn=monto,
            change_mxn=ZERO,
            method=PaymentMethod.PAGO_EN_LINEA,
            reference=referencia,
            notes=notas,
            received_by_id=self.cuenta_del_sitio().id,
        ))
        reserva.hold_expires_at = None
        try:
            self.db.commit()
        except IntegrityError:
            # Otro aviso idéntico ganó la carrera y ya registró este pago: el
            # candado de la base lo rechazó. No es un error, es el repetido.
            self.db.rollback()
            return {"estado": "ya_estaba", "folio": reserva.folio}

        if distinto:
            logger.error(
                "Pago con monto distinto en %s: cobrado %s %s, esperado %s MXN (%s)",
                reserva.folio, monto, moneda, esperado, referencia,
            )
            return {"estado": "monto_distinto", "folio": reserva.folio}

        if estado == ReservationStatus.PENDIENTE:
            # Confirmar pasa por la máquina de estados y avisa a las pantallas
            # del campo, que es como se entera el operador de que entró una
            # reserva mientras no había nadie en el mostrador.
            self.reservas.confirm(reserva.id, self.cuenta_del_sitio())
            # Y aquí sale el pase con el QR: hasta ahora hay algo que prometer.
            self.db.refresh(reserva)
            self.reservas._mandar_pase(reserva)

        self.db.refresh(reserva)
        return {"estado": "confirmada", "folio": reserva.folio}

    def cobrar_simulado(self, folio: str, tarjeta, token: Optional[str]) -> dict:
        """El cobro de mentiras, para desarrollar sin tocar Stripe.

        Solo corre si Stripe NO está configurado y el simulador está prendido a
        mano. Stripe le gana siempre: tener los dos activos y que mandara este
        sería la forma más fácil de confirmar reservas con tarjetas inventadas.
        """
        if stripe_gateway.disponible() or not settings.PAGOS_SIMULADOS:
            raise BusinessRuleError(
                "El cobro simulado no está disponible."
            )

        reserva = self._reserva_del_huesped(folio, token)
        self._apartado_vigente(reserva)

        resultado = simulador.cobrar(
            numero=tarjeta.numero,
            mes=tarjeta.mes,
            anio=tarjeta.anio,
            cvv=tarjeta.cvv,
            nombre=tarjeta.nombre,
        )
        if not resultado.aprobado:
            # Un rechazo no suelta la salida: el huésped puede reintentar con
            # otra tarjeta mientras le dure el apartado.
            return {
                "aprobado": False,
                "motivo": resultado.motivo,
                "folio": reserva.folio,
                "vence": reserva.hold_expires_at,
            }

        self.confirmar_pago(
            folio=reserva.folio,
            referencia=resultado.referencia,
            monto_centavos=int(money(reserva.total) * 100),
            marca=resultado.marca,
            ultimos4=resultado.ultimos4,
        )
        return {
            "aprobado": True,
            "folio": reserva.folio,
            "referencia": resultado.referencia,
            "marca": resultado.marca,
            "ultimos4": resultado.ultimos4,
            "total": money(reserva.total),
        }

    # ------------------------------------------------------- consulta final
    def estado(self, folio: str, token: Optional[str]) -> dict:
        """Lo que el huésped puede ver de su propia reserva.

        Deliberadamente corto: folio, día, hora, cuántos y cuánto. Ni el QR ni
        los datos de los demás, porque un folio se adivina más fácil que un
        token y esta ruta no pide sesión. Por eso se exige el token que se
        entregó al apartar: sin él la respuesta es la misma que si el folio no
        existiera.
        """
        reserva = self._reserva_del_huesped(folio, token)

        slot = reserva.tee_slot
        # SQLAlchemy devuelve la columna como texto, no como el enum.
        estado = ReservationStatus(str(reserva.status))
        return {
            "folio": reserva.folio,
            # Al huésped le basta saber si ya quedó. Los estados de la
            # operación —en mostrador, en juego, finalizada— son del campo.
            "estado": (
                estado.value
                if estado in (ReservationStatus.PENDIENTE, ReservationStatus.CANCELADA)
                else "CONFIRMADA"
            ),
            "fecha": slot.slot_date if slot else None,
            "hora": slot.slot_time if slot else None,
            "jugadores": len(reserva.players),
            "modalidad": str(reserva.modality),
            "titular": reserva.holder_name,
            "total": money(reserva.total),
            "vence": reserva.hold_expires_at,
        }
