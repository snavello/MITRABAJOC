/* Afiliar — pestaña de /app solo para delegados (PLAN_AFILIACION_ONLINE.md, A2, A9, A18).
   Muestra el QR que renueva el servidor cada 10 minutos, cuántas verificaciones
   lleva el delegado hoy y las solicitudes que inició (sin CUIL, DNI ni mail).
   Todo texto que viene del servidor se dibuja con textContent. El SVG del QR lo
   arma el servidor (qr.qr_svg) y se lee como XML, no como HTML.
   Se carga al abrir la pestaña por primera vez. */
(function () {
  'use strict';
  var panel = document.getElementById('tp-afiliar');
  if (!panel) return;
  var API = '/api/app/afiliar';
  var MARGEN = 20;                      // renovar 20 s antes del vencimiento real
  var $ = function (id) { return document.getElementById(id); };
  var estado = { iniciada: false, vence: 0, renovando: false, habilitado: false, tic: null };

  var ESTADOS = {
    enviada: { txt: 'Enviada al sindicato', clase: 'enviada' },
    aceptada: { txt: 'Aceptada', clase: 'aceptada' },
    rechazada: { txt: 'No aceptada', clase: 'rechazada' }
  };

  function h(tag, props) {
    var e = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      var v = props[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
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
  function fechaAr(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
    return m ? m[3] + '/' + m[2] + '/' + m[1] : (iso || '');
  }
  function mmss(ms) {
    var t = Math.max(0, Math.round(ms / 1000));
    return Math.floor(t / 60) + ':' + String(t % 60).padStart(2, '0');
  }
  function aLaVista() {
    return document.visibilityState === 'visible' && panel.classList.contains('activo');
  }

  /* Un 502 de Render trae HTML: nunca se lee a pelo con r.json() (como pedirJson de /app). */
  function pedir(url) {
    return fetch(url, { headers: { 'Accept': 'application/json' }, cache: 'no-store' }).then(function (r) {
      return r.json().then(function (cuerpo) { return { r: r, cuerpo: cuerpo, hayJson: true }; },
        function () { return { r: r, cuerpo: null, hayJson: false }; });
    }, function () {
      throw new Error('No pudimos comunicarnos con el servidor. Revisá tu conexión y probá de nuevo en un minuto.');
    }).then(function (x) {
      if (!x.r.ok) {
        if (x.hayJson && x.cuerpo && typeof x.cuerpo.detail === 'string') {
          var e = new Error(x.cuerpo.detail);
          e.codigo = x.cuerpo.codigo || '';
          throw e;
        }
        var err = new Error(x.r.status >= 500 ? 'El servidor no respondió. Probá de nuevo en un minuto.'
          : 'No se pudo completar la operación. Probá de nuevo en un minuto.');
        err.codigo = 'HTTP ' + x.r.status;
        throw err;
      }
      if (!x.hayJson) { var e2 = new Error('El servidor no respondió. Probá de nuevo en un minuto.'); e2.codigo = 'HTTP ' + x.r.status; throw e2; }
      return x.cuerpo;
    });
  }
  function mostrarError(e) {
    var caja = $('af-error');
    vaciar(caja);
    caja.append(h('span', { text: e && e.message ? e.message : 'No se pudo completar la operación.' }));
    if (e && e.codigo) caja.append(h('span', { class: 'af-cod', text: 'Código ' + e.codigo }));
    caja.hidden = false;
  }
  function ocultarError() { $('af-error').hidden = true; }

  /* ---------- el QR ---------- */
  function ponerQr(svgTexto) {
    var caja = $('af-qr');
    var doc = new DOMParser().parseFromString(svgTexto, 'image/svg+xml');
    var svg = doc.documentElement;
    if (!svg || svg.nodeName.toLowerCase() !== 'svg' || doc.getElementsByTagName('parsererror').length) return;
    vaciar(caja);
    caja.append(document.importNode(svg, true));
  }
  function aplicarQr(d) {
    ponerQr(d.qr);
    estado.vence = Date.now() + (d.vence_en || 600) * 1000;
    tic();
  }
  function renovar() {
    if (estado.renovando || !estado.habilitado) return Promise.resolve();
    estado.renovando = true;
    $('af-qr').classList.add('renovando');
    return pedir(API + '/qr').then(function (d) { aplicarQr(d); ocultarError(); })
      .catch(function () { /* sin conexión: el contador sigue y, al llegar a cero, avisa */ })
      .then(function () { estado.renovando = false; $('af-qr').classList.remove('renovando'); });
  }
  function tic() {
    if (!estado.habilitado) return;
    var resta = estado.vence - Date.now();
    var l = $('af-vence');
    var vencido = resta <= 0;
    l.classList.toggle('vencido', vencido);
    l.textContent = vencido ? 'Código vencido: se está renovando' : 'Se renueva en ' + mmss(resta);
    $('af-qr').classList.toggle('vencido', vencido);
    if (resta <= MARGEN * 1000 && aLaVista()) renovar();
  }

  /* ---------- el contador del día ---------- */
  function dibujarHoy(d) {
    var usados = d.usados_hoy || 0, tope = d.tope_diario || 0;
    var restan = Math.max(0, tope - usados);
    $('af-hoy').textContent = usados === 0
      ? 'Hoy todavía no iniciaste ninguna afiliación. Podés hacer hasta ' + tope + ' por día.'
      : 'Hoy llevás ' + usados + (usados === 1 ? ' afiliación' : ' afiliaciones') + ' de las ' + tope + ' que podés hacer por día'
        + (restan === 0 ? '. Llegaste al tope: seguí mañana.' : '. Te quedan ' + restan + '.');
    var barra = $('af-barra');
    barra.setAttribute('aria-valuemax', String(tope || 1));
    barra.setAttribute('aria-valuenow', String(Math.min(usados, tope || 1)));
    barra.classList.toggle('lleno', tope > 0 && usados >= tope);
    $('af-barra-i').style.width = (tope ? Math.min(100, Math.round(usados * 100 / tope)) : 0) + '%';
  }

  /* ---------- la lista de lo que inició ---------- */
  function dibujarLista(filas) {
    var ul = vaciar($('af-lista'));
    $('af-lista-vacia').hidden = filas.length > 0;
    filas.forEach(function (f) {
      var e = ESTADOS[f.estado] || { txt: f.estado || '', clase: 'enviada' };
      ul.append(h('li', { class: 'af-fila' },
        h('span', { class: 'af-fila-txt' },
          h('span', { class: 'af-fila-nom', text: f.nombre || '' }),
          h('span', { class: 'af-fila-fec', text: fechaAr(f.fecha) })),
        h('span', { class: 'af-chip ' + e.clase, text: e.txt })));
    });
  }
  function cargarLista() {
    return pedir(API + '/solicitudes').then(function (d) { dibujarLista(d.solicitudes || []); })
      .catch(function () { /* la lista es secundaria: el QR sigue sirviendo */ });
  }

  /* ---------- el estado ---------- */
  function cargarEstado() {
    return pedir(API + '/estado').then(function (d) {
      ocultarError();
      estado.habilitado = !!d.habilitado;
      dibujarHoy(d);
      $('af-qr-tarjeta').classList.toggle('sin-qr', !d.habilitado);
      $('af-aviso').hidden = !!d.habilitado;
      $('af-qr-nota').hidden = !d.habilitado;
      $('af-vence').hidden = !d.habilitado;
      if (d.habilitado) {
        aplicarQr(d);
      } else {
        vaciar($('af-qr'));
        $('af-aviso').textContent = d.motivo || 'Por ahora no se puede generar el código.';
      }
    });
  }

  function iniciar() {
    if (estado.iniciada) return;
    estado.iniciada = true;
    cargarEstado().then(cargarLista).catch(function (e) {
      vaciar($('af-qr'));
      mostrarError(e);
      estado.iniciada = false;          // el próximo toque a la pestaña vuelve a intentar
    });
    if (estado.tic) return;
    estado.tic = setInterval(tic, 1000);
    // Volver a la app tras un rato: el QR puede haber vencido en segundo plano.
    document.addEventListener('visibilitychange', function () {
      if (!estado.iniciada || !aLaVista()) return;
      if (estado.vence - Date.now() <= MARGEN * 1000) renovar();
      cargarLista();
    });
  }

  var btn = document.querySelector('.tab-t[data-tp="afiliar"]');
  if (btn) btn.addEventListener('click', function () {
    if (estado.iniciada) { cargarLista(); tic(); } else { iniciar(); }
  });
  if (panel.classList.contains('activo')) iniciar();
})();
