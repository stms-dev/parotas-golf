/**
 * Cliente HTTP único.
 *
 * Todo pasa por aquí: el token, el manejo de errores del backend y la
 * expiración de sesión. Ningún componente hace fetch por su cuenta.
 */

const BASE_URL = import.meta.env.VITE_API_URL || '/api';
const TOKEN_KEY = 'las_parotas_token';
const USER_KEY = 'las_parotas_user';

/** Aviso que la pantalla de acceso muestra después de que la sesión se cerró sola. */
export const AVISO_DE_SESION = 'las_parotas_aviso_de_sesion';
/** Evento que avisa al resto de la app que el token se renovó (lo oye el tiempo real). */
export const EVENTO_TOKEN_RENOVADO = 'las-parotas:token-renovado';

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },
  getUser: () => {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  },
  setUser: (user) => localStorage.setItem(USER_KEY, JSON.stringify(user)),
};

/** Error con el mensaje que mandó el backend, no uno genérico. */
export class ApiError extends Error {
  constructor(message, status, code, detail) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

/**
 * Nombre legible de cada campo que el servidor puede rechazar. Sin esto el
 * aviso diría "holder_email", que no le dice nada a quien está en el mostrador.
 */
const CAMPOS = {
  holder_email: 'el correo del titular',
  holder_name: 'el nombre del titular',
  holder_phone: 'el teléfono del titular',
  holder_room: 'la habitación',
  invoice_contact_email: 'el correo para la factura',
  full_name: 'el nombre del jugador',
  age: 'la edad',
  email: 'el correo',
  password: 'la contraseña',
  amount: 'el monto',
  quantity: 'la cantidad',
  players: 'los jugadores',
  companions: 'los acompañantes',
  tee_slot_id: 'el horario de salida',
  holes: 'los hoyos',
};

/** Lo que suele fallar, dicho en palabras de todos los días. */
const MOTIVOS = [
  [/valid email address/i, 'no tiene un formato válido'],
  [/string_too_short|at least (\d+) characters|too_short/i, 'es demasiado corto'],
  [/string_too_long|at most (\d+) characters|too_long/i, 'es demasiado largo'],
  [/field required|missing/i, 'hace falta'],
  [/greater than or equal|greater_than/i, 'es menor al mínimo permitido'],
  [/less than or equal|less_than/i, 'supera el máximo permitido'],
  [/not a valid integer|int_parsing/i, 'debe ser un número entero'],
  [/not a valid (number|decimal)|float_parsing|decimal_parsing/i, 'debe ser un número'],
];

/**
 * Traduce el 422 de Pydantic, que llega como una lista de objetos, a una frase.
 * Sin esto el aviso terminaba mostrando "[object Object]" y había que abrir la
 * consola para saber qué campo venía mal.
 */
function mensajeDeValidacion(detail) {
  if (!detail) return null;
  if (typeof detail === 'string') return detail;
  if (!Array.isArray(detail)) return null;

  const frases = detail.slice(0, 3).map((item) => {
    // loc viene como ['body', 'players', 0, 'full_name']: interesa el último
    // nombre de campo y, si lo hay, la posición dentro de la lista.
    const ruta = Array.isArray(item.loc) ? item.loc.filter((x) => x !== 'body') : [];
    const campo = [...ruta].reverse().find((x) => typeof x === 'string');
    const indice = ruta.find((x) => typeof x === 'number');

    const nombre = CAMPOS[campo] || (campo ? `el campo ${campo}` : 'un dato');
    const motivo = MOTIVOS.find(([patron]) => patron.test(item.msg || ''))?.[1];
    const posicion = indice !== undefined ? ` (${indice + 1}º)` : '';

    return motivo
      ? `Revise ${nombre}${posicion}: ${motivo}.`
      : `Revise ${nombre}${posicion}.`;
  });

  return [...new Set(frases)].join(' ');
}

async function request(path, { method = 'GET', body, params, auth = true } = {}) {
  const url = new URL(`${BASE_URL}${path}`, window.location.origin);
  if (params) {
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') {
        url.searchParams.append(key, value);
      }
    });
  }

  const headers = { 'Content-Type': 'application/json' };
  if (auth) {
    const token = tokenStore.get();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  let response;
  try {
    response = await fetch(url.pathname + url.search, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    // fetch solo lanza cuando no hubo respuesta: el backend está apagado o
    // inalcanzable. Decirlo así ahorra media hora de buscar en el lugar
    // equivocado, que es lo que pasa con un "error inesperado" a secas.
    throw new ApiError(
      'No hay respuesta del servidor. Verifique que el backend esté corriendo ' +
        'en el puerto 8000.',
      0,
      'SIN_CONEXION',
    );
  }

  // Un 502/504 del proxy tampoco trae el JSON de la API: es el mismo caso.
  if (response.status === 502 || response.status === 503 || response.status === 504) {
    throw new ApiError(
      'El servidor no está respondiendo. Verifique que el backend esté corriendo.',
      response.status,
      'SIN_CONEXION',
    );
  }

  if (response.status === 401 && auth) {
    if (tokenStore.get()) {
      try {
        sessionStorage.setItem(AVISO_DE_SESION, 'Su sesión terminó. Inicie sesión de nuevo para continuar.');
      } catch { /* sin almacenamiento: solo se pierde el aviso */ }
    }
    tokenStore.clear();
    // El panel vive bajo /sistema: sin el prefijo caería en el sitio público.
    window.location.href = `${import.meta.env.BASE_URL}login`;
    throw new ApiError('Sesión expirada', 401, 'NO_AUTENTICADO');
  }

  if (response.status === 204) return null;

  const payload = await response.json().catch(() => ({}));

  if (!response.ok) {
    const error = payload.error || {};
    throw new ApiError(
      error.message || mensajeDeValidacion(payload.detail) || 'Ocurrió un error inesperado',
      response.status,
      error.code,
      error.detail,
    );
  }

  return payload;
}

/**
 * Descarga un archivo de la API (el PNG del pase) y devuelve una dirección
 * temporal para el <img>. No se puede poner la URL directa en el src: el
 * navegador no manda ahí el token de la sesión y la API respondería 401.
 */
async function descargar(path) {
  const token = tokenStore.get();
  const respuesta = await fetch(`${BASE_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!respuesta.ok) throw new ApiError('No se pudo obtener el archivo', respuesta.status);
  return URL.createObjectURL(await respuesta.blob());
}

export const api = {
  get: (path, params) => request(path, { params }),
  post: (path, body, options) => request(path, { method: 'POST', body, ...options }),
  patch: (path, body) => request(path, { method: 'PATCH', body }),
  put: (path, body) => request(path, { method: 'PUT', body }),
  delete: (path) => request(path, { method: 'DELETE' }),
};

// -------------------------------------------------------------- endpoints
export const authApi = {
  login: (email, password) => api.post('/auth/login', { email, password }, { auth: false }),
  me: () => api.get('/auth/me'),
  /** Renueva la sesión de quien sigue trabajando. */
  refresh: () => api.post('/auth/refresh'),
  /** Cierra todas las sesiones de quien lo pide, en todos sus equipos. */
  cerrarTodas: () => api.post('/auth/logout-all'),
};

export const catalogApi = {
  hotels: (params) => api.get('/catalog/hotels', params),
  createHotel: (body) => api.post('/catalog/hotels', body),
  updateHotel: (id, body) => api.patch(`/catalog/hotels/${id}`, body),

  rates: (params) => api.get('/catalog/rates', params),
  createRate: (body) => api.post('/catalog/rates', body),
  updateRate: (id, body) => api.patch(`/catalog/rates/${id}`, body),

  services: (params) => api.get('/catalog/services', params),
  createService: (body) => api.post('/catalog/services', body),
  updateService: (id, body) => api.patch(`/catalog/services/${id}`, body),

  discounts: (params) => api.get('/catalog/discounts', params),
  createDiscount: (body) => api.post('/catalog/discounts', body),

  pgaConfig: () => api.get('/catalog/pga/config'),
  setPgaConfig: (body) => api.put('/catalog/pga/config', body),
  pgaCredentials: (params) => api.get('/catalog/pga/credentials', params),
  createPgaCredential: (body) => api.post('/catalog/pga/credentials', body),
  validatePga: (params) => api.get('/catalog/pga/validate', params),

  exchangeRate: () => api.get('/catalog/exchange-rate'),
  exchangeRateHistory: (params) => api.get('/catalog/exchange-rate/history', params),
  setExchangeRate: (body) => api.post('/catalog/exchange-rate', body),

  schedule: () => api.get('/catalog/schedule'),
  createSchedule: (body) => api.post('/catalog/schedule', body),
  updateSchedule: (id, body) => api.patch(`/catalog/schedule/${id}`, body),

  settings: () => api.get('/catalog/settings'),
  updateSetting: (key, value) => api.put(`/catalog/settings/${key}`, { value }),
};

/**
 * Lo único que se puede pedir sin sesión: avisar que se escaneó un pase.
 * No devuelve datos de la reserva — el celular que escanea puede ser de
 * cualquiera.
 */
export const publicApi = {
  scanPass: (token) => api.get(`/booking/public/scan/${encodeURIComponent(token)}`),
};

export const bookingApi = {
  availability: (params) => api.get('/booking/availability', params),
  recursos: (params) => api.get('/booking/recursos', params),
  holders: (q) => api.get('/booking/holders', { q }),
  availabilityRange: (params) => api.get('/booking/availability/range', params),

  quote: (body) => api.post('/booking/reservations/quote', body),
  create: (body) => api.post('/booking/reservations', body),
  list: (params) => api.get('/booking/reservations', params),
  get: (id) => api.get(`/booking/reservations/${id}`),
  getByFolio: (folio) => api.get(`/booking/reservations/folio/${folio}`),
  getByQr: (token) => api.get(`/booking/reservations/qr/${token}`),
  /** Folio y QR de la partida, para imprimírselo al huésped. */
  pase: (id) => api.get(`/booking/reservations/${id}/pase`),
  update: (id, body) => api.patch(`/booking/reservations/${id}`, body),

  confirm: (id) => api.post(`/booking/reservations/${id}/confirm`),
  cancel: (id, reason) => api.post(`/booking/reservations/${id}/cancel`, { reason }),
  noShow: (id) => api.post(`/booking/reservations/${id}/no-show`),
  start: (id) => api.post(`/booking/reservations/${id}/start`),
  complete: (id) => api.post(`/booking/reservations/${id}/complete`),
  /** El campo se suspendió: en qué hoyo se quedaron y por qué. */
  interrumpir: (id, body) => api.post(`/booking/reservations/${id}/interrumpir`, body),
  /** Le repone la ronda al huésped, sin volver a cobrarle. Devuelve la nueva. */
  reagendar: (id, body) => api.post(`/booking/reservations/${id}/reagendar`, body),
  cambiarFecha: (id, body) => api.post(`/booking/reservations/${id}/cambiar-fecha`, body),
  cambiarEstado: (id, body) => api.post(`/booking/reservations/${id}/cambiar-estado`, body),

  // --- control de partidas abiertas (solo operaciones) ---
  /** Las partidas abiertas del día, con quién se juntó en cada una. */
  partidasAbiertas: (params) => api.get('/booking/partidas-abiertas', params),
  /** Cierra una partida abierta antes de que se llene, o la vuelve a abrir. */
  cerrarPartidaAbierta: (slotId, cerrar) =>
    api.post(`/booking/slots/${slotId}/partida-abierta/cerrar`, { cerrar }),
  /** Pasa una reserva de partida abierta a otra salida. */
  moverReserva: (id, tee_slot_id) =>
    api.post(`/booking/reservations/${id}/mover`, { tee_slot_id }),
  /** Abre o cierra la modalidad de partida abierta para un día completo. */
  reglaDelDia: (body) => api.post('/booking/partidas-abiertas/regla-del-dia', body),
};

export const checkinApi = {
  lookup: (params) => api.get('/checkin/lookup', params),
  perform: (id, body) => api.post(`/checkin/${id}`, body),
  pagoAnticipado: (id, body) => api.post(`/checkin/${id}/pago-anticipado`, body),
  replay: (id, body) => api.post(`/checkin/${id}/replay`, body),
  cuponera: (id, body) => api.post(`/checkin/${id}/cuponera`, body),
  replaySlots: (id) => api.get(`/checkin/${id}/replay-slots`),
  enviarRecibo: (id, destino) =>
    api.post(`/correos/reserva/${id}/recibo${destino ? `?destino=${encodeURIComponent(destino)}` : ''}`),
};

export const treasuryApi = {
  currentCash: () => api.get('/treasury/cash/current'),
  openCash: (body) => api.post('/treasury/cash/open', body),
  closeCash: (id, body) => api.post(`/treasury/cash/${id}/close`, body),
  cashSessions: (params) => api.get('/treasury/cash', params),

  settlementPreview: (params) => api.get('/treasury/settlements/preview', params),
  settlements: (params) => api.get('/treasury/settlements', params),
  generateSettlement: (params) => api.post(`/treasury/settlements?hotel_id=${params.hotel_id}&start=${params.start}&end=${params.end}`),
  settle: (id) => api.post(`/treasury/settlements/${id}/settle`),

  summary: (params) => api.get('/treasury/summary', params),
  ventas: (params) => api.get('/treasury/sales-breakdown', params),
  resumenEjecutivo: (params) => api.get('/treasury/executive-summary', params),
  miDia: () => api.get('/treasury/my-day'),
  pgaBenefits: (params) => api.get('/treasury/pga-benefits', params),
  facturacion: (params) => api.get('/treasury/facturacion', params),
  /** Baja el Excel de facturación y lo guarda con el nombre que manda el servidor. */
  facturacionExcel: async ({ start, end }) => {
    const token = tokenStore.get();
    const r = await fetch(`${BASE_URL}/treasury/facturacion/excel?start=${start}&end=${end}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!r.ok) throw new ApiError('No se pudo generar el Excel', r.status);
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement('a');
    a.href = url;
    a.download = `facturacion-${start}-a-${end}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  },
};

export const eventsApi = {
  list: (params) => api.get('/events', params),
  create: (body) => api.post('/events', body),
  release: (id) => api.post(`/events/${id}/release`),
};

export const cuponerasApi = {
  lista: (params) => api.get('/cuponeras', params),
  crear: (body) => api.post('/cuponeras', body),
  detalle: (id) => api.get(`/cuponeras/${id}`),
  porCodigo: (folio) => api.get(`/cuponeras/codigo/${encodeURIComponent(folio)}`),
  pago: (id, body) => api.post(`/cuponeras/${id}/pago`, body),
  reenviar: (id) => api.post(`/cuponeras/${id}/reenviar`),
  actualizar: (id, body) => api.patch(`/cuponeras/${id}`, body),
  cancelar: (id, body) => api.post(`/cuponeras/${id}/cancelar`, body),
  canjear: (id, body) => api.post(`/cuponeras/${id}/canjear`, body),
  anularUso: (id, body) => api.post(`/cuponeras/usos/${id}/anular`, body),
};

/**
 * Baja un reporte como Excel de verdad (.xlsx, con formato). La pantalla manda
 * lo que muestra en bloques: {titulo, encabezado, formatos, filas}. Los formatos
 * son 'dinero' | 'entero' | 'decimal' | 'porcentaje' | 'texto'; una celda suelta
 * puede llevar el suyo como {v: valor, f: formato}.
 */
export async function descargarExcel({ archivo, hoja, bloques }) {
  const token = tokenStore.get();
  const r = await fetch(`${BASE_URL}/exportar/excel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ archivo, hoja, bloques }),
  });
  if (!r.ok) throw new ApiError('No se pudo generar el Excel', r.status);
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = archivo.endsWith('.xlsx') ? archivo : `${archivo}.xlsx`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export const tiendaApi = {
  productos: (params) => api.get('/tienda/productos', params),
  /** Baja el inventario como Excel: solo los productos que se ven en pantalla. */
  exportarInventario: async (ids) => {
    const token = tokenStore.get();
    const r = await fetch(`${BASE_URL}/tienda/productos/exportar`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify({ ids }),
    });
    if (!r.ok) throw new ApiError('No se pudo generar el Excel', r.status);
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement('a');
    a.href = url;
    a.download = `inventario-tienda-${new Date().toISOString().slice(0, 10)}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  },
  porCodigo: (codigo) => api.get(`/tienda/productos/codigo/${encodeURIComponent(codigo)}`),
  resumen: () => api.get('/tienda/resumen'),
  crear: (body, atendio) => api.post(`/tienda/productos?atendio=${encodeURIComponent(atendio)}`, body),
  actualizar: (id, body) => api.patch(`/tienda/productos/${id}`, body),
  precioPorMargen: (body) => api.post('/tienda/productos/precio-por-margen', body),
  mover: (id, body) => api.post(`/tienda/productos/${id}/movimientos`, body),
  conteo: (body) => api.post('/tienda/productos/conteo', body),
  movimientos: (params) => api.get('/tienda/movimientos', params),
  // `atiende`: nombre que quedará como quien abrió la caja si se abre sola.
  cajaActual: (params) => api.get('/tienda/caja/actual', params),
  fondoCaja: (body) => api.put('/tienda/caja/fondo', body),
  abrirCaja: (body) => api.post('/tienda/caja/abrir', body),
  cerrarCaja: (body) => api.post('/tienda/caja/cerrar', body),
  cortes: () => api.get('/tienda/caja/cortes'),
  corte: (id) => api.get(`/tienda/caja/cortes/${id}`),
  arqueo: (id, body) => api.post(`/tienda/caja/cortes/${id}/arqueo`, body),
  vender: (body) => api.post('/tienda/ventas', body),
  ventas: (params) => api.get('/tienda/ventas', params),
  venta: (id) => api.get(`/tienda/ventas/${id}`),
  cancelar: (id, body) => api.post(`/tienda/ventas/${id}/cancelar`, body),
  reportes: (params) => api.get('/tienda/reportes', params),
  mermas: (params) => api.get('/tienda/mermas', params),
  solicitarMerma: (body) => api.post('/tienda/mermas', body),
  autorizarMerma: (id, body) => api.post(`/tienda/mermas/${id}/autorizar`, body),
  rechazarMerma: (id, body) => api.post(`/tienda/mermas/${id}/rechazar`, body),
  cancelarMerma: (id, body) => api.post(`/tienda/mermas/${id}/cancelar`, body),
  /** La evidencia pide sesión, así que no se puede poner en un <img src>: se baja con el token. */
  evidenciaMerma: async (id) => {
    const r = await fetch(`${BASE_URL}/tienda/mermas/${id}/evidencia`, {
      headers: { Authorization: `Bearer ${tokenStore.get()}` },
    });
    if (!r.ok) throw new ApiError('No se pudo abrir la evidencia', r.status);
    const blob = await r.blob();
    return { url: URL.createObjectURL(blob), tipo: blob.type };
  },
};

export const auditApi = {
  list: (params) => api.get('/audit', params),
};

export const dashboardApi = {
  get: (params) => api.get('/dashboard', params),
};

export const usersApi = {
  list: (params) => api.get('/users', params),
  create: (body) => api.post('/users', body),
  update: (id, body) => api.patch(`/users/${id}`, body),
  /** La Administración cierra las sesiones abiertas de una cuenta. */
  cerrarSesiones: (id) => api.post(`/users/${id}/revoke-sessions`),
};

/** Correos que manda el club: el pase con QR y el recibo del cobro. */
export const correosApi = {
  bandeja: (params) => api.get('/correos', params),
  deLaReserva: (id) => api.get(`/correos/reserva/${id}`),
  reenviarPase: (id, destino) =>
    api.post(`/correos/reserva/${id}/pase${destino ? `?destino=${encodeURIComponent(destino)}` : ''}`),
  enviarRecibo: (id, destino) =>
    api.post(`/correos/reserva/${id}/recibo${destino ? `?destino=${encodeURIComponent(destino)}` : ''}`),
  reintentar: (correoId) => api.post(`/correos/${correoId}/reintentar`),
  /** Imagen del pase, ya autenticada, lista para un <img src>. */
  qr: (reservationId) => descargar(`/correos/reserva/${reservationId}/qr.png`),
};
