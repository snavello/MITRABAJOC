/* Eventos — pestaña de /app (PLAN_EVENTOS.md, bloque 2).
   El afiliado ve los eventos de su sindicato (y de su seccional), reserva hasta el tope,
   paga por MercadoPago (o, si es gratuito, queda confirmado al instante) y abre su entrada.
   El pago lo confirma solo el aviso de MercadoPago: al volver se sondea la reserva hasta que
   deje de estar pendiente. Todo texto que viene del servidor entra con textContent. Se carga al
   abrir la pestaña por primera vez. */
(function () {
  'use strict';
  var panel = document.getElementById('tp-eventos');
  if (!panel) return;
  var API = '/api/app/eventos';
  var N = window.NumAR || { miles: function (v) { return String(v); } };
  var $ = function (id) { return document.getElementById(id); };

  var estado = { iniciada: false, eventos: [], cant: {}, aviso: null };
  var sondeos = {};            // reserva_id -> timer
  var ocupado = {};            // evento_id -> true mientras hay un pedido en vuelo

  /* ---------- utilidades ---------- */
  function h(tag, props) {
    var e = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      var v = props[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k.indexOf('on') === 0) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? '' : v);
    });
    for (var i = 2; i < arguments.length; i++) {
      [].concat(arguments[i]).forEach(function (c) {
        if (c === null || c === undefined || c === false) return;
        e.append(c.nodeType ? c : document.createTextNode(String(c)));
      });
    }
    return e;
  }
  function vaciar(e) { while (e.firstChild) e.removeChild(e.firstChild); return e; }
  function pesos(n) { return '$ ' + N.miles(Math.round(Number(n || 0))); }
  function mmss(ms) {
    var t = Math.max(0, Math.round(ms / 1000)), m = Math.floor(t / 60), s = t % 60;
    return m + ':' + String(s).padStart(2, '0');
  }
  // `vence` es hora de Buenos Aires (UTC-3, sin horario de verano).
  function aMs(iso) {
    if (!iso) return NaN;
    return Date.parse(/[zZ]|[+-]\d{2}:?\d{2}$/.test(iso) ? iso : iso.replace(' ', 'T') + '-03:00');
  }

  /* ---------- red: la pedirJson de la página (trae los errores de servidor ya explicados) ---------- */
  // Sus mensajes vienen como HTML (llevan el código en un <span>): acá se pasan a texto plano.
  function textoPlano(msg) {
    try { return new DOMParser().parseFromString(String(msg || ''), 'text/html').body.textContent.replace(/\s+/g, ' ').trim(); }
    catch (_) { return 'No se pudo completar la operación.'; }
  }
  async function pedir(url, opc) {
    opc = opc || {};
    var init = { method: opc.json !== undefined ? 'POST' : (opc.method || 'GET'), credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'application/json' } };
    if (opc.json !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opc.json); }
    try {
      if (typeof window.pedirJson === 'function') return await window.pedirJson(url, init);
      var r = await fetch(url, init), d = await r.json();
      if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'No se pudo completar la operación.');
      return d;
    } catch (e) { throw new Error(textoPlano(e && e.message)); }
  }

  /* ---------- aviso (confirmaciones y errores) ---------- */
  function avisar(tipo, texto, accion) {
    estado.aviso = texto ? { tipo: tipo, texto: texto, accion: accion || null } : null;
    var caja = vaciar($('ev-aviso'));
    caja.hidden = !texto;
    if (!texto) return;
    caja.className = 'ev-aviso ' + tipo;
    caja.setAttribute('role', tipo === 'error' ? 'alert' : 'status');
    caja.appendChild(h('span', { text: texto }));
    if (accion) caja.appendChild(h('a', { class: 'ev-btn', href: accion.href, text: accion.texto }));
  }

  /* ---------- tarjeta de un evento ---------- */
  function maximo(est) { return Math.max(0, Math.min(est.disponibles_mias || 0, est.disponibles_generales || 0)); }

  function tarjeta(est) {
    var ev = est.evento || {}, gratis = !(Number(ev.precio) > 0), max = maximo(est);
    var cant = Math.min(Math.max(1, estado.cant[ev.id] || 1), Math.max(1, max));
    estado.cant[ev.id] = cant;

    var cab = h('div', { class: 'ev-foto' + (ev.foto ? '' : ' sin') });
    if (ev.foto) cab.appendChild(h('img', { src: '/eventos/foto/' + ev.id + '?v=' + encodeURIComponent(ev.foto_v || ev.fecha_hora || ''), alt: '', loading: 'lazy' }));
    cab.appendChild(h('span', { class: 'ev-chip ' + (gratis ? 'gratis' : 'precio'), text: gratis ? 'Gratuito' : pesos(ev.precio) + ' por persona' }));

    var datos = h('div', { class: 'ev-datos' },
      h('div', { class: 'ev-kick ev-kicker', text: ev.fecha_texto || '' }),
      h('h2', { text: ev.nombre || '' }),
      ev.lugar ? h('p', { class: 'ev-lugar', text: ev.lugar + (ev.direccion ? ' · ' + ev.direccion : '') }) : null,
      ev.url_mapa ? h('a', { class: 'ev-mapa', href: ev.url_mapa, target: '_blank', rel: 'noopener noreferrer', text: 'Cómo llegar' }) : null,
      ev.descripcion ? h('p', { class: 'ev-desc', text: ev.descripcion }) : null);

    var quedan = est.disponibles_generales || 0;
    var estadoLugares = quedan <= 0 ? h('span', { class: 'ev-chip agotado', text: 'Agotado' })
      : h('span', { class: 'ev-chip lugares', text: quedan <= 50 ? 'Quedan ' + N.miles(quedan) + (quedan === 1 ? ' lugar' : ' lugares') : 'Hay lugares' });
    datos.appendChild(h('div', { class: 'ev-fila-chips' }, estadoLugares));

    var cuerpo = h('div', { class: 'ev-cuerpo' }, datos);
    var reservas = (est.reservas || []).filter(function (r) { return r.estado === 'pendiente' || r.estado === 'pagada'; })
      .sort(function (a, b) { return (a.estado === b.estado ? 0 : (a.estado === 'pendiente' ? -1 : 1)) || (b.id - a.id); });
    if (reservas.length) {
      var lista = h('div', { class: 'ev-reservas' });
      reservas.forEach(function (r) { lista.appendChild(filaReserva(est, r)); });
      cuerpo.appendChild(lista);
    }
    cuerpo.appendChild(zonaReserva(est, ev, gratis, max, cant));
    return h('article', { class: 'ev-tarjeta', id: 'ev-' + ev.id, 'aria-label': ev.nombre || 'Evento' }, cab, cuerpo);
  }

  function rechazado(r) { return r.estado === 'pendiente' && (r.mp_estado === 'rejected' || r.mp_estado === 'cancelled'); }

  function filaReserva(est, r) {
    var ev = est.evento || {}, personas = r.cantidad + (r.cantidad === 1 ? ' persona' : ' personas');
    var f = h('div', { class: 'ev-res ' + r.estado, id: 'ev-res-' + r.id });
    if (r.estado === 'pagada') {
      f.appendChild(h('div', { class: 'ev-res-txt' },
        h('b', { text: 'Tenés tu entrada' }),
        h('span', { text: personas + (r.ingresados > 0 ? ' · ingresaron ' + r.ingresados : '') })));
      var enlace = r.url_entrada || ('/eventos/entrada/' + r.id);
      f.appendChild(h('a', { class: 'ev-btn ev-btn-ver', href: enlace, text: 'Ver mi entrada' }));
      if (!r.entrada_habilitada && r.entrada_desde) {
        var hs = Number(r.horas_antes != null ? r.horas_antes : ev.horas_antes) || 0;
        f.appendChild(h('p', { class: 'ev-mute', text: 'El QR de tu entrada se habilita ' + hs + (hs === 1 ? ' hora' : ' horas') + ' antes del evento.' }));
      }
      return f;
    }
    // pendiente
    var cuenta = h('span', { class: 'ev-cuenta' });
    cuenta.dataset.venceMs = String(Date.now() + (Number(r.vence_en) || 0) * 1000 || aMs(r.vence));
    f.appendChild(h('div', { class: 'ev-res-txt' },
      h('b', { text: 'Reserva sin pagar · ' + pesos(r.importe) }), h('span', { text: personas }), cuenta));
    if (rechazado(r)) f.appendChild(h('p', { class: 'ev-error', role: 'alert', text: 'El pago no se aprobó. Podés volver a intentarlo mientras la reserva siga vigente.' }));
    var acc = h('div', { class: 'ev-res-acc' });
    var url = r.init_point || r.url_pago;
    var pagar = h('button', { type: 'button', class: 'ev-btn', text: rechazado(r) ? 'Volver a intentar el pago' : 'Pagar ahora', onclick: function () {
      if (!url) { avisar('error', 'No pudimos abrir el pago. Probá de nuevo en un momento.'); return; }
      location.href = url;
    } });
    if (!url) pagar.disabled = true;
    acc.appendChild(pagar);
    var anular = h('button', { type: 'button', class: 'ev-enlace', text: 'Anular la reserva' });
    anular.addEventListener('click', function () { anularReserva(est, r, anular); });
    acc.appendChild(anular);
    f.appendChild(acc);
    return f;
  }

  function zonaReserva(est, ev, gratis, max, cant) {
    var z = h('div', { class: 'ev-reservar' });
    if (ev.estado === 'finalizado' || ev.pasado) {
      z.appendChild(h('p', { class: 'ev-mute', text: ev.estado === 'finalizado' ? 'Este evento ya terminó.' : 'Este evento ya pasó.' }));
      return z;
    }
    if (max <= 0) {
      var motivo = (est.disponibles_generales || 0) <= 0
        ? 'Se agotaron las entradas. Si alguna reserva sin pagar vence, vuelven a estar disponibles.'
        : 'Ya reservaste el máximo de ' + ev.tope_por_afiliado + (ev.tope_por_afiliado === 1 ? ' entrada' : ' entradas') + ' por afiliado.';
      z.appendChild(h('p', { class: 'ev-mute', text: motivo }));
      return z;
    }
    var apagado = !gratis && est.mp_modo === 'apagado';
    z.appendChild(h('div', { class: 'ev-q', text: '¿Cuántas personas van?' }));
    var num = h('b', { class: 'ev-num', 'aria-live': 'polite', text: String(cant) });
    var total = h('span', { class: 'ev-total' });
    var boton = h('button', { type: 'button', class: 'ev-btn' });
    var menos = h('button', { type: 'button', class: 'ev-mas', 'aria-label': 'Una persona menos', text: '−' });
    var mas = h('button', { type: 'button', class: 'ev-mas', 'aria-label': 'Una persona más', text: '+' });
    function pintar() {
      var c = estado.cant[ev.id];
      num.textContent = String(c);
      total.textContent = gratis ? 'Gratuito' : pesos(Number(ev.precio) * c);
      boton.textContent = gratis ? 'Reservar mis entradas' : 'Reservar y pagar ' + pesos(Number(ev.precio) * c);
      menos.disabled = c <= 1; mas.disabled = c >= max;
    }
    menos.addEventListener('click', function () { estado.cant[ev.id] = Math.max(1, estado.cant[ev.id] - 1); pintar(); });
    mas.addEventListener('click', function () { estado.cant[ev.id] = Math.min(max, estado.cant[ev.id] + 1); pintar(); });
    z.appendChild(h('div', { class: 'ev-paso' }, menos, num, mas));
    z.appendChild(h('div', { class: 'ev-total-fila' }, h('span', { class: 'ev-mute', text: gratis ? 'Valor' : 'Valor de la reserva' }), total));
    if (apagado) {
      boton.disabled = true;
      z.appendChild(h('p', { class: 'ev-error', text: 'El cobro no está disponible todavía. Consultá con el sindicato.' }));
    }
    boton.addEventListener('click', function () { reservar(est, boton); });
    z.appendChild(boton);
    z.appendChild(h('p', { class: 'ev-mute', text: gratis
      ? 'Es gratuito: la reserva queda confirmada al instante.'
      : 'Tenés ' + (ev.minutos_vencimiento || 30) + ' minutos para completar el pago; si no, las entradas vuelven a quedar disponibles.' }));
    pintar();
    return z;
  }

  /* ---------- acciones ---------- */
  async function reservar(est, boton) {
    var ev = est.evento, cant = estado.cant[ev.id] || 1;
    if (ocupado[ev.id]) return;
    ocupado[ev.id] = true; boton.disabled = true; avisar('', '');
    try {
      var d = await pedir(API + '/' + ev.id + '/reservar', { json: { cantidad: cant } });
      if (d.gratuita) {
        await recargarUno(ev.id);
        avisar('ok', 'Reserva confirmada: ' + cant + (cant === 1 ? ' entrada' : ' entradas') + ' para ' + ev.nombre + '.',
               { href: d.url_entrada || ('/eventos/entrada/' + d.reserva_id), texto: 'Ver mi entrada' });
        return;
      }
      if (!d.init_point) throw new Error('No pudimos abrir el pago. Probá de nuevo en un momento.');
      location.href = d.init_point;
    } catch (e) {
      avisar('error', e.message);
      await recargarUno(ev.id);      // el cupo pudo cambiar mientras se decidía
    } finally { ocupado[ev.id] = false; }
  }

  async function anularReserva(est, r, btn) {
    if (!btn.dataset.seguro) {
      btn.dataset.seguro = '1'; btn.textContent = 'Confirmá: anular la reserva';
      setTimeout(function () { if (btn.isConnected) { delete btn.dataset.seguro; btn.textContent = 'Anular la reserva'; } }, 5000);
      return;
    }
    btn.disabled = true;
    try {
      await pedir(API + '/' + est.evento.id + '/reserva/' + r.id + '/anular', { json: {} });
      avisar('ok', 'La reserva se anuló: los lugares volvieron a quedar disponibles.');
    } catch (e) { avisar('error', e.message); }
    await recargarUno(est.evento.id);
  }

  async function recargarUno(id) {
    try {
      var est = await pedir(API + '/' + id);
      for (var i = 0; i < estado.eventos.length; i++) if (estado.eventos[i].evento.id === id) estado.eventos[i] = est;
      dibujar();
    } catch (e) { avisar('error', e.message); }
  }

  /* ---------- al volver del pago: sondear hasta que deje de estar pendiente ---------- */
  function sondear(eventoId, reservaId) {
    if (sondeos[reservaId]) return;
    var desde = Date.now();
    avisar('espera', 'Confirmando el pago… Esto tarda unos segundos. No cierres esta pantalla.');
    sondeos[reservaId] = true;
    (async function ciclo() {
      var fila = null;
      try { fila = await pedir(API + '/' + eventoId + '/reserva/' + reservaId); } catch (_) { /* se reintenta */ }
      if (fila && fila.estado === 'pendiente' && (fila.mp_estado === 'rejected' || fila.mp_estado === 'cancelled')) {
        delete sondeos[reservaId];
        history.replaceState(null, '', location.pathname + location.search);
        await recargarUno(eventoId);
        avisar('error', 'El pago no se aprobó. Podés volver a intentarlo desde la reserva mientras siga vigente.');
        return;
      }
      if (fila && fila.estado !== 'pendiente') {
        delete sondeos[reservaId];
        history.replaceState(null, '', location.pathname + location.search);
        await recargarUno(eventoId);
        if (fila.estado === 'pagada') avisar('ok', 'Pago confirmado. Ya tenés tu entrada.', { href: fila.url_entrada || ('/eventos/entrada/' + reservaId), texto: 'Ver mi entrada' });
        else avisar('error', fila.estado === 'vencida'
          ? 'La reserva venció antes de recibir el pago. Si pagaste, avisale al sindicato; si no, podés reservar de nuevo.'
          : 'La reserva fue anulada. Podés reservar de nuevo cuando quieras.');
        return;
      }
      if (Date.now() - desde >= 120000) {
        delete sondeos[reservaId];
        avisar('', 'Todavía no vemos el pago. Puede demorar unos minutos en acreditarse: cuando llegue, tu entrada aparece acá.');
        return;
      }
      setTimeout(ciclo, 3000);
    })();
  }
  function sondeoDelHash() {
    var m = /^#reserva-(\d+)$/.exec(location.hash);
    if (!m) return;
    var rid = Number(m[1]);
    estado.eventos.forEach(function (est) {
      if ((est.reservas || []).some(function (r) { return r.id === rid && r.estado === 'pendiente'; })) sondear(est.evento.id, rid);
    });
  }

  // Cuenta regresiva de las reservas sin pagar
  setInterval(function () {
    var vencio = false;
    panel.querySelectorAll('.ev-cuenta').forEach(function (n) {
      var ms = Number(n.dataset.venceMs) - Date.now();
      if (isNaN(ms)) { n.textContent = ''; return; }
      if (ms <= 0) { n.textContent = 'La reserva venció'; vencio = true; return; }
      n.textContent = 'Te quedan ' + mmss(ms) + ' para pagar';
    });
    if (vencio && !estado.refrescando) { estado.refrescando = true; cargar().finally(function () { estado.refrescando = false; }); }
  }, 1000);

  /* ---------- carga y dibujo ---------- */
  function dibujar() {
    var raiz = vaciar($('ev-raiz'));
    $('ev-vacio').hidden = estado.eventos.length > 0;
    estado.eventos.forEach(function (est) { raiz.appendChild(tarjeta(est)); });
  }
  async function cargar() {
    $('ev-cargando').hidden = false; $('ev-reintentar').hidden = true;
    try {
      var d = await pedir(API);
      var lista = d.eventos || [];
      estado.eventos = lista;
      dibujar();
      sondeoDelHash();
    } catch (e) {
      avisar('error', e.message);
      // Una afiliación que no está activa no se arregla reintentando: se avisa y nada más.
      $('ev-reintentar').hidden = /no est[aá] activa/i.test(e.message || '');
    }
    $('ev-cargando').hidden = true;
  }
  function iniciar() {
    if (estado.iniciada) return;
    estado.iniciada = true;
    $('ev-reintentar').addEventListener('click', cargar);
    cargar();
  }

  var btn = document.querySelector('.tab-t[data-tp="eventos"]');
  if (btn) btn.addEventListener('click', iniciar);
  if (panel.classList.contains('activo')) iniciar();
})();
