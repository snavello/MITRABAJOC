/* Pestaña «Eventos» del panel del sindicato: la lista y el alta. Cada evento se administra
   en su propia pantalla (/admin/eventos/{id}) y la puerta en /admin/eventos/{id}/puerta.
   Todo texto que viene de una persona entra con textContent, nunca como HTML. */
(function () {
  'use strict';
  var raiz = document.getElementById('panel-eventos');
  if (!raiz) return;
  var $ = function (id) { return document.getElementById(id); };
  var TODO = raiz.dataset.todo === '1';        // permiso `eventos`
  var PUERTA = raiz.dataset.puerta === '1';    // permiso `eventos_puerta`
  var N = window.NumAR || { miles: function (v) { return String(v); } };

  function el(tag, clase, texto) {
    var e = document.createElement(tag);
    if (clase) e.className = clase;
    if (texto != null) e.textContent = texto;
    return e;
  }
  function pesos(n) { return '$ ' + N.miles(Math.round(Number(n || 0))); }
  function fechaCorta(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(iso || '');
    return m ? m[3] + '/' + m[2] + '/' + m[1] + ' ' + m[4] + ':' + m[5] : (iso || '');
  }

  // Un 502/503/504 de Render trae HTML: nunca se le muestra eso a nadie.
  async function pedirJson(url, opc) {
    opc = opc || {};
    var init = { method: opc.json !== undefined ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', headers: {} };
    if (opc.json !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opc.json); }
    var r;
    try { r = await fetch(url, init); }
    catch (_) { throw new Error('No pudimos comunicarnos con el servidor. Revisá tu conexión y probá de nuevo.'); }
    var data = null, hayJson = true;
    try { data = await r.json(); } catch (_) { hayJson = false; }
    if (!r.ok) {
      if (hayJson && data && typeof data.detail === 'string') throw new Error(data.detail);
      throw new Error('El servidor no respondió (código HTTP ' + r.status + '). Probá de nuevo en unos segundos.');
    }
    if (!hayJson) throw new Error('El servidor no respondió. Probá de nuevo en unos segundos.');
    return data;
  }

  var ESTADOS = { borrador: ['Borrador', 'tag-pend'], publicado: ['Publicado', 'tag-si'], finalizado: ['Finalizado', 'tag-neutra'] };
  var COBROS = {
    real: 'Cobro real: los pagos van a la cuenta de MercadoPago del sindicato',
    mock: 'Cobro simulado, para probar: no se cobra nada',
    apagado: 'Cobro apagado: solo se pueden publicar eventos gratuitos'
  };

  function pintarCobro(modo) {
    var t = $('ev-cobro');
    if (!t) return;
    t.hidden = false;
    t.className = 'tag ' + (modo === 'real' ? 'tag-si' : (modo === 'mock' ? 'tag-pend' : 'tag-neutra'));
    t.textContent = COBROS[modo] || COBROS.apagado;
  }

  function filaEvento(e) {
    var tr = document.createElement('tr');
    var c = e.contadores || {};
    var td = el('td');
    td.appendChild(el('b', null, e.nombre || '—'));
    var sub = [];
    sub.push(e.seccional ? 'Seccional ' + e.seccional : 'Toda la sede');
    if (e.acceso === 'padron') sub.push('con legajo y DNI');
    if (!e.propio) sub.push('solo lectura');
    td.appendChild(el('span', 'lst-baja', sub.join(' · ')));
    tr.appendChild(td);
    tr.appendChild(el('td', 'muted lst-nowrap', fechaCorta(e.fecha_hora)));
    var te = el('td'), est = ESTADOS[e.estado] || [e.estado, 'tag-neutra'];
    te.appendChild(el('span', 'tag ' + est[1], est[0]));
    tr.appendChild(te);
    tr.appendChild(el('td', 'lst-nowrap', e.gratuito ? 'Gratuito' : pesos(e.precio)));
    tr.appendChild(el('td', 'muted lst-nowrap', N.miles(c.reservadas || 0) + ' de ' + N.miles(c.tope_general || e.tope_general || 0)));
    var acc = el('td', 'ev-acc');
    if (TODO) {
      var a = el('a', 'ev-btn', 'Administrar');
      a.href = '/admin/eventos/' + encodeURIComponent(e.id);
      acc.appendChild(a);
    }
    if (PUERTA && e.estado !== 'borrador') {
      var p = el('a', 'ev-btn' + (TODO ? ' sec' : ''), 'Abrir la puerta');
      p.href = '/admin/eventos/' + encodeURIComponent(e.id) + '/puerta';
      acc.appendChild(p);
    }
    tr.appendChild(acc);
    return tr;
  }

  var puedeGeneral = false;
  async function cargar() {
    var estado = $('ev-estado-carga');
    try {
      var d = await pedirJson(TODO ? '/admin/eventos/lista' : '/admin/eventos/puerta/lista');
      var lista = d.eventos || [];
      if (!TODO) lista = lista.filter(function (e) { return e.estado !== 'borrador'; });  // la puerta solo abre lo publicado
      puedeGeneral = !!d.puede_general;
      pintarCobro(d.mp_modo || 'apagado');
      var tb = document.querySelector('#ev-tabla tbody');
      tb.textContent = '';
      lista.forEach(function (e) { tb.appendChild(filaEvento(e)); });
      $('ev-tabla').hidden = !lista.length;
      $('ev-vacio').hidden = lista.length > 0;
      estado.hidden = true;
      var sel = $('evn-sec');
      if (sel) {
        while (sel.options.length > 1) sel.remove(1);
        (d.seccionales || []).forEach(function (s) {
          var o = document.createElement('option');
          o.value = String(s.id); o.textContent = s.nombre;
          sel.appendChild(o);
        });
        $('evn-sec-campo').hidden = !(puedeGeneral && (d.seccionales || []).length);
      }
    } catch (e) {
      estado.hidden = false;
      estado.textContent = e.message;
    }
  }

  // ---------- Nuevo evento ----------
  var form = $('ev-nuevo-form');
  if (form) {
    var caja = $('ev-nuevo');
    $('ev-nuevo-abrir').addEventListener('click', function () {
      caja.hidden = false;
      $('evn-nombre').focus();
    });
    $('ev-nuevo-cerrar').addEventListener('click', function () { caja.hidden = true; form.reset(); $('ev-nuevo-msg').hidden = true; });
    form.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      var msg = $('ev-nuevo-msg'), b = $('ev-nuevo-guardar'), d = {};
      msg.hidden = true;
      new FormData(form).forEach(function (v, k) { d[k] = typeof v === 'string' ? v.trim() : v; });
      ['precio', 'tope_general', 'tope_por_afiliado'].forEach(function (k) { d[k] = Number(d[k]); });
      if (!d.seccional_id || !puedeGeneral) delete d.seccional_id;
      b.disabled = true;
      try {
        var r = await pedirJson('/admin/eventos', { json: d });
        location.href = '/admin/eventos/' + encodeURIComponent(r.evento.id);
      } catch (e) {
        msg.textContent = e.message;
        msg.hidden = false;
        b.disabled = false;
      }
    });
  }

  // La lista se pide cada vez que se abre la pestaña (también al entrar con #eventos: el
  // panel hace el clic de la pestaña después de cargar este script).
  var btn = document.querySelector('.tab-btn[data-panel="eventos"]');
  if (btn) btn.addEventListener('click', cargar);
})();
