/**
 * Reservar: el mismo expediente que levanta el mostrador, por internet.
 *
 * Lo que pide es lo que pide el sistema —paquete y recorrido, fecha y horario,
 * titular y jugadores, revisión— menos lo del hotel, que aquí no aplica: quien
 * reserva por el sitio llega por su cuenta y cae en venta directa.
 *
 * Va por pasos, uno a la vez, y no porque esté de moda: los cuatro bloques
 * juntos no caben en el panel, y el sitio entero está hecho de una idea a la
 * vez. Cada paso revisa lo suyo antes de dejar pasar al siguiente, así que
 * nadie llega al botón de pagar con un campo a medias.
 *
 * **El total lo calcula el servidor.** Esta pantalla no multiplica nada: manda
 * la lista de jugadores a /cotizacion y pinta lo que le contesten. La tarifa
 * que aplica sale de una cascada de cuatro niveles (franja de twilight, día de
 * la semana, modalidad, edad) y una copia de esa cascada aquí se
 * desincronizaría el día que el club mueva un precio — el huésped vería un
 * número y Stripe le cobraría otro.
 *
 * El caddie no es un renglón de la cuenta porque el club no lo cobra: se le
 * paga directo a él. Va aparte, con su propio trato visual, para que nadie
 * crea que lo está comprando aquí.
 */
import { useEffect, useMemo, useRef, useState } from 'react';

import { api } from '../../datos/api';
import { problema } from '../../datos/avisos';
import {
  EXTRAS,
  HORARIO,
  PAQUETES,
  enDolares,
  esFinDeSemana,
  pesos,
} from '../../datos/campo';
import { useIdioma } from '../../datos/idioma';

/**
 * La fecha de hoy en la zona del equipo, escrita AAAA-MM-DD.
 *
 * Antes se usaba `toISOString()`, que cuenta en UTC: a partir de las 6 pm en
 * México ya era "mañana" y el calendario no dejaba elegir hoy. Se prefiere el
 * día del campo que manda el servidor (`campo.hoy`); esto es solo el respaldo.
 */
function hoyLocal() {
  const d = new Date();
  const dos = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}`;
}

/** El día siguiente a una fecha AAAA-MM-DD. */
function diaSiguiente(iso) {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + 1);
  const dos = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}`;
}

/**
 * «sábado 12 de octubre» o «Saturday, October 12».
 *
 * El formato no se escribe a mano: `Intl` ya sabe que en español el día va
 * antes del mes y en inglés al revés, y sabe los nombres de los meses en los
 * dos. Un diccionario de meses propio sería trabajo para reinventar esto peor.
 * Se construye uno por idioma y se guardan, porque armar un `DateTimeFormat`
 * no es gratis y aquí se llama en cada pintada.
 */
const FORMATOS = {};
const diaEnPalabras = (iso, idioma = 'es') => {
  const etiqueta = idioma === 'en' ? 'en-US' : 'es-MX';
  FORMATOS[etiqueta] ||= new Intl.DateTimeFormat(etiqueta, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  });
  return FORMATOS[etiqueta].format(new Date(`${iso}T12:00:00`));
};

const hhmm = (h) => String(h || '').slice(0, 5);

const PASOS = ['reservar.paso1', 'reservar.paso2', 'reservar.paso3', 'reservar.paso4'];

const entrada =
  'rounded-sm border border-arena/25 bg-arena/[0.07] px-3 py-2 font-texto ' +
  'text-[0.95rem] text-arena outline-none transition placeholder:text-arena/75 ' +
  'focus:border-hoja focus:bg-arena/10';

const jugadorNuevo = () => ({
  nombre: '',
  edad: '',
  handicap: '',
  pga: '',
  bastones: '', // '' = trae los suyos · DIESTRO · ZURDO
  local: false, // vive en Huatulco: tarifa local, con credencial
  practica: false, // pase a la zona de práctica
});

/** 16 años o menos paga junior: la misma regla que el servidor. */
const esJunior = (edad) => Boolean(edad) && Number(edad) <= 16;

const CORREO = /^[^\s@]+@[^\s@]+\.[a-zA-Z]{2,}$/;

export default function Reservar({ campo, llegada, onLimpiarLlegada }) {
  const { idioma, t, propio } = useIdioma();
  const [paso, setPaso] = useState(0);

  const [paquete, setPaquete] = useState('GRUPO');
  const [hoyos, setHoyos] = useState(18);
  const [fecha, setFecha] = useState(campo?.hoy || hoyLocal());
  // Mientras el visitante no toque el calendario, el sitio puede moverle la fecha
  // al primer día que sí se pueda reservar.
  const [fechaTocada, setFechaTocada] = useState(false);
  const hoyDelCampo = campo?.hoy || hoyLocal();
  const pgaActivo = Boolean(campo?.pga_activo);
  const [slot, setSlot] = useState(null);
  const [jugadores, setJugadores] = useState([jugadorNuevo()]);
  // Quien acompaña y no juega: no toma lugar en la salida, paga su lugar en el carrito.
  const [acompanantes, setAcompanantes] = useState([]);
  const [contacto, setContacto] = useState({ correo: '', telefono: '' });
  // ¿Viene de un hotel con convenio? Solo sirve para que ese hotel reconozca la
  // reserva; el precio es el mismo.
  const [huesped, setHuesped] = useState(false);
  const [hotelId, setHotelId] = useState('');
  const [habitacion, setHabitacion] = useState('');
  const [comentario, setComentario] = useState('');
  const [leyoPoliticas, setLeyoPoliticas] = useState(false);
  const [leyoAviso, setLeyoAviso] = useState(false);
  const hoteles = campo?.hoteles ?? [];

  const [dia, setDia] = useState(null);
  const [cotizacion, setCotizacion] = useState(null);
  const [cargando, setCargando] = useState(false);
  const [aviso, setAviso] = useState(null);
  const [listo, setListo] = useState(null);

  const paquetes = campo?.paquetes?.length ? campo.paquetes : PAQUETES;
  // Zona de práctica: sin hoyos, sin hándicap ni PGA; la hora es de llegada.
  const esPractica = paquete === 'PRACTICA';
  const precioPaquetePractica = campo?.practica ?? null;
  const topes =
    paquetes.find((p) => p.modalidad === paquete) ||
    PAQUETES.find((p) => p.modalidad === paquete);

  // --------------------------------------------------- volver de pagar
  //
  // Dos regresos distintos, y durante un rato los traté igual, que era el
  // error. Quien pagó vuelve con su reserva hecha. Quien le dio para atrás en
  // Stripe no reservó nada: su apartado se suelta aquí mismo, el horario
  // vuelve a la venta y se le dice con todas sus letras que no hay reserva.
  // Antes se le mostraba su folio y un «le llamamos para confirmarla» —una
  // promesa que nadie pidió, por una salida que él decidió no pagar.
  //
  // El estado se consulta en lugar de creerle a la liga: a la página de
  // "listo" se llega tecleándola.
  useEffect(() => {
    if (!llegada?.folio) return undefined;
    let vigente = true;

    if (llegada.cancelado) {
      api
        .soltar(llegada.folio, llegada.token)
        .catch(() => {})
        .finally(() => {
          if (!vigente) return;
          onLimpiarLlegada?.();
          problema(t('cancelado.titulo'), t('cancelado.cuerpo'), t('dialogo.entendido'));
        });
      return () => {
        vigente = false;
      };
    }

    api
      .estado(llegada.folio, llegada.token)
      .then((r) => {
        if (!vigente) return;
        // Puede volver antes de que llegue el aviso de Stripe. Si está
        // pagada se enseña; si no, se le dice que estamos confirmando.
        setListo(r);
      })
      .catch(() => vigente && setAviso(t('listo.noEncontrada')));
    return () => {
      vigente = false;
    };
  }, [llegada]);

  // ------------------------------------------------------- disponibilidad
  useEffect(() => setSlot(null), [fecha, paquete]);

  useEffect(() => {
    if (listo) return undefined;
    let vigente = true;
    setCargando(true);
    api
      .disponibilidad(fecha, paquete)
      .then((d) => vigente && setDia(d))
      .catch((e) => {
        if (!vigente) return;
        setDia(null);
        setAviso(e.sinConexion ? t('reservar.sinConexion') : e.message);
      })
      .finally(() => vigente && setCargando(false));
    return () => {
      vigente = false;
    };
    // La práctica consulta horas de llegada, no salidas de golf.
  }, [fecha, listo, paquete]);

  // Si el campo ya no recibe reservas para hoy (pasó la hora límite) y el
  // visitante no ha elegido fecha, se le pone la de mañana.
  useEffect(() => {
    if (!fechaTocada && dia?.dia_cerrado && fecha === hoyDelCampo) {
      setFecha(diaSiguiente(fecha));
    }
  }, [dia, fechaTocada, fecha, hoyDelCampo]);

  // Cuando llega el día del campo y nadie ha tocado el calendario, se usa ese.
  useEffect(() => {
    if (!fechaTocada && campo?.hoy && fecha < campo.hoy) setFecha(campo.hoy);
  }, [campo?.hoy]);

  // El campo puede cerrar la partida abierta por día completo. Si estaba
  // elegida y el día no la admite, se cambia a Grupo y se avisa, en vez de
  // dejar que el servidor rechace la reserva al final.
  useEffect(() => {
    if (dia && !dia.admite_partida_abierta && paquete === 'PARTIDA_ABIERTA') {
      setPaquete('GRUPO');
      setAviso(t('reservar.cambioPaquete', { dia: diaEnPalabras(fecha, idioma) }));
    }
  }, [dia, paquete, fecha, idioma]);

  // Hay fechas en que el sitio no vende grupos: se pasa a partida abierta.
  useEffect(() => {
    if (dia && dia.admite_grupo === false && paquete === 'GRUPO') {
      setPaquete('PARTIDA_ABIERTA');
      setAviso(t('reservar.sinGrupo', { dia: diaEnPalabras(fecha, idioma) }));
    }
  }, [dia, paquete, fecha, idioma]);

  // Si el paquete nuevo pide más gente de la que hay capturada, se completan
  // los renglones; si admite menos, se recortan los de atrás.
  useEffect(() => {
    if (!topes) return;
    setJugadores((actuales) => {
      if (actuales.length < topes.minimo) {
        return [
          ...actuales,
          ...Array.from({ length: topes.minimo - actuales.length }, jugadorNuevo),
        ];
      }
      if (actuales.length > topes.maximo) return actuales.slice(0, topes.maximo);
      // Partida abierta y práctica arrancan con un solo jugador: si los
      // renglones de más están vacíos (venían de Grupo, que pide cuatro), se
      // quitan. Si ya tienen nombre, no se tocan.
      if (
        topes.minimo === 1 &&
        actuales.length > 1 &&
        actuales.slice(1).every((j) => !j.nombre.trim() && !j.edad)
      ) {
        return actuales.slice(0, 1);
      }
      return actuales;
    });
  }, [paquete, topes?.minimo, topes?.maximo]);

  // ---------------------------------------------------------- cotización
  // Se vuelve a pedir cada vez que cambia algo que mueve el precio. Con un
  // respiro de por medio: escribir una edad dispara tres cambios de estado y
  // no hay por qué hacer tres viajes.
  const nombresListos =
    jugadores.every((j) => j.nombre.trim().length >= 3) &&
    acompanantes.every((a) => a.nombre.trim().length >= 3);
  const firma = JSON.stringify([
    slot,
    paquete,
    hoyos,
    jugadores.map((j) => [j.nombre.trim(), j.edad, j.bastones, j.local, j.practica]),
    acompanantes.map((a) => [a.nombre.trim(), a.edad]),
  ]);
  const ultimaFirma = useRef(null);

  useEffect(() => {
    if (!slot || !nombresListos || listo) {
      setCotizacion(null);
      // Sin esto, borrar una letra del nombre y volver a escribirla dejaba la
      // misma firma que la última cotización: el efecto se saltaba la
      // petición y el total se quedaba en «Calculando…» para siempre.
      ultimaFirma.current = null;
      return undefined;
    }
    if (ultimaFirma.current === firma) return undefined;

    let vigente = true;
    const t = setTimeout(() => {
      api
        .cotizar({
          tee_slot_id: slot,
          modalidad: paquete,
          hoyos: Number(hoyos),
          jugadores: aCuerpo(jugadores),
          acompanantes: aAcompanantes(acompanantes),
        })
        .then((q) => {
          if (!vigente) return;
          ultimaFirma.current = firma;
          setCotizacion(q);
          setAviso(null);
        })
        .catch((e) => {
          if (!vigente) return;
          ultimaFirma.current = null;
          setCotizacion(null);
          setAviso(e.message);
        });
    }, 350);

    return () => {
      vigente = false;
      clearTimeout(t);
    };
  }, [firma, slot, nombresListos, listo]);

  // ------------------------------------------------------------- piezas
  const caddie =
    campo?.extras?.find((e) => e.code === 'CADDIE') ??
    EXTRAS.find((e) => e.code === 'CADDIE');
  const precioBastones = Number(
    cotizacion?.precio_bastones ??
      campo?.extras?.find((e) => e.code === 'BASTONES')?.precio ??
      EXTRAS.find((e) => e.code === 'BASTONES').precio,
  );

  // La zona de práctica solo se ofrece si el sistema la tiene a la venta.
  const practica = campo?.extras?.find((e) => e.code === 'PRACTICA') ?? null;
  const precioPractica = Number(
    cotizacion?.precio_practica ??
      (practica
        ? esFinDeSemana(fecha) && practica.precio_fin != null
          ? practica.precio_fin
          : practica.precio
        : 0),
  );

  const precioAcomp = Number(
    cotizacion?.precio_acompanante ??
      campo?.extras?.find((e) => e.code === 'ACOMPANANTE')?.precio ??
      800,
  );

  const telefonoClub = campo?.contacto?.telefono || '';
  const sinSistema = dia === null && !cargando && !listo;

  /** Qué falta para poder avanzar de cada paso. Null = puede pasar. */
  const falta = useMemo(() => {
    if (paso === 0) return null; // siempre hay un paquete elegido
    if (paso === 1) {
      if (!slot) return t('falta.hora');
      return null;
    }
    if (paso === 2) {
      const sinNombre = jugadores.findIndex((j) => j.nombre.trim().length < 3);
      if (sinNombre >= 0) return t('falta.nombre', { n: sinNombre + 1 });
      const sinEdad = jugadores.findIndex((j) => !j.edad);
      if (sinEdad >= 0) return t('falta.edad', { n: sinEdad + 1 });
      const acompSinNombre = acompanantes.findIndex((a) => a.nombre.trim().length < 3);
      if (acompSinNombre >= 0) return t('falta.nombreAcomp', { n: acompSinNombre + 1 });
      if (!CORREO.test(contacto.correo.trim())) return t('falta.correo');
      if (contacto.telefono.replace(/\D/g, '').length < 7) return t('falta.telefono');
      if (huesped && !hotelId) return t('falta.hotel');
      return null;
    }
    if (!cotizacion) return t('falta.cuenta');
    if (!leyoPoliticas) return t('falta.politicas');
    if (!leyoAviso) return t('falta.aviso');
    return null;
  }, [paso, slot, jugadores, acompanantes, contacto.correo, contacto.telefono, huesped, hotelId, cotizacion, leyoPoliticas, leyoAviso, t]);

  function cuantos(n) {
    setJugadores((actuales) => {
      if (n > actuales.length) {
        return [...actuales, ...Array.from({ length: n - actuales.length }, jugadorNuevo)];
      }
      return actuales.slice(0, n);
    });
  }

  function cambiar(i, clave, valor) {
    setJugadores((actuales) =>
      actuales.map((j, k) => (k === i ? { ...j, [clave]: valor } : j)),
    );
  }

  async function apartarYPagar() {
    setAviso(null);
    setCargando(true);
    try {
      const apartado = await api.apartar({
        tee_slot_id: slot,
        fecha,
        modalidad: paquete,
        hoyos: Number(hoyos),
        jugadores: aCuerpo(jugadores),
        acompanantes: aAcompanantes(acompanantes),
        correo: contacto.correo.trim(),
        telefono: contacto.telefono.trim(),
        comentario: comentario.trim() || null,
        idioma,
        acepto_politicas: leyoPoliticas,
        acepto_privacidad: leyoAviso,
        hotel_id: huesped && hotelId ? Number(hotelId) : null,
        habitacion: huesped ? habitacion.trim() || null : null,
      });

      if (campo?.pasarela === 'stripe') {
        // A pagar a la página de Stripe. Ningún número de tarjeta pasa por
        // aquí, y de allá se vuelve con el folio en la dirección.
        const { url } = await api.checkout(apartado.folio, apartado.token);
        window.location.href = url;
        return;
      }

      // Sin pasarela configurada la salida queda apartada y el club llama.
      setListo(await api.estado(apartado.folio, apartado.token));
    } catch (e) {
      setAviso(e.message);
    } finally {
      setCargando(false);
    }
  }

  /** La descripción de un paquete. En español sale la que el club escribió en
   *  Configuración; en inglés, la del diccionario (o la que el club haya escrito
   *  para el inglés). Así los dos idiomas no se cruzan. */
  function detallePaquete(modalidad, delSistema) {
    const clave = `paquete.${modalidad}.detalle`;
    const propia = propio(clave);
    if (propia) return propia;
    return idioma === 'es' ? delSistema || t(clave) : t(clave);
  }

  if (listo) {
    return (
      <Listo
        reserva={listo}
        telefono={campo?.contacto?.telefono || ''}
        t={t}
        idioma={idioma}
        onOtra={() => {
          setListo(null);
          setPaso(0);
          setSlot(null);
          setJugadores([jugadorNuevo()]);
          setAcompanantes([]);
          setContacto({ correo: '', telefono: '' });
          setHuesped(false);
          setHotelId('');
          setHabitacion('');
          setComentario('');
          setLeyoPoliticas(false);
          setLeyoAviso(false);
          ultimaFirma.current = null;
          onLimpiarLlegada?.();
        }}
      />
    );
  }

  return (
    <div>
      {/* --------------------------------------------------------- cabeza */}
      <div>
        <h2 className="font-titulo text-rotulo-lg text-arena">{t('reservar.titulo')}</h2>
        {hoteles.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <span className="font-texto text-[0.95rem] font-semibold text-arena">
              {t('reservar.huesped')}
            </span>
            <Alternador
              opciones={[
                { valor: true, texto: t('reservar.huespedSi') },
                { valor: false, texto: t('reservar.huespedNo') },
              ]}
              valor={huesped}
              onElegir={(v) => {
                setHuesped(v);
                if (!v) {
                  setHotelId('');
                  setHabitacion('');
                }
              }}
            />
          </div>
        )}
      </div>

      {huesped && hoteles.length > 0 && (
        <div className="mt-3 rounded-sm border border-arena/15 bg-arena/[0.04] p-3.5">
          <div className="grid gap-2.5 sm:grid-cols-2">
            <Desplegable
              valor={hotelId}
              onElegir={setHotelId}
              vacio={t('reservar.hotel')}
              opciones={hoteles.map((h) => ({ valor: String(h.id), texto: h.nombre }))}
            />
            <input
              value={habitacion}
              maxLength={60}
              onChange={(e) => setHabitacion(e.target.value)}
              placeholder={t('reservar.habitacion')}
              aria-label={t('reservar.habitacion')}
              className={`${entrada} w-full`}
            />
          </div>
        </div>
      )}

      <Rail paso={paso} onIr={setPaso} t={t} />

      {aviso && <Aviso>{aviso}</Aviso>}

      {/* ---------------------------------------------------- los cuatro */}
      <div className="mt-4 pb-2">
        {paso === 0 && (
          <Paso>
            <div className="grid gap-2.5 sm:grid-cols-3">
              {PAQUETES.map((p) => {
                const puesto = paquete === p.modalidad;
                const sinGrupo = p.modalidad === 'GRUPO' && dia?.admite_grupo === false;
                const apagado =
                  sinGrupo ||
                  (p.modalidad === 'PARTIDA_ABIERTA' && dia && !dia.admite_partida_abierta);
                const limites =
                  paquetes.find((x) => x.modalidad === p.modalidad) || p;
                return (
                  <button
                    key={p.modalidad}
                    onClick={() => !apagado && setPaquete(p.modalidad)}
                    disabled={apagado}
                    aria-pressed={puesto}
                    title={apagado ? t(sinGrupo ? 'paquete.noGrupo' : 'paquete.noAbiertas') : undefined}
                    className={`flex flex-col rounded-sm border p-3.5 text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brote ${
                      apagado
                        ? 'cursor-not-allowed border-arena/10 opacity-45'
                        : puesto
                          ? 'border-hoja bg-hoja/[0.12]'
                          : 'border-arena/20 bg-arena/[0.045] hover:border-copa/60'
                    }`}
                  >
                    <span className="flex items-baseline justify-between gap-3">
                      <span
                        className={`font-titulo text-rotulo-sm ${
                          puesto ? 'text-hoja' : 'text-arena'
                        }`}
                      >
                        {t(`paquete.${p.modalidad}`)}
                      </span>
                      <span className="shrink-0 font-texto text-cifra uppercase text-arena/75">
                        {limites.minimo === limites.maximo
                          ? t('reservar.paxFijo', { max: limites.maximo })
                          : t('reservar.pax', {
                              min: limites.minimo,
                              max: limites.maximo,
                            })}
                      </span>
                    </span>
                    <span className="mt-1.5 font-texto text-menudo leading-relaxed text-arena/85">
                      {detallePaquete(p.modalidad, limites.descripcion)}
                    </span>
                  </button>
                );
              })}
            </div>

            {esPractica ? (
              <Campo etiqueta={t('reservar.zonaPractica')}>
                <p className="font-texto text-menudo text-arena/85">
                  {precioPaquetePractica
                    ? t('reservar.practicaPrecio', {
                        precio: pesos(Number(precioPaquetePractica.precio)),
                        fin: pesos(Number(precioPaquetePractica.precio_fin ?? precioPaquetePractica.precio)),
                      })
                    : null}
                  {precioPaquetePractica ? ` · ${t('tarifas.practicaDetalle')}` : ''}
                </p>
              </Campo>
            ) : (
            <Campo etiqueta={t('reservar.recorrido')}>
              <Alternador
                opciones={[{ valor: 18, texto: t('reservar.dieciocho') }]}
                valor={18}
                onElegir={setHoyos}
              />
              <p className="mt-1.5 font-texto text-menudo text-arena/80">
                {t('reservar.completa')}
              </p>
            </Campo>
            )}
          </Paso>
        )}

        {paso === 1 && (
          <Paso>
            <Campo etiqueta={t('reservar.queDia')}>
              <input
                type="date"
                value={fecha}
                min={hoyDelCampo}
                onChange={(e) => {
                  setFechaTocada(true);
                  setFecha(e.target.value);
                }}
                className={`${entrada} w-full [color-scheme:dark] sm:max-w-[16rem]`}
              />
              <p className="mt-1.5 font-texto text-menudo text-arena/80">
                {diaEnPalabras(fecha, idioma)}
                {esFinDeSemana(fecha) && t('reservar.finDeSemana')}
              </p>
            </Campo>

            <Campo etiqueta={esPractica ? t('reservar.horaLlegada') : t('reservar.queHora')}>
              {cargando && !dia ? (
                <p className="font-texto text-menudo text-arena/80">
                  {t('reservar.consultando')}
                </p>
              ) : sinSistema ? (
                <p className="font-texto text-menudo text-arena/80">
                  {t('reservar.sinSistema')}
                </p>
              ) : dia?.dia_cerrado ? (
                <p className="font-texto text-menudo text-arena/80">
                  {t('reservar.diaCerrado')}
                </p>
              ) : (
                <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-6">
                  {(dia?.salidas || []).map((s) => {
                    const elegida = slot === s.id;
                    const lleno = s.libres < jugadores.length;
                    return (
                      <button
                        key={s.id}
                        onClick={() => setSlot(s.id)}
                        disabled={lleno}
                        aria-pressed={elegida}
                        title={lleno ? t('reservar.sinLugares') : s.abierta ? t('reservar.abiertaTitulo', { n: s.libres }) : undefined}
                        className={`rounded-sm border py-1.5 text-center font-texto text-menudo font-semibold tabular-nums transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brote ${
                          elegida
                            ? 'border-hoja bg-hoja text-sombra-honda'
                            : lleno
                              ? 'cursor-not-allowed border-arena/10 text-arena/70 line-through'
                              : s.abierta
                                ? 'border-hoja/70 bg-hoja/15 text-arena hover:border-hoja'
                                : s.twilight
                                  ? 'border-copa/40 bg-copa/10 text-copa hover:border-copa'
                                  : 'border-arena/20 bg-arena/[0.055] text-arena hover:border-copa/60'
                        }`}
                      >
                        {hhmm(s.hora)}
                        {s.abierta && !lleno && (
                          <span className="ml-1 text-[0.65rem] font-bold text-hoja" aria-hidden="true">●</span>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}
              {paquete === 'PARTIDA_ABIERTA' && (() => {
                const elegida = (dia?.salidas || []).find((x) => x.id === slot);
                if (!elegida) return null;
                const max = elegida.capacidad || 4;
                const van = (elegida.ocupados || 0) + jugadores.length;
                return (
                  <p className="mt-1.5 font-texto text-menudo font-semibold text-arena">
                    {t('reservar.abiertaConteo', { van: Math.min(van, max), max, ya: elegida.ocupados || 0 })}
                  </p>
                );
              })()}
              {(dia?.salidas || []).some((s) => s.abierta) && (
                <p className="mt-1.5 font-texto text-menudo text-arena/80">
                  <span className="font-bold text-hoja">●</span> {t('reservar.abiertaLeyenda')}
                </p>
              )}
              <p className="mt-1.5 font-texto text-menudo text-arena/80">
                {t('reservar.twilight', {
                  desde: hhmm(dia?.twilight_desde) || HORARIO.twilight,
                  cierre: hhmm(dia?.cierre_de_campo) || HORARIO.cierre,
                })}
              </p>
            </Campo>
          </Paso>
        )}

        {paso === 2 && (
          <Paso>
            <div className="flex items-end justify-between gap-4">
              <p className="font-texto text-[0.95rem] font-semibold text-arena">
                {t('reservar.quienes')}
              </p>
              <Contador
                valor={jugadores.length}
                min={topes?.minimo ?? 1}
                max={topes?.maximo ?? 8}
                onCambiar={cuantos}
                t={t}
              />
            </div>

            <ul className="space-y-2">
              {jugadores.map((j, i) => (
                <li
                  key={i}
                  className="rounded-sm border border-arena/20 bg-arena/[0.04] p-3"
                >
                  <div className="flex items-center gap-2.5">
                    <span className="w-5 shrink-0 font-titulo text-[0.95rem] text-arena/75">
                      {i + 1}
                    </span>
                    <input
                      value={j.nombre}
                      onChange={(e) => cambiar(i, 'nombre', e.target.value)}
                      placeholder={
                        i === 0 ? t('reservar.nombreTitular') : t('reservar.nombre')
                      }
                      className={`${entrada} min-w-0 flex-1`}
                    />
                    {i === 0 && (
                      <span className="shrink-0 rounded-sm bg-hoja/15 px-2 py-1 font-texto text-cifra uppercase text-hoja">
                        {t('reservar.titular')}
                      </span>
                    )}
                  </div>

                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2 pl-0 sm:pl-[1.9rem]">
                    <input
                      type="number"
                      min="1"
                      max="120"
                      value={j.edad}
                      onChange={(e) => cambiar(i, 'edad', e.target.value)}
                      placeholder={t('reservar.edad')}
                      className={`${entrada} w-[5.5rem]`}
                    />
                    {!esPractica && (
                    <>
                    <input
                      value={j.handicap}
                      onChange={(e) => cambiar(i, 'handicap', e.target.value)}
                      placeholder={t('reservar.handicap')}
                      className={`${entrada} w-[9.5rem]`}
                    />
                    {pgaActivo && (
                      <input
                        value={j.pga}
                        onChange={(e) => cambiar(i, 'pga', e.target.value)}
                        placeholder={t('reservar.pga')}
                        className={`${entrada} w-[9.5rem]`}
                      />
                    )}
                    </>
                    )}
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                      <Alternador
                        opciones={[
                          { valor: false, texto: t('reservar.traeBastones') },
                          { valor: true, texto: t('reservar.rentaBastones') },
                        ]}
                        valor={Boolean(j.bastones)}
                        onElegir={(v) => cambiar(i, 'bastones', v ? j.bastones || 'DIESTRO' : '')}
                      />
                      {j.bastones && (
                        <>
                          <Alternador
                            opciones={[
                              { valor: 'DIESTRO', texto: t('reservar.diestro') },
                              { valor: 'ZURDO', texto: t('reservar.zurdo') },
                            ]}
                            valor={j.bastones}
                            onElegir={(v) => cambiar(i, 'bastones', v)}
                          />
                          <span className="font-texto text-menudo tabular-nums text-arena/80">
                            {t('reservar.renta', { precio: pesos(precioBastones) })}
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                </li>
              ))}
            </ul>

            {jugadores.length < (topes?.maximo ?? 8) && (
              <button
                type="button"
                onClick={() => cuantos(jugadores.length + 1)}
                className="w-full rounded-sm border border-dashed border-hoja/60 py-2.5 font-texto text-[0.95rem] font-semibold text-hoja transition hover:bg-hoja/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brote"
              >
                + {t('reservar.agregarJugador')}
              </button>
            )}

            {/* Acompañantes: no juegan, no toman lugar en la salida y pagan su
                lugar en el carrito. El precio sale del sistema (ACOMPANANTE). */}
            <div className="rounded-sm border border-arena/20 bg-arena/[0.04] p-3">
              <p className="font-texto text-[0.95rem] font-semibold text-arena">
                {t('reservar.acompanantes')}
              </p>
              <p className="mt-0.5 font-texto text-menudo text-arena/80">
                {t('reservar.acompanantesNota', { precio: pesos(precioAcomp) })}
              </p>
              {acompanantes.length > 0 && (
                <ul className="mt-2.5 space-y-2">
                  {acompanantes.map((a, i) => (
                    <li key={i} className="flex flex-wrap items-center gap-2">
                      <span className="w-5 shrink-0 font-titulo text-[0.95rem] text-arena/75">{i + 1}</span>
                      <input
                        value={a.nombre}
                        onChange={(e) =>
                          setAcompanantes((act) => act.map((x, k) => (k === i ? { ...x, nombre: e.target.value } : x)))
                        }
                        placeholder={t('reservar.nombreAcomp')}
                        className={`${entrada} min-w-0 flex-1`}
                      />
                      <input
                        type="number"
                        min="1"
                        max="120"
                        value={a.edad}
                        onChange={(e) =>
                          setAcompanantes((act) => act.map((x, k) => (k === i ? { ...x, edad: e.target.value } : x)))
                        }
                        placeholder={t('reservar.edad')}
                        className={`${entrada} w-[5.5rem]`}
                      />
                      <span className="shrink-0 font-texto text-menudo tabular-nums text-arena/80">
                        {pesos(precioAcomp)}
                      </span>
                      <button
                        type="button"
                        onClick={() => setAcompanantes((act) => act.filter((_, k) => k !== i))}
                        aria-label={t('reservar.quitarAcomp')}
                        className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-arena/25 text-arena transition hover:border-hoja hover:text-hoja"
                      >
                        ×
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {acompanantes.length < 10 && (
                <button
                  type="button"
                  onClick={() => setAcompanantes((act) => [...act, { nombre: '', edad: '' }])}
                  className="mt-2.5 w-full rounded-sm border border-dashed border-hoja/60 py-2.5 font-texto text-[0.95rem] font-semibold text-hoja transition hover:bg-hoja/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brote"
                >
                  + {t('reservar.agregarAcompanante')} · {pesos(precioAcomp)}
                </button>
              )}
            </div>

            <p className="font-texto text-menudo text-arena/80">{t('reservar.notaEdad')}</p>

            <Campo etiqueta={t('reservar.pase')}>
              <div className="grid gap-2.5 sm:grid-cols-2">
                <input
                  type="email"
                  value={contacto.correo}
                  onChange={(e) => setContacto({ ...contacto, correo: e.target.value })}
                  placeholder={t('reservar.correo')}
                  className={`${entrada} w-full`}
                />
                <input
                  type="tel"
                  required
                  value={contacto.telefono}
                  onChange={(e) => setContacto({ ...contacto, telefono: e.target.value })}
                  placeholder={t('reservar.telefono')}
                  aria-label={t('reservar.telefono')}
                  className={`${entrada} w-full`}
                />
              </div>
              <input
                value={comentario}
                maxLength={50}
                onChange={(e) => setComentario(e.target.value)}
                placeholder={t('reservar.comentario')}
                aria-label={t('reservar.comentario')}
                className={`${entrada} mt-2.5 w-full`}
              />
              <p className="mt-2 font-texto text-menudo text-arena/80">
                {t('reservar.noLlego', { telefono: telefonoClub })}
              </p>
            </Campo>
          </Paso>
        )}

        {paso === 3 && (
          <Paso>
            {!cotizacion ? (
              <p className="font-texto text-menudo text-arena/80">
                {t('reservar.calculando')}
              </p>
            ) : (
              <>
                <dl className="grid grid-cols-[auto_1fr] gap-x-5 gap-y-1.5 font-texto text-[0.95rem]">
                  <Renglon termino={t('reservar.paquete')}>
                    {t(`paquete.${cotizacion.modalidad}`)}
                    {cotizacion.modalidad !== 'PRACTICA' && (
                      <>
                        {' · '}
                        {t('reservar.hoyosDe', { n: cotizacion.hoyos })}
                      </>
                    )}
                  </Renglon>
                  <Renglon termino={t('reservar.salida')}>
                    {t('reservar.aLas', {
                      dia: diaEnPalabras(cotizacion.fecha, idioma),
                      hora: hhmm(cotizacion.hora),
                    })}
                    {cotizacion.twilight && ' · twilight'}
                  </Renglon>
                  <Renglon termino={t('reservar.paseA')}>{contacto.correo.trim()}</Renglon>
                </dl>

                {/* La cuenta, renglón por renglón, como la calculó el servidor. */}
                <ul className="overflow-hidden rounded-sm border border-arena/20">
                  {cotizacion.jugadores.map((j, i) => (
                    <li
                      key={i}
                      className="flex items-baseline gap-x-3 border-b border-arena/10 bg-arena/[0.04] px-3 py-2 last:border-b-0"
                    >
                      <span className="w-4 shrink-0 font-titulo text-menudo text-arena/75">
                        {i + 1}
                      </span>
                      <span className="min-w-0 flex-1 truncate font-texto text-[0.95rem] text-arena">
                        {j.nombre}
                      </span>
                      <span className="shrink-0 font-texto text-cifra uppercase text-arena/75">
                        {j.categoria === 'INFANTIL'
                          ? t('reservar.infantil')
                          : j.categoria === 'LOCAL'
                            ? t('reservar.local')
                            : t('reservar.adulto')}
                      </span>
                      <span className="shrink-0 font-texto text-[0.95rem] tabular-nums text-arena/90">
                        {pesos(Number(j.green_fee))}
                      </span>
                    </li>
                  ))}
                </ul>

                <dl className="grid grid-cols-[1fr_auto] gap-y-1 font-texto text-[0.95rem] tabular-nums">
                  <dt className="text-arena/85">{t('reservar.greenFees')}</dt>
                  <dd className="text-right text-arena/90">
                    {pesos(Number(cotizacion.green_fees))}
                  </dd>
                  {cotizacion.sets_bastones > 0 && (
                    <>
                      <dt className="text-arena/85">
                        {t('reservar.sets', {
                          n: cotizacion.sets_bastones,
                          palabra:
                            cotizacion.sets_bastones === 1
                              ? t('reservar.set')
                              : t('reservar.setPlural'),
                        })}
                      </dt>
                      <dd className="text-right text-arena/90">
                        {pesos(Number(cotizacion.subtotal_bastones))}
                      </dd>
                    </>
                  )}
                  {cotizacion.acompanantes > 0 && (
                    <>
                      <dt className="text-arena/85">
                        {t('reservar.acompRenglon', { n: cotizacion.acompanantes })}
                      </dt>
                      <dd className="text-right text-arena/90">
                        {pesos(Number(cotizacion.subtotal_acompanantes))}
                      </dd>
                    </>
                  )}
                  {cotizacion.pases_practica > 0 && (
                    <>
                      <dt className="text-arena/85">
                        {t('reservar.practicaRenglon', { n: cotizacion.pases_practica })}
                      </dt>
                      <dd className="text-right text-arena/90">
                        {pesos(Number(cotizacion.subtotal_practica))}
                      </dd>
                    </>
                  )}
                </dl>
              </>
            )}

            {/* Fuera de la cuenta a propósito: no se compra aquí. */}
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 rounded-sm border border-copa/30 bg-copa/[0.07] px-3.5 py-2.5">
              <span className="font-texto text-[0.95rem] font-semibold text-copa">
                {t('reservar.caddie', {
                  precio: pesos(Number(cotizacion?.caddie_por_persona ?? caddie.precio)),
                })}
              </span>
              <span className="font-texto text-menudo text-arena/85">
                {t('reservar.caddieNota')}
              </span>
            </div>

            {/* ------------------------------------------------- el cobro */}
            {/* Qué va a pasar al darle a pagar.
                El brinco a otro dominio es el precio de no guardar tarjetas
                aquí, y es justo donde la gente abandona: aparece de pronto una
                página que no es la del club y se duda. Avisarlo antes cuesta
                tres renglones y quita esa duda. Las tarjetas van dibujadas en
                genérico a propósito —rectángulos, no logotipos de nadie. */}
            {campo?.pasarela === 'stripe' && (
              <div className="rounded-sm border border-arena/15 bg-arena/[0.045] px-3.5 py-3">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                  <Candado />
                  <span className="font-texto text-[0.95rem] font-semibold text-arena">
                    {t('reservar.pagoSeguro')}
                  </span>
                  <span className="ml-auto flex items-center gap-1.5" aria-hidden="true">
                    <Tarjeta /> <Tarjeta /> <Tarjeta />
                  </span>
                </div>
                <p className="mt-2 font-texto text-menudo leading-relaxed text-arena/80">
                  {t('reservar.pagoNota')}
                </p>
              </div>
            )}

            <p className="font-texto text-menudo leading-relaxed text-arena/80">
              {t('reservar.incluye')}
            </p>

            <p className="font-texto text-menudo leading-relaxed text-arena/80">
              {t('reservar.conocimientos')}
            </p>

            <Politicas
              textos={campo?.politicas?.[idioma] || campo?.politicas?.es}
              t={t}
              leido={leyoPoliticas}
              onLeido={setLeyoPoliticas}
            />

            {/* Aviso de Privacidad: solo el enlace al PDF y su casilla. */}
            <label className="flex cursor-pointer items-start gap-2.5 rounded-sm border border-arena/15 bg-arena/[0.045] px-3.5 py-3 font-texto text-[0.95rem] text-arena">
              <input
                type="checkbox"
                checked={leyoAviso}
                onChange={(e) => setLeyoAviso(e.target.checked)}
                className="mt-1 h-4 w-4 shrink-0 accent-hoja"
              />
              <span>
                {t('reservar.avisoAcepto')}{' '}
                <a
                  href="/aviso-de-privacidad.pdf"
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={(e) => e.stopPropagation()}
                  className="font-semibold text-hoja underline underline-offset-2 hover:text-brote"
                >
                  {t('reservar.avisoLink')}
                </a>
                .
              </span>
            </label>
          </Paso>
        )}
      </div>

      {/* ------------------------------------------------- total y avance */}
      {/* Pegado abajo, y con hueco suficiente por debajo: el fondo opaco tiene
          que llegar hasta el borde del panel, o se alcanza a ver media ficha
          de jugador asomándose bajo los botones. */}
      <div className="sticky bottom-0 z-10 mt-6 flex flex-wrap items-center justify-between gap-x-8 gap-y-4 border-t border-arena/20 bg-sombra pb-5 pt-5 lg:px-6">
        <div className="min-w-0">
          {cotizacion && (
            <p className="font-titulo text-[1.9rem] leading-none text-hoja sm:text-dato-xl">
              {pesos(Number(cotizacion.total))}
            </p>
          )}
          {/* Lo que falta manda sobre el resumen. Un botón apagado sin decir
              por qué es el peor renglón de un formulario: con la cuenta ya
              calculada, el total tapaba el aviso y el visitante se quedaba
              picándole a "Siguiente" sin saber que le faltaba el correo. */}
          <p
            className={`${cotizacion ? 'mt-1' : ''} font-texto text-menudo ${
              falta ? 'text-estado-aviso' : 'text-arena/80'
            }`}
          >
            {falta ||
              (cotizacion
                ? t('reservar.total.usd', {
                    usd: enDolares(Number(cotizacion.total), campo?.tipo_de_cambio),
                    n: jugadores.length,
                    es: jugadores.length > 1 ? t('plural.jugador') : '',
                    stripe:
                      campo?.pasarela === 'stripe' ? t('reservar.total.stripe') : '',
                  })
                : t('reservar.sinCuenta'))}
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {paso > 0 && (
            <button
              onClick={() => setPaso(paso - 1)}
              className="rounded-sm border border-arena/25 px-4 py-3 font-texto text-[0.95rem] font-semibold text-arena transition hover:border-hoja hover:text-hoja focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brote"
            >
              {t('reservar.atras')}
            </button>
          )}

          {paso < 3 ? (
            <button
              disabled={Boolean(falta) || sinSistema}
              onClick={() => (falta ? setAviso(falta) : setPaso(paso + 1))}
              title={falta || undefined}
              className="rounded-sm bg-hoja px-6 py-3 font-texto text-[0.95rem] font-bold text-sombra-honda transition hover:bg-brote disabled:cursor-not-allowed disabled:bg-arena/15 disabled:text-arena/75 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brote"
            >
              {sinSistema ? t('reservar.noDisponible') : t('reservar.siguiente')}
            </button>
          ) : (
            <button
              disabled={Boolean(falta) || cargando || sinSistema}
              onClick={apartarYPagar}
              className="rounded-sm bg-hoja px-6 py-3 font-texto text-[0.95rem] font-bold text-sombra-honda transition hover:bg-brote disabled:cursor-not-allowed disabled:bg-arena/15 disabled:text-arena/75 sm:px-7 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brote"
            >
              {cargando
                ? t('reservar.unMomento')
                : campo?.pasarela === 'stripe'
                  ? t('reservar.pagar')
                  : t('reservar.apartar')}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

/** Los acompañantes que no juegan, como los espera el servidor. */
function aAcompanantes(acompanantes) {
  return acompanantes.map((a) => ({
    nombre: a.nombre.trim(),
    edad: a.edad ? Number(a.edad) : null,
  }));
}

/** Lo que el servidor espera de cada jugador. */
function aCuerpo(jugadores) {
  return jugadores.map((j) => ({
    nombre: j.nombre.trim(),
    edad: j.edad ? Number(j.edad) : null,
    handicap: j.handicap.trim() || null,
    pga: j.pga.trim() || null,
    bastones: j.bastones || null,
    // Un junior paga junior aunque sea local: no se manda.
    local: Boolean(j.local) && !esJunior(j.edad),
    // La zona de práctica va incluida en el Green Fee: no se cobra aparte.
    practica: false,
  }));
}

// ------------------------------------------------------------------- piezas
/** Los cuatro pasos, para saber dónde va y poder volver a uno ya llenado. */
function Rail({ paso, onIr, t }) {
  return (
    <ol className="mt-3.5 flex items-center gap-1.5 border-b border-arena/12 pb-3">
      {PASOS.map((clave, i) => {
        const aqui = i === paso;
        const hecho = i < paso;
        return (
          <li key={clave} className="flex min-w-0 items-center gap-1.5">
            <button
              onClick={() => hecho && onIr(i)}
              disabled={!hecho && !aqui}
              aria-current={aqui ? 'step' : undefined}
              className={`whitespace-nowrap rounded-sm px-2 py-1 font-texto text-menudo font-semibold transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brote ${
                aqui
                  ? 'bg-arena/[0.12] text-hoja'
                  : hecho
                    ? 'text-arena/85 hover:text-arena'
                    : 'cursor-default text-arena/70'
              }`}
            >
              <span className="tabular-nums">{i + 1}</span>
              <span className="ml-1.5 hidden sm:inline">{t(clave)}</span>
            </button>
            {i < PASOS.length - 1 && (
              <span aria-hidden="true" className="text-arena/70">
                ·
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function Paso({ children }) {
  return <div className="space-y-4">{children}</div>;
}

function Campo({ etiqueta, children }) {
  return (
    <div>
      <p className="mb-2 font-texto text-[0.95rem] font-semibold text-arena">{etiqueta}</p>
      {children}
    </div>
  );
}

function Renglon({ termino, children }) {
  return (
    <>
      <dt className="font-texto text-cifra uppercase text-arena/75">{termino}</dt>
      <dd className="min-w-0 truncate text-arena">{children}</dd>
    </>
  );
}

function Aviso({ children }) {
  return (
    <p className="mt-3 rounded-sm border border-estado-aviso bg-estado-aviso-fondo px-3 py-2 font-texto text-menudo text-estado-aviso">
      {children}
    </p>
  );
}

/** Menos y más, en lugar de ocho botones numerados. */
function Contador({ valor, min, max, onCambiar, t }) {
  const boton =
    'flex h-8 w-8 items-center justify-center rounded-sm border border-arena/25 font-texto ' +
    'text-[1.05rem] leading-none text-arena transition hover:border-hoja hover:text-hoja ' +
    'disabled:cursor-not-allowed disabled:border-arena/10 disabled:text-arena/70 ' +
    'focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brote';
  return (
    <div className="flex items-center gap-2.5">
      <button
        onClick={() => onCambiar(valor - 1)}
        disabled={valor <= min}
        className={boton}
        aria-label={t('reservar.unoMenos')}
      >
        −
      </button>
      <span className="w-5 text-center font-titulo text-rotulo-md leading-none text-arena">
        {valor}
      </span>
      <button
        onClick={() => onCambiar(valor + 1)}
        disabled={valor >= max}
        className={boton}
        aria-label={t('reservar.unoMas')}
      >
        +
      </button>
    </div>
  );
}

/**
 * Lista desplegable con el diseño del sitio. La nativa del navegador sale con
 * sus propios colores (blanco o negro, según el sistema) y no se puede
 * pintar; esta usa los del club y se maneja también con teclado.
 */
function Desplegable({ valor, onElegir, opciones, vacio }) {
  const [abierto, setAbierto] = useState(false);
  const [activo, setActivo] = useState(-1);
  const caja = useRef(null);
  const elegida = opciones.find((o) => o.valor === valor);

  useEffect(() => {
    if (!abierto) return undefined;
    const fuera = (e) => caja.current && !caja.current.contains(e.target) && setAbierto(false);
    document.addEventListener('mousedown', fuera);
    return () => document.removeEventListener('mousedown', fuera);
  }, [abierto]);

  function teclado(e) {
    if (e.key === 'Escape') return setAbierto(false);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!abierto) return setAbierto(true);
      setActivo((a) => (e.key === 'ArrowDown' ? Math.min(a + 1, opciones.length - 1) : Math.max(a - 1, 0)));
    }
    if ((e.key === 'Enter' || e.key === ' ') && abierto && activo >= 0) {
      e.preventDefault();
      onElegir(opciones[activo].valor);
      setAbierto(false);
    }
  }

  return (
    <div ref={caja} className="relative" onKeyDown={teclado}>
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={abierto}
        onClick={() => setAbierto((a) => !a)}
        className={`${entrada} flex w-full items-center justify-between gap-3 text-left`}
      >
        <span className={elegida ? 'text-arena' : 'text-arena/75'}>{elegida ? elegida.texto : vacio}</span>
        <svg viewBox="0 0 12 12" className={`h-3 w-3 shrink-0 text-arena/75 transition ${abierto ? 'rotate-180' : ''}`} aria-hidden="true">
          <path d="M2 4l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {abierto && (
        <ul
          role="listbox"
          className="absolute left-0 right-0 z-30 mt-1 max-h-64 overflow-y-auto rounded-sm border border-arena/25 bg-sombra py-1 shadow-lg shadow-black/40"
        >
          {opciones.map((o, i) => (
            <li
              key={o.valor}
              role="option"
              aria-selected={o.valor === valor}
              onMouseEnter={() => setActivo(i)}
              onClick={() => {
                onElegir(o.valor);
                setAbierto(false);
              }}
              className={`cursor-pointer px-3 py-2 font-texto text-[0.95rem] ${
                o.valor === valor ? 'text-hoja' : 'text-arena'
              } ${i === activo ? 'bg-arena/12' : ''}`}
            >
              {o.texto}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Opciones en fila: se lee de un vistazo cuál está puesta. */
function Alternador({ opciones, valor, onElegir }) {
  return (
    <div className="inline-flex overflow-hidden rounded-sm border border-arena/20">
      {opciones.map((o) => {
        const puesta = o.valor === valor;
        return (
          <button
            key={String(o.valor)}
            onClick={() => !puesta && onElegir(o.valor)}
            aria-pressed={puesta}
            className={`whitespace-nowrap px-2.5 py-1.5 font-texto text-menudo font-semibold transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brote ${
              puesta ? 'bg-arena/15 text-arena' : 'text-arena/75 hover:text-arena/90'
            }`}
          >
            {o.texto}
          </button>
        );
      })}
    </div>
  );
}

/** Un candado, dibujado aquí: es un icono de concepto, no una marca. */
function Candado() {
  return (
    <svg viewBox="0 0 16 16" className="h-4 w-4 shrink-0 text-hoja" aria-hidden="true">
      <rect x="3" y="7" width="10" height="7" rx="1.5" fill="currentColor" />
      <path
        d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

/** Una tarjeta genérica. No lleva marca de nadie: enseñar los logotipos de
 *  Visa o Mastercard sin su permiso es usar algo que no es nuestro. */
function Tarjeta() {
  return (
    <svg viewBox="0 0 22 14" className="h-3.5 w-[1.4rem] text-arena/75" aria-hidden="true">
      <rect x="0.7" y="0.7" width="20.6" height="12.6" rx="2" fill="none" stroke="currentColor" strokeWidth="1.4" />
      <rect x="0.7" y="3.6" width="20.6" height="2.4" fill="currentColor" opacity="0.6" />
    </svg>
  );
}

function Listo({ reserva, onOtra, t, idioma, telefono }) {
  const pagada = reserva.estado === 'CONFIRMADA';
  const cancelada = reserva.estado === 'CANCELADA';

  return (
    <div>
      <p className="font-texto text-cifra uppercase text-copa">
        {cancelada
          ? t('listo.sinReserva')
          : pagada
            ? t('listo.pagado')
            : t('listo.confirmando')}
      </p>
      <h2 className="mt-2.5 font-titulo text-rotulo-xl leading-none text-arena">
        {reserva.folio}
      </h2>

      {cancelada ? (
        <p className="mt-4 max-w-lectura font-texto text-parrafo text-arena">
          {t('listo.cancelado')}
        </p>
      ) : (
        <p className="mt-4 max-w-lectura font-texto text-parrafo text-arena">
          {t('listo.detalle', {
            dia: reserva.fecha ? diaEnPalabras(reserva.fecha, idioma) : '',
            hora: hhmm(reserva.hora),
            n: reserva.jugadores,
            quien: t(
              reserva.modalidad === 'PRACTICA'
                ? reserva.jugadores > 1 ? 'quien.personas' : 'quien.persona'
                : reserva.jugadores > 1 ? 'quien.jugadores' : 'quien.jugador',
            ),
          })}
        </p>
      )}

      {/* El huésped puede volver de Stripe un instante antes de que llegue el
          aviso del banco. No es que falte pagar —ya pagó—: es que todavía no
          nos lo confirman. Decirle «le llamamos para confirmarla», como decía
          antes, lo deja creyendo que algo salió mal. */}
      {!pagada && !cancelada && <Aviso>{t('listo.entrando')}</Aviso>}

      {!cancelada && telefono && (
        <p className="mt-4 max-w-lectura font-texto text-menudo text-arena/85">
          {t('reservar.noLlego', { telefono })}
        </p>
      )}

      <button
        onClick={onOtra}
        className="mt-7 rounded-sm border border-arena/25 px-6 py-3 font-texto text-[0.95rem] font-semibold text-arena transition hover:border-hoja hover:text-hoja focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brote"
      >
        {cancelada ? t('listo.otroHorario') : t('listo.otraSalida')}
      </button>
    </div>
  );
}


/** Políticas y Reglamento: se leen aquí, antes de pagar, y hay que confirmarlas.
 *  El texto llega del servidor (`/public/campo`) para que el sitio y el correo
 *  digan siempre lo mismo. Si por algo no llega, no se bloquea la reserva: se
 *  deja solo la casilla. */
function Politicas({ textos, t, leido, onLeido }) {
  const apartados = (lista) => (
    <ol className="mt-2 list-decimal space-y-2 pl-5">
      {lista.map((a) => (
        <li key={a.titulo}>
          <strong className="font-semibold text-arena">{a.titulo}</strong> {a.texto}
          {a.items?.length > 0 && (
            <ul className="mt-1 list-disc space-y-1 pl-5">
              {a.items.map((i) => (
                <li key={i}>{i}</li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ol>
  );
  return (
    <div className="rounded-sm border border-arena/15 bg-arena/[0.045] px-3.5 py-3">
      <p className="font-texto text-[0.95rem] font-semibold text-arena">
        {t('reservar.politicasTitulo')}
      </p>
      <p className="font-texto text-menudo text-arena/80">{t('reservar.politicasLeer')}</p>
      {textos && (
        <div
          tabIndex={0}
          className="mt-2 max-h-56 overflow-y-auto rounded-sm border border-arena/10 bg-sombra-honda/40 p-3 font-texto text-menudo leading-relaxed text-arena/80"
        >
          <p>{textos.intro}</p>
          <p className="mt-3 font-semibold uppercase tracking-wide text-arena">
            {textos.politicas_titulo}
          </p>
          {apartados(textos.politicas)}
          <p className="mt-3 font-semibold uppercase tracking-wide text-arena">
            {textos.reglamento_titulo}
          </p>
          {apartados(textos.reglamento)}
          <p className="mt-3">{textos.cierre}</p>
        </div>
      )}
      <label className="mt-3 flex cursor-pointer items-start gap-2.5 font-texto text-[0.95rem] text-arena">
        <input
          type="checkbox"
          checked={leido}
          onChange={(e) => onLeido(e.target.checked)}
          className="mt-1 h-4 w-4 accent-hoja"
        />
        <span>{t('reservar.politicasAcepto')}</span>
      </label>
    </div>
  );
}
