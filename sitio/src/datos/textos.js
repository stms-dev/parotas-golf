/**
 * Todo lo que el sitio dice, en los dos idiomas.
 *
 * Un solo archivo a propósito: con dos idiomas y cinco pantallas, repartir las
 * frases por componente obliga a abrir cinco archivos para revisar que una
 * traducción cuadre con otra. Aquí se leen una debajo de la otra.
 *
 * La clave nombra la pantalla y lo que es —`tarifas.incluye`, no `k_42`— para
 * que al leer el componente se entienda qué va a salir sin venir a buscarlo.
 *
 * El inglés no es la traducción literal del español. «Le apartamos la salida
 * treinta minutos mientras paga» en inglés literal suena a aviso de banco; lo
 * que dice es lo mismo con las palabras que usaría un club de golf
 * angloparlante. Donde el español trata de usted, el inglés simplemente no
 * tiene esa distinción y se queda en su registro cortés normal.
 */
export const TEXTOS = {
  es: {
    // ------------------------------------------------------------ el marco
    'nav.inicio': 'Inicio',
    'nav.campo': 'Campo',
    'nav.tarifas': 'Green Fee',
    'nav.reservar': 'Reservar tee time',
    'nav.evento': 'Charter y torneos privados',
    'nav.acceder': 'Acceder',
    'nav.irAlInicio': 'Ir al inicio',
    'nitidez.boton': 'Fondo',
    'nitidez.aria': 'Cambiar el fondo entre HD y difuminado',
    'pie.nombre': 'Las Parotas',
    'pie.lugar': 'Bahías de Huatulco, Oaxaca',
    // La conjunción con la que se cierra una enumeración escrita.
    'lista.union': 'y',
    /*
     * La terminación de plural de «jugador», para las frases que llevan el
     * número al lado: «2 jugadores», «2 players». No es una regla de plurales
     * de verdad —no la necesita: el único plural del sitio es este, y ninguno
     * de los dos idiomas cambia la palabra, solo le agrega una letra—. Si
     * algún día hace falta pluralizar otra cosa, esto no se estira: ahí sí
     * toca `Intl.PluralRules`.
     */
    'plural.jugador': 'es',
    'mapa.hoyo': 'Hoyo {n} · par {par}',
    'mapa.alt': 'Trazo del campo: dieciocho hoyos',
    'mapa.unHoyo': 'Hoyo {n}, par {par}',

    // ------------------------------------------------------------- inicio
    'salida.lugar': 'Bahías de Huatulco, Oaxaca',
    'salida.titulo1': 'Campo de Golf',
    'salida.titulo2': 'Las Parotas',
    'salida.subtitulo': 'Campo de Golf',
    'salida.cuerpo':
      'La exuberante vegetación de Huatulco se conjugó con un campo de golf ' +
      'y dio como resultado uno de los mejores diseños del arquitecto Agustín ' +
      'Pizá, quien consideró cada aspecto del medio para que tu ronda sea ' +
      'inigualable y puedas disfrutar de la belleza del golf, del mar, las ' +
      'montañas y estos árboles magníficos por los que nos llamamos, Las Parotas.',
    'salida.par': 'Par',
    'salida.hoyos': 'Hoyos',
    'salida.salidas': 'Tee times',
    'salida.diseno': 'Diseño',
    'salida.reservar': 'Reservar tee time',
    'salida.verTarifas': 'Ver Green Fee',

    // ---------------------------------------------------------- el campo
    'campo.rotHoyo': 'Hoyo {n}',
    'campo.rotPar': 'Par {par}',
    'campo.par': 'Par {par} · {mitad}',
    'campo.ida': 'la ida',
    'campo.vuelta': 'la vuelta',
    'campo.foto': 'El campo en el hoyo {n}',
    'campo.anterior': 'Hoyo anterior',
    'campo.siguiente': 'Hoyo siguiente',
    'campo.cuenta': '{n} de 18',

    // ------------------------------------------------------------ tarifas
    'tarifas.titulo': 'Green Fee',
    'tarifas.localTitulo': 'Tarifa local · 18 hoyos',
    'tarifas.localTexto':
      '¿Vives en Huatulco? Tenemos una tarifa especial para residentes con credencial.',
    'tarifas.localBoton': 'Pulsa aquí para información',
    'tarifas.incluye':
      'El Green Fee incluye {incluido}. Precios por jugador en MXN, impuestos incluidos.',
    'tarifas.ronda': 'Ronda',
    'tarifas.semana': 'Lun a jue',
    'tarifas.fin': 'Vie a dom',
    'tarifas.hoyos': '{n} hoyos',
    'tarifas.adulto': 'Adulto',
    'tarifas.menores': 'Junior · 16 años o menos',
    'tarifas.practicaDetalle': '120 pelotas o 90 minutos',
    'tarifas.local': 'Local · vive en Huatulco, con credencial',
    'tarifas.soloEntreSemana': 'paga adulto',
    'tarifas.twilight': 'Twilight · salidas de 2:00 a 3:00 pm',
    'tarifas.noIncluye': 'No incluye caddie, propinas, bebidas ni pelotas de juego.',
    'tarifas.aparte': 'Extras',
    'tarifas.pagoDirecto': 'se le paga directo',
    'tarifas.reservar': 'Reservar tee time',
    'tarifas.carrito': 'carrito compartido',
    'tarifas.scorecard': 'tarjeta de score',
    'tarifas.tees': '10 tees',
    'tarifas.pelotas': 'zona de práctica con 20 pelotas',
    'extra.CADDIE': 'Caddie',
    'extra.CADDIE.nota': 'Se le paga directo al caddie; no incluye propina.',
    'extra.BASTONES': 'Renta de bastones',
    'extra.BASTONES.nota': 'Set básico de 10 bastones: putter, madera, driver y hierros. Uno por jugador.',
    'extra.ACOMPANANTE': 'Acompañante',
    'extra.ACOMPANANTE.nota': 'Para quien va en el carrito sin jugar. No incluye equipo.',
    'extra.PRACTICA': 'Zona de práctica',
    'extra.PRACTICA.nota': '120 pelotas o 90 minutos. No incluye bastones ni tees. Vie a dom: {fin}.',

    // ----------------------------------------------------- evento privado
    'evento.titulo': 'Charter y torneos privados',
    'evento.invitacion': '¿Quieres organizar un torneo privado?',
    'evento.boton': 'Contáctanos',

    // ----------------------------------------------------------- reservar
    'reservar.titulo': 'Reservar tee time',
    'reservar.huesped': '¿Eres huésped de un hotel?',
    'reservar.huespedSi': 'Sí',
    'reservar.huespedNo': 'No',
    'reservar.hotel': 'Elige tu hotel',
    'reservar.habitacion': 'Número de habitación (opcional)',
    'falta.hotel': 'Elige el hotel donde te hospedas.',
    'falta.habitacion': 'Escribe tu número de habitación.',
    'reservar.apartado': 'Le apartamos su reserva durante {minutos} minutos mientras paga',
    'reservar.apartadoSinMinutos': 'Le apartamos su reserva mientras paga',
    'reservar.paso1': 'Paquete',
    'reservar.paso2': 'Día y hora',
    'reservar.paso3': 'Jugadores',
    'reservar.paso4': 'Revisión',
    'reservar.atras': 'Atrás',
    'reservar.siguiente': 'Siguiente',
    'reservar.recorrido': 'Recorrido del campo',
    'reservar.nueve': '9 hoyos',
    'reservar.dieciocho': '18 hoyos',
    'reservar.media': 'Media vuelta. Por internet solo con jugadores adultos.',
    'reservar.completa': 'La vuelta completa, par 72.',
    'reservar.par9': 'Par {par}',
    'reservar.pax': '{min}–{max} PAX',
    'reservar.paxFijo': '{max} PAX',
    'reservar.queDia': '¿Qué día?',
    'reservar.finDeSemana': ' · fin de semana, la tarifa es más alta',
    'reservar.queHora': '¿A qué hora?',
    'reservar.consultando': 'Consultando las salidas…',
    'reservar.sinSistema': 'No podemos consultar las salidas en este momento.',
    'reservar.diaCerrado': 'Las reservas para ese día ya cerraron. Elija una fecha posterior.',
    'reservar.twilight':
      'Las de color turquesa son twilight, desde las {desde} · el campo cierra a las {cierre}',
    'reservar.sinLugares': 'No quedan lugares a esa hora',
    'reservar.abiertaLeyenda': 'Partida abierta ya iniciada: usted se une a otros jugadores.',
    'reservar.abiertaConteo': 'Partida abierta: con su reserva irían {van} de {max} jugadores ({ya} ya reservados). Los lugares restantes los toman otros jugadores.',
    'reservar.abiertaTitulo': 'Partida abierta · {n} lugares disponibles',
    'reservar.quienes': 'Quiénes juegan',
    'reservar.unoMenos': 'Uno menos',
    'reservar.unoMas': 'Uno más',
    'reservar.agregarJugador': 'Agregar jugador',
    'reservar.agregarAcompanante': 'Agregar acompañante',
    'reservar.acompanantes': 'Acompañantes (no juegan)',
    'reservar.acompanantesNota': 'Van en el carrito y no toman lugar en la salida. Cada acompañante paga {precio}.',
    'reservar.nombreAcomp': 'Nombre del acompañante',
    'reservar.quitarAcomp': 'Quitar acompañante',
    'reservar.acompRenglon': 'Acompañantes ×{n}',
    'falta.nombreAcomp': 'Falta el nombre del acompañante {n}.',
    'reservar.titular': 'Titular',
    'reservar.nombreTitular': 'Nombre completo del titular',
    'reservar.nombre': 'Nombre completo',
    'reservar.edad': 'Edad',
    'reservar.handicap': 'Handicap/GHIN',
    'reservar.pga': 'PGA (opcional)',
    'reservar.bastonesTitulo': 'Bastones propios · renta',
    'reservar.traeBastones': 'Bastones propios',
    'reservar.rentaBastones': 'Renta',
    'reservar.diestro': 'Diestro',
    'reservar.zurdo': 'Zurdo',
    'reservar.renta': 'renta {precio}',
    'reservar.notaEdad': 'Green Fee junior aplicable a jugadores de 16 años o menos.',
    'reservar.pase': 'Correo electrónico para envío de su reserva',
    'reservar.noLlego': 'Si no recibe su reserva por correo, comuníquese al {telefono}.',
    'reservar.correo': 'Correo del titular',
    'reservar.telefono': 'Teléfono',
    'reservar.comentario': 'Comentario adicional (opcional)',
    'falta.telefono': 'Escribe un teléfono de contacto.',
    'reservar.politicasTitulo': 'Políticas y Reglamento',
    'reservar.politicasLeer': 'Léalas antes de pagar.',
    'reservar.politicasAcepto': 'He leído y acepto las Políticas y Reglamento.',
    'falta.politicas': 'Confirme que leyó las Políticas y Reglamento.',
    'reservar.avisoAcepto': 'He leído y acepto el',
    'reservar.avisoLink': 'Aviso de Privacidad',
    'falta.aviso': 'Confirme que leyó el Aviso de Privacidad.',
    'reservar.calculando': 'Calculando su cuenta…',
    'reservar.paquete': 'Paquete',
    'reservar.salida': 'Salida',
    'reservar.paseA': 'Pase a',
    'reservar.aLas': '{dia} a las {hora}',
    'reservar.hoyosDe': '{n} hoyos',
    'reservar.infantil': 'Junior',
    'reservar.adulto': 'Adulto',
    'reservar.local': 'Local',
    'reservar.noLocal': 'No soy local',
    'reservar.siLocal': 'Vivo en Huatulco',
    'reservar.notaLocal':
      'Tarifa local en 18 hoyos de lunes a jueves; otros días se cobra como adulto. ' +
      'Presente su credencial en la casa club.',
    'reservar.sinPractica': 'Sin zona de práctica',
    'reservar.conPractica': 'Zona de práctica {precio}',
    'reservar.practicaRenglon': 'Zona de práctica × {n}',
    'reservar.greenFees': 'Green Fee',
    'reservar.sets': 'Renta de bastones · {n} {palabra}',
    'reservar.set': 'set',
    'reservar.setPlural': 'sets',
    'reservar.caddie': 'Caddie · {precio}',
    'reservar.caddieNota':
      'se le paga directo a él, no va en esta cuenta',
    'reservar.incluye':
      'Incluye carrito compartido, tarjeta de score, 10 tees y zona de práctica con 20 pelotas. Preséntese en la casa ' +
      'club quince minutos antes de su reserva.',
    'reservar.conocimientos': 'Al reservar acepta que tiene los conocimientos básicos para jugar golf.',
    'reservar.pagoSeguro': 'Pago seguro con Stripe',
    'reservar.pagoNota':
      'Al confirmar lo mandamos a la página de pago de Stripe y vuelve aquí con su ' +
      'folio. Su tarjeta nunca pasa por el servidor del club. Aceptamos Visa, ' +
      'Mastercard y American Express.',
    'reservar.total.usd': '≈ {usd} USD · {n} jugador{es}{stripe}',
    'reservar.total.stripe': ' · paga en Stripe',
    'reservar.sinCuenta': 'Su cuenta se calcula cuando estén los jugadores.',
    'reservar.pagar': 'Pagar con tarjeta',
    'reservar.apartar': 'Apartar esta reserva',
    'reservar.unMomento': 'Un momento…',
    'reservar.noDisponible': 'Reservas no disponibles',

    // avisos de lo que falta
    'falta.hora': 'Elija una hora de salida.',
    'falta.nombre': 'Falta el nombre completo del jugador {n}.',
    'falta.edad': 'Falta la edad del jugador {n}: de ella depende su tarifa.',
    'falta.correo': 'Hace falta el correo del titular: ahí le llega su pase.',
    'falta.cuenta': 'Estamos calculando su cuenta.',
    'reservar.sinAbiertas':
      'Ese día el campo no está armando partidas abiertas. Reserve con cuatro ' +
      'jugadores o elija otra fecha.',
    'reservar.cambioPaquete':
      'El {dia} el campo no está armando partidas abiertas. Se cambió el paquete a En Grupo.',
    'reservar.sinConexion':
      'No pudimos conectar con el sistema de reservas. Llámenos y con gusto le ' +
      'apartamos su reserva.',

    // el final
    'listo.sinReserva': 'Sin reserva',
    'listo.pagado': 'Pago recibido',
    'listo.confirmando': 'Confirmando su pago',
    'listo.cancelado':
      'No se completó el pago, así que el horario volvió a estar disponible. No se ' +
      'le cobró nada. Puede elegir otro horario cuando quiera.',
    'listo.detalle':
      '{dia} a las {hora}, {n} {quien}. Le enviamos su pase y el detalle de su ' +
      'pago por correo electrónico. Preséntese en la casa club quince minutos antes.',
    'listo.entrando':
      'Su pago está entrando. En cuanto nos lo confirmen —normalmente son segundos— ' +
      'le llega su pase por correo. No hace falta que vuelva a pagar.',
    'listo.otroHorario': 'Elegir otro horario',
    'listo.otraSalida': 'Hacer otra reserva',
    'listo.noEncontrada': 'No encontramos esa reserva.',

    // el diálogo de cancelación
    'cancelado.titulo': 'No se hizo la reserva',
    'cancelado.cuerpo':
      'Se canceló el pago, así que el horario volvió a estar disponible. No se le ' +
      'cobró nada y no hay nada que cancelar. Puede elegir otro horario cuando quiera.',
    'dialogo.entendido': 'Entendido',

    // paquetes
    'paquete.GRUPO': 'En Grupo',
    'paquete.GRUPO.detalle':
      'Salida exclusiva para su grupo, a partir de cuatro jugadores. El titular organiza al grupo y reserva para todos.',
    'paquete.PARTIDA_ABIERTA': 'Partida Abierta',
    'paquete.PARTIDA_ABIERTA.detalle':
      'Para quien reserva solo o con pocas personas: se le empareja con otros jugadores hasta completar cuatro, aunque se hospeden en hoteles distintos.',
    'paquete.noGrupo': 'Ese día solo se reserva en partida abierta.',
    'reservar.sinGrupo': 'El {dia} solo se reserva en partida abierta.',
    'paquete.noAbiertas': 'Ese día el campo no está armando partidas abiertas.',
    'paquete.PRACTICA': 'Práctica',
    'paquete.PRACTICA.detalle':
      'Acceso a la zona de práctica, sin salir al campo. Puede reservar uno o varios jugadores, con o sin acompañantes.',
    'reservar.horaLlegada': '¿A qué hora llega?',
    'reservar.zonaPractica': 'Zona de práctica',
    'reservar.practicaPrecio': '{precio} por persona · {fin} de viernes a domingo',
    'reservar.personaPractica': 'Zona de práctica',
    'quien.jugador': 'jugador',
    'quien.jugadores': 'jugadores',
    'quien.persona': 'persona',
    'quien.personas': 'personas',
  },

  en: {
    // ------------------------------------------------------------ el marco
    'nav.inicio': 'Home',
    'nav.campo': 'Gallery',
    'nav.tarifas': 'Green Fee',
    'nav.reservar': 'Book a tee time',
    'nav.evento': 'Charter & private tournaments',
    'nav.acceder': 'Sign in',
    'nav.irAlInicio': 'Back to home',
    'nitidez.boton': 'Background',
    'nitidez.aria': 'Switch background between HD and blurred',
    'pie.nombre': 'Las Parotas',
    'pie.lugar': 'Bahías de Huatulco, Oaxaca',
    'lista.union': 'and',
    'plural.jugador': 's',
    'mapa.hoyo': 'Hole {n} · par {par}',
    'mapa.alt': 'Course routing: eighteen holes',
    'mapa.unHoyo': 'Hole {n}, par {par}',

    // ------------------------------------------------------------- inicio
    'salida.lugar': 'Bahías de Huatulco, Oaxaca',
    'salida.titulo1': 'Golf Course',
    'salida.titulo2': 'Las Parotas',
    'salida.subtitulo': 'Golf Course',
    'salida.cuerpo':
      'The lush vegetation of Huatulco came together with a golf course to ' +
      'produce one of architect Agustín Pizá’s finest designs. He considered ' +
      'every aspect of the landscape so your round is one of a kind — the ' +
      'beauty of golf, the ocean, the mountains, and the magnificent trees ' +
      'that give us our name, Las Parotas.',
    'salida.par': 'Par',
    'salida.hoyos': 'Holes',
    'salida.salidas': 'Tee times',
    'salida.diseno': 'Design',
    'salida.reservar': 'Book a tee time',
    'salida.verTarifas': 'See rates',

    // ---------------------------------------------------------- el campo
    'campo.rotHoyo': 'Hole {n}',
    'campo.rotPar': 'Par {par}',
    'campo.par': 'Par {par} · {mitad}',
    'campo.ida': 'front nine',
    'campo.vuelta': 'back nine',
    'campo.foto': 'The course at hole {n}',
    'campo.anterior': 'Previous hole',
    'campo.siguiente': 'Next hole',
    'campo.cuenta': '{n} of 18',

    // ------------------------------------------------------------ tarifas
    'tarifas.titulo': 'Green Fee',
    'tarifas.localTitulo': 'Local rate · 18 holes',
    'tarifas.localTexto':
      'Live in Huatulco? We offer a special rate for residents with ID.',
    'tarifas.localBoton': 'Tap here for info',
    'tarifas.incluye':
      'The Green Fee includes {incluido}. Per player in MXN, taxes included.',
    'tarifas.ronda': 'Round',
    'tarifas.semana': 'Mon–Thu',
    'tarifas.fin': 'Fri–Sun',
    'tarifas.hoyos': '{n} holes',
    'tarifas.adulto': 'Adult',
    'tarifas.menores': 'Junior · 16 and under',
    'tarifas.practicaDetalle': '120 balls or 90 minutes',
    'tarifas.local': 'Local · Huatulco residents, with ID',
    'tarifas.soloEntreSemana': 'adult rate',
    'tarifas.twilight': 'Twilight · tee times 2:00–3:00 pm',
    'tarifas.noIncluye': 'Caddie, tips, drinks and playing balls are not included.',
    'tarifas.aparte': 'Extras',
    'tarifas.pagoDirecto': 'paid directly',
    'tarifas.reservar': 'Book a tee time',
    'tarifas.carrito': 'a shared cart',
    'tarifas.scorecard': 'a scorecard',
    'tarifas.tees': '10 tees',
    'tarifas.pelotas': 'practice area with 20 balls',
    'extra.CADDIE': 'Caddie',
    'extra.CADDIE.nota': 'Paid directly to the caddie; tip not included.',
    'extra.BASTONES': 'Club rental',
    'extra.BASTONES.nota': 'Basic 10-club set: putter, wood, driver and irons. One per player.',
    'extra.ACOMPANANTE': 'Non-playing guest',
    'extra.ACOMPANANTE.nota': 'For anyone riding along without playing. No equipment included.',
    'extra.PRACTICA': 'Practice area',
    'extra.PRACTICA.nota': '120 balls or 90 minutes. Clubs and tees not included. Fri–Sun: {fin}.',

    // ----------------------------------------------------- evento privado
    'evento.titulo': 'Charter & private tournaments',
    'evento.invitacion': 'Want to organize a private tournament?',
    'evento.boton': 'Contact us',

    // ----------------------------------------------------------- reservar
    'reservar.titulo': 'Book a tee time',
    'reservar.huesped': 'Are you a hotel guest?',
    'reservar.huespedSi': 'Yes',
    'reservar.huespedNo': 'No',
    'reservar.hotel': 'Choose your hotel',
    'reservar.habitacion': 'Room number (optional)',
    'falta.hotel': 'Please choose the hotel where you are staying.',
    'falta.habitacion': 'Please enter your room number.',
    'reservar.apartado': 'We hold your tee time for {minutos} minutes while you pay',
    'reservar.apartadoSinMinutos': 'We hold your tee time while you pay',
    'reservar.paso1': 'Package',
    'reservar.paso2': 'Date & time',
    'reservar.paso3': 'Players',
    'reservar.paso4': 'Review',
    'reservar.atras': 'Back',
    'reservar.siguiente': 'Next',
    'reservar.recorrido': 'Round',
    'reservar.nueve': '9 holes',
    'reservar.dieciocho': '18 holes',
    'reservar.media': 'Half a round. Online, adults only.',
    'reservar.completa': 'The full round, par 72.',
    'reservar.par9': 'Par {par}',
    'reservar.pax': '{min}–{max} players',
    'reservar.paxFijo': '{max} players',
    'reservar.queDia': 'Which day?',
    'reservar.finDeSemana': ' · weekend rate applies',
    'reservar.queHora': 'What time?',
    'reservar.consultando': 'Checking tee times…',
    'reservar.sinSistema': 'We cannot check tee times right now.',
    'reservar.diaCerrado': 'Bookings for that day are closed. Please pick a later date.',
    'reservar.twilight':
      'The turquoise ones are twilight, from {desde} · the course closes at {cierre}',
    'reservar.sinLugares': 'No spots left at that time',
    'reservar.abiertaLeyenda': 'Open game already started: you join other players.',
    'reservar.abiertaConteo': 'Open game: with your booking there would be {van} of {max} players ({ya} already booked). Other players take the remaining spots.',
    'reservar.abiertaTitulo': 'Open game · {n} spots available',
    'reservar.quienes': "Who's playing",
    'reservar.unoMenos': 'One fewer',
    'reservar.unoMas': 'One more',
    'reservar.agregarJugador': 'Add a player',
    'reservar.agregarAcompanante': 'Add a companion',
    'reservar.acompanantes': 'Companions (not playing)',
    'reservar.acompanantesNota': 'They ride in the cart and do not take a spot on the tee time. Each companion pays {precio}.',
    'reservar.nombreAcomp': "Companion's name",
    'reservar.quitarAcomp': 'Remove companion',
    'reservar.acompRenglon': 'Companions ×{n}',
    'falta.nombreAcomp': "Companion {n}'s name is missing.",
    'reservar.titular': 'Lead player',
    'reservar.nombreTitular': 'Lead player, full name',
    'reservar.nombre': 'Full name',
    'reservar.edad': 'Age',
    'reservar.handicap': 'Handicap/GHIN',
    'reservar.pga': 'PGA (optional)',
    'reservar.bastonesTitulo': 'Own clubs · rental',
    'reservar.traeBastones': 'Own clubs',
    'reservar.diestro': 'Right-handed',
    'reservar.zurdo': 'Left-handed',
    'reservar.renta': 'rental {precio}',
    'reservar.notaEdad': 'Junior Green Fee applies to players aged 16 and under.',
    'reservar.pase': 'Email address for sending your booking',
    'reservar.noLlego': 'If you do not receive your booking by email, please call {telefono}.',
    'reservar.correo': 'Lead player email',
    'reservar.telefono': 'Phone',
    'reservar.comentario': 'Additional comment (optional)',
    'falta.telefono': 'Please enter a contact phone number.',
    'reservar.politicasTitulo': 'Policies and Rules',
    'reservar.politicasLeer': 'Please read them before paying.',
    'reservar.politicasAcepto': 'I have read and accept the Policies and Rules.',
    'falta.politicas': 'Please confirm you have read the Policies and Rules.',
    'reservar.avisoAcepto': 'I have read and accept the',
    'reservar.avisoLink': 'Privacy Notice (Spanish)',
    'falta.aviso': 'Please confirm you have read the Privacy Notice.',
    'reservar.rentaBastones': 'Rent',
    'reservar.calculando': 'Working out your total…',
    'reservar.paquete': 'Package',
    'reservar.salida': 'Tee time',
    'reservar.paseA': 'Pass to',
    'reservar.aLas': '{dia} at {hora}',
    'reservar.hoyosDe': '{n} holes',
    'reservar.infantil': 'Junior',
    'reservar.adulto': 'Adult',
    'reservar.local': 'Local',
    'reservar.noLocal': 'Not a local',
    'reservar.siLocal': 'I live in Huatulco',
    'reservar.notaLocal':
      'Local rate applies to 18 holes Monday to Thursday; other days are charged ' +
      'the adult rate. Please show your ID at the clubhouse.',
    'reservar.sinPractica': 'No practice area',
    'reservar.conPractica': 'Practice area {precio}',
    'reservar.practicaRenglon': 'Practice area × {n}',
    'reservar.greenFees': 'Green Fee',
    'reservar.sets': 'Club rental · {n} {palabra}',
    'reservar.set': 'set',
    'reservar.setPlural': 'sets',
    'reservar.caddie': 'Caddie · {precio}',
    'reservar.caddieNota':
      'paid directly to the caddie, not part of this total',
    'reservar.incluye':
      'Includes a shared cart, a scorecard, 10 tees, and the practice area with 20 balls. Please come to the ' +
      'clubhouse fifteen minutes before your tee time.',
    'reservar.conocimientos': 'By booking you confirm that you have the basic knowledge needed to play golf.',
    'reservar.pagoSeguro': 'Secure payment with Stripe',
    'reservar.pagoNota':
      'When you confirm we send you to Stripe to pay, and you come back here with ' +
      'your booking number. Your card never touches the club server. We accept ' +
      'Visa, Mastercard and American Express.',
    'reservar.total.usd': '≈ {usd} USD · {n} player{es}{stripe}',
    'reservar.total.stripe': ' · pay with Stripe',
    'reservar.sinCuenta': 'Your total appears once the players are in.',
    'reservar.pagar': 'Pay by card',
    'reservar.apartar': 'Hold this tee time',
    'reservar.unMomento': 'One moment…',
    'reservar.noDisponible': 'Booking unavailable',

    'falta.hora': 'Please pick a tee time.',
    'falta.nombre': "Player {n}'s full name is missing.",
    'falta.edad': "Player {n}'s age is missing — the rate depends on it.",
    'falta.correo': 'We need the lead player email: that is where the pass goes.',
    'falta.cuenta': 'We are working out your total.',
    'reservar.sinAbiertas':
      'The course is not making up open groups that day. Book with four players or ' +
      'pick another date.',
    'reservar.cambioPaquete':
      'The course is not making up open groups on {dia}. The package was changed to Group.',
    'reservar.sinConexion':
      'We could not reach the booking system. Give us a call and we will gladly hold ' +
      'your tee time.',

    'listo.sinReserva': 'No booking',
    'listo.pagado': 'Payment received',
    'listo.confirmando': 'Confirming your payment',
    'listo.cancelado':
      'The payment was not completed, so the tee time is available again. You were ' +
      'not charged. Pick another time whenever you like.',
    'listo.detalle':
      '{dia} at {hora}, {n} {quien}. We are sending your pass and your payment ' +
      'details by email. Please come to the clubhouse fifteen minutes before.',
    'listo.entrando':
      'Your payment is coming through. As soon as it clears — usually seconds — your ' +
      'pass arrives by email. No need to pay again.',
    'listo.otroHorario': 'Pick another time',
    'listo.otraSalida': 'Book another tee time',
    'listo.noEncontrada': 'We could not find that booking.',

    'cancelado.titulo': 'No booking was made',
    'cancelado.cuerpo':
      'The payment was cancelled, so the tee time is available again. You were not ' +
      'charged and there is nothing to cancel. Pick another time whenever you like.',
    'dialogo.entendido': 'Got it',

    'paquete.GRUPO': 'Group',
    'paquete.GRUPO.detalle':
      'An exclusive tee time for your group, from four players. The lead player organizes the group and books for everyone.',
    'paquete.PARTIDA_ABIERTA': 'Open group',
    'paquete.PARTIDA_ABIERTA.detalle':
      'For guests booking alone or in small numbers: you are matched with other players until the group reaches four, even if they stay at different hotels.',
    'paquete.noGrupo': 'Only open groups can be booked that day.',
    'reservar.sinGrupo': 'Only open groups can be booked on {dia}.',
    'paquete.noAbiertas': 'The course is not making up open groups that day.',
    'paquete.PRACTICA': 'Practice',
    'paquete.PRACTICA.detalle':
      'Access to the practice area, without playing a round. One or several players can book, with or without guests.',
    'reservar.horaLlegada': 'What time will you arrive?',
    'reservar.zonaPractica': 'Practice area',
    'reservar.practicaPrecio': '{precio} per person · {fin} Friday to Sunday',
    'reservar.personaPractica': 'Practice area',
    'quien.jugador': 'player',
    'quien.jugadores': 'players',
    'quien.persona': 'person',
    'quien.personas': 'people',
  },
};
