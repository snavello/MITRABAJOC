/* Selector del modelo de ticket (PLAN_EVENTOS.md, E17 a E22).

   Uso:
     var s = TicketSelector.montar(elemento, {
       modelos: [{clave, numero, nombre, foto}, ...],   // ticket_modelos.catalogo()
       modelo: 'gala', conFoto: false, hayFoto: true, fotoUrl: '/fiesta/foto/12',
       logoUrl: '...', logoAlt: 'SUPARA',
       evento: {nombre, fecha_texto, lugar, direccion},
       filigranaTexto: 'SUPARA',
       alCambiar: function (v) { }   // v = {modelo, conFoto}
     });
     s.valor();                       // {modelo, conFoto}
     s.actualizar({ hayFoto: true }); // cualquier clave de las de arriba

   `elemento` es el `[data-ts]` que deja templates/_ticket_selector.html (o un contenedor que lo
   tenga adentro). No hace ningún pedido: las miniaturas son el marcado real de la entrada con
   datos de muestra (clon del <template>) y un QR dibujado acá que NO es un código válido.
   Todo texto que viene de una persona (nombre del evento, lugar, logoAlt) entra con
   textContent o setAttribute, nunca como HTML. */
(function () {
  'use strict';

  var NS = 'http://www.w3.org/2000/svg';
  var ANCHO_MINI = 390;
  var GALA = 'gala';

  function el(tag, clase, texto) {
    var e = document.createElement(tag);
    if (clase) e.className = clase;
    if (texto != null) e.textContent = texto;
    return e;
  }
  function sv(tag, attrs) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) if (Object.prototype.hasOwnProperty.call(attrs, k)) e.setAttribute(k, attrs[k]);
    return e;
  }
  function etiqueta(m) {
    return m.numero ? (m.numero + ' · ' + m.nombre) : m.nombre;
  }

  /* Un QR de muestra: tres esquinas de posición y datos al azar (con semilla fija). No es un
     código válido: a propósito no tiene el formato de un QR real y ningún lector lo toma. */
  function qrMuestra() {
    var n = 25, d = '', seed = 7;
    function rnd() { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; }
    function finder(x0, y0) {
      for (var y = 0; y < 7; y++) for (var x = 0; x < 7; x++) {
        var borde = x === 0 || y === 0 || x === 6 || y === 6;
        var centro = x >= 2 && x <= 4 && y >= 2 && y <= 4;
        if (borde || centro) d += 'M' + (x0 + x) + ' ' + (y0 + y) + 'h1v1h-1z';
      }
    }
    for (var y = 0; y < n; y++) for (var x = 0; x < n; x++) {
      var enFinder = (x < 8 && y < 8) || (x > n - 9 && y < 8) || (x < 8 && y > n - 9);
      if (!enFinder && rnd() > 0.52) d += 'M' + x + ' ' + y + 'h1v1h-1z';
    }
    finder(0, 0); finder(n - 7, 0); finder(0, n - 7);
    var s = sv('svg', { viewBox: '0 0 ' + n + ' ' + n, 'shape-rendering': 'crispEdges', 'aria-hidden': 'true' });
    s.appendChild(sv('path', { d: d, fill: '#121828' }));
    return s;
  }

  /* La filigrana de muestra (solo Gala la pinta): el texto repetido en diagonal. */
  function filigranaMuestra(texto) {
    var t = (texto || '').toString().slice(0, 24) || 'EVENTO';
    var s = sv('svg', { viewBox: '0 0 360 340', preserveAspectRatio: 'xMidYMid slice', 'aria-hidden': 'true' });
    var g = sv('g', { transform: 'rotate(-18 180 170)', fill: 'none', stroke: 'rgba(154,125,62,.5)', 'stroke-width': '.6', 'font-size': '15', 'letter-spacing': '4' });
    for (var y = 0; y < 14; y++) {
      var tx = sv('text', { x: String(-20 + (y % 2) * 40), y: String(y * 28 - 30), 'font-family': 'Georgia, serif' });
      tx.textContent = (t + '   ').repeat(8);
      g.appendChild(tx);
    }
    s.appendChild(g);
    return s;
  }

  function montar(raiz, opciones) {
    var contenedor = raiz.matches && raiz.matches('[data-ts]') ? raiz : raiz.querySelector('[data-ts]');
    if (!contenedor) throw new Error('TicketSelector: falta el elemento [data-ts]');
    var plantilla = contenedor.querySelector('template[data-ts-muestra]');
    var grilla = contenedor.querySelector('[data-ts-grilla]');
    var ayuda = contenedor.querySelector('[data-ts-ayuda]');
    var swFoto = contenedor.querySelectorAll('[data-ts-foto]');
    var modal = contenedor.querySelector('[data-ts-modal]');
    var modalCuerpo = contenedor.querySelector('[data-ts-modal-cuerpo]');
    var modalTitulo = contenedor.querySelector('[data-ts-modal-titulo]');
    var botElegir = contenedor.querySelector('[data-ts-elegir]');
    var logoDefecto = plantilla ? plantilla.getAttribute('data-logo-defecto') : '';

    var op = {
      modelos: [], modelo: GALA, conFoto: false, hayFoto: false, fotoUrl: '', logoUrl: '', logoAlt: '',
      evento: {}, filigranaTexto: '', alCambiar: null
    };
    var enModal = null;      // clave del modelo abierto en grande
    var foco = null;         // lo que tenía el foco antes del modal
    var observadores = [];

    function aplicar(p) {
      for (var k in p) if (Object.prototype.hasOwnProperty.call(p, k) && k in op) op[k] = p[k];
      if (!op.hayFoto) op.conFoto = false;
    }
    aplicar(opciones || {});

    function modeloActual() {
      for (var i = 0; i < op.modelos.length; i++) if (op.modelos[i].clave === op.modelo) return op.modelos[i];
      return op.modelos[0] || { clave: GALA, numero: 0, nombre: 'Gala', foto: true };
    }
    function conFotoEfectiva(m) { return !!(op.conFoto && op.hayFoto && m.foto); }

    /* Arma un ticket de muestra vestido con el modelo `m`: devuelve el contenedor `.ts-mini`, con
       los atributos que lleva el <body> de la página real, el fondo de la página y el ticket. */
    function mini(m, grande) {
      var conFoto = conFotoEfectiva(m);
      var w = el('div', 'ts-mini' + (grande ? ' ts-mini-grande' : ''));
      w.setAttribute('data-ticket', m.clave);
      w.setAttribute('data-foto', conFoto ? 'si' : 'no');
      w.setAttribute('aria-hidden', grande ? 'false' : 'true');

      var fondo = el('div', 'f-fondo');
      if (m.clave === GALA && conFoto && op.fotoUrl) {
        fondo.className = 'f-fondo con-foto';
        fondo.style.setProperty('--f-foto', 'url("' + String(op.fotoUrl).replace(/["\\()\s']/g, function (c) { return '%' + c.charCodeAt(0).toString(16).toUpperCase(); }) + '")');
      }
      fondo.setAttribute('aria-hidden', 'true');
      w.appendChild(fondo);

      var pad = el('div', 'ts-pad');
      var frag = plantilla.content.cloneNode(true);
      var art = frag.querySelector('.te-ticket');
      art.setAttribute('data-foto', conFoto && m.clave !== GALA ? 'si' : 'no');

      // textos del evento, siempre como texto
      var ev = op.evento || {};
      function poner(sel, valor, defecto) {
        var n = frag.querySelector(sel);
        if (n) n.textContent = (valor && String(valor).trim()) ? String(valor) : defecto;
      }
      poner('.te-evento span', ev.nombre, 'Nombre del evento');
      poner('.te-fecha', ev.fecha_texto, 'Fecha y hora');
      poner('.te-lugar', ev.lugar, 'Lugar');
      poner('.te-dir span', ev.direccion, 'Dirección');

      // logo
      var logo = frag.querySelector('.te-logo img');
      var logoT = frag.querySelector('.te-logo-t');
      var logoSrc = op.logoUrl || logoDefecto || '';
      if (logo && logoSrc) {
        logo.setAttribute('src', logoSrc);
        logo.setAttribute('alt', op.logoAlt || 'Logo');
        if (logoT) logoT.hidden = true;
      } else {
        // sin logo: el nombre del sindicato en texto (nunca el logo de otro)
        if (logo) logo.parentNode.removeChild(logo);
        if (logoT) { logoT.hidden = false; logoT.textContent = op.logoAlt || ''; }
      }
      // la foto del evento, solo en los modelos que la llevan dentro del ticket
      if (conFoto && m.clave !== GALA && op.fotoUrl) {
        var cont = el('div', 'te-foto');
        cont.setAttribute('aria-hidden', 'true');
        var img = el('img');
        img.setAttribute('src', op.fotoUrl);
        img.setAttribute('alt', '');
        img.setAttribute('decoding', 'async');
        cont.appendChild(img);
        art.insertBefore(cont, art.querySelector('.te-deco'));
      }
      // QR de muestra y filigrana
      var caja = frag.querySelector('.te-qr');
      if (caja) { caja.textContent = ''; caja.appendChild(qrMuestra()); }
      var fil = frag.querySelector('.te-fondo');
      if (fil) { fil.textContent = ''; fil.appendChild(filigranaMuestra(op.filigranaTexto)); }

      pad.appendChild(frag);
      w.appendChild(pad);
      return w;
    }

    function limpiarObservadores() {
      observadores.forEach(function (o) { o.disconnect(); });
      observadores = [];
    }

    function dibujar() {
      limpiarObservadores();
      grilla.textContent = '';
      var actual = modeloActual().clave;
      op.modelos.forEach(function (m, i) {
        var item = el('div', 'ts-item' + (m.clave === actual ? ' ts-item-sel' : ''));
        var radio = el('button', 'ts-card');
        radio.type = 'button';
        radio.setAttribute('role', 'radio');
        radio.setAttribute('aria-checked', m.clave === actual ? 'true' : 'false');
        radio.setAttribute('data-clave', m.clave);
        radio.tabIndex = m.clave === actual ? 0 : -1;
        radio.setAttribute('aria-label', etiqueta(m) + (conFotoEfectiva(m) ? ', con foto' : ''));

        var marco = el('span', 'ts-marco');
        var t = mini(m, false);
        marco.appendChild(t);
        radio.appendChild(marco);
        radio.appendChild(el('span', 'ts-nombre', etiqueta(m)));
        if (m.clave === actual) radio.appendChild(el('span', 'ts-marca-sel', 'Elegido'));
        item.appendChild(radio);

        var grande = el('button', 'ts-btn ts-btn-sec ts-grande', 'Ver en grande');
        grande.type = 'button';
        grande.setAttribute('data-grande', m.clave);
        grande.setAttribute('aria-label', 'Ver en grande: ' + etiqueta(m));
        item.appendChild(grande);
        grilla.appendChild(item);

        // el alto de la miniatura depende del contenido: se mide y se reserva
        function ajustar() {
          marco.style.height = Math.ceil(t.offsetHeight * (marco.offsetWidth / ANCHO_MINI)) + 'px';
        }
        ajustar();
        if (typeof ResizeObserver === 'function') {
          var ro = new ResizeObserver(ajustar);
          ro.observe(t);
          observadores.push(ro);
        }
      });
      sincronizarFoto();
    }

    function sincronizarFoto() {
      swFoto.forEach(function (b) {
        var quiere = b.getAttribute('data-ts-foto') === 'si';
        var activo = quiere === !!op.conFoto;
        b.setAttribute('aria-pressed', activo ? 'true' : 'false');
        if (quiere && !op.hayFoto) {
          b.setAttribute('aria-disabled', 'true');
          b.setAttribute('aria-describedby', 'ts-ayuda-foto');
          b.classList.add('ts-sw-off');
        } else {
          b.removeAttribute('aria-disabled');
          b.removeAttribute('aria-describedby');
          b.classList.remove('ts-sw-off');
        }
      });
      if (ayuda) {
        ayuda.textContent = op.hayFoto
          ? (op.conFoto ? 'La foto del evento va dentro del ticket, en los modelos que la llevan.' : 'El ticket sale sin la foto del evento.')
          : 'Este evento todavía no tiene foto. Subila en la configuración del evento y vas a poder ver los modelos con ella.';
      }
    }

    function avisar() {
      if (typeof op.alCambiar === 'function') op.alCambiar({ modelo: op.modelo, conFoto: op.conFoto });
    }

    function elegir(clave) {
      var ok = op.modelos.some(function (m) { return m.clave === clave; });
      if (!ok || clave === op.modelo) return;
      var teniaFoco = grilla.contains(document.activeElement);
      op.modelo = clave;
      dibujar();
      if (teniaFoco) {
        var sel = grilla.querySelector('.ts-card[aria-checked="true"]');
        if (sel) sel.focus();
      }
      avisar();
    }

    function ponerFoto(si) {
      if (si && !op.hayFoto) return;
      if (op.conFoto === si) return;
      op.conFoto = si;
      dibujar();
      if (enModal) abrirGrande(enModal);
      avisar();
    }

    // ---- ver en grande ----
    function abrirGrande(clave) {
      var m = op.modelos.filter(function (x) { return x.clave === clave; })[0];
      if (!m) return;
      if (!enModal) foco = document.activeElement;
      enModal = clave;
      modalTitulo.textContent = etiqueta(m);
      modalCuerpo.textContent = '';
      modalCuerpo.appendChild(mini(m, true));
      modal.hidden = false;
      botElegir.disabled = clave === op.modelo;
      botElegir.textContent = clave === op.modelo ? 'Es el modelo elegido' : 'Elegir este modelo';
      var cerrar = modal.querySelector('.ts-modal-cab [data-ts-cerrar]');
      if (cerrar) cerrar.focus();
    }
    function cerrarGrande() {
      if (!enModal) return;
      enModal = null;
      modal.hidden = true;
      modalCuerpo.textContent = '';
      if (foco && typeof foco.focus === 'function') foco.focus();
      foco = null;
    }

    // ---- eventos ----
    contenedor.addEventListener('click', function (e) {
      var t = e.target;
      if (!t || !t.closest) return;
      var sw = t.closest('[data-ts-foto]');
      if (sw && contenedor.contains(sw)) { ponerFoto(sw.getAttribute('data-ts-foto') === 'si'); return; }
      var gr = t.closest('[data-grande]');
      if (gr && contenedor.contains(gr)) { abrirGrande(gr.getAttribute('data-grande')); return; }
      var card = t.closest('.ts-card');
      if (card && contenedor.contains(card)) { elegir(card.getAttribute('data-clave')); return; }
      if (t.closest('[data-ts-cerrar]') && contenedor.contains(t)) { cerrarGrande(); return; }
      if (t.closest('[data-ts-elegir]') && contenedor.contains(t)) { var c = enModal; cerrarGrande(); if (c) elegir(c); }
    });

    contenedor.addEventListener('keydown', function (e) {
      if (enModal) {
        if (e.key === 'Escape') { e.preventDefault(); cerrarGrande(); return; }
        if (e.key === 'Tab') {
          var focos = modal.querySelectorAll('button:not([disabled])');
          if (!focos.length) return;
          var primero = focos[0], ultimo = focos[focos.length - 1];
          if (e.shiftKey && document.activeElement === primero) { e.preventDefault(); ultimo.focus(); }
          else if (!e.shiftKey && document.activeElement === ultimo) { e.preventDefault(); primero.focus(); }
        }
        return;
      }
      var card = e.target.closest && e.target.closest('.ts-card');
      if (!card) return;
      var cards = Array.prototype.slice.call(grilla.querySelectorAll('.ts-card'));
      var i = cards.indexOf(card), j = -1;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') j = (i + 1) % cards.length;
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') j = (i - 1 + cards.length) % cards.length;
      else if (e.key === 'Home') j = 0;
      else if (e.key === 'End') j = cards.length - 1;
      if (j >= 0) {
        e.preventDefault();
        var clave = cards[j].getAttribute('data-clave');
        elegir(clave);
        var nuevo = grilla.querySelector('.ts-card[data-clave="' + clave + '"]');
        if (nuevo) nuevo.focus();
      }
    });

    dibujar();

    return {
      valor: function () { return { modelo: op.modelo, conFoto: op.conFoto }; },
      actualizar: function (parcial) {
        var cambioModelo = parcial && 'modelo' in parcial && parcial.modelo !== op.modelo;
        aplicar(parcial || {});
        dibujar();
        if (enModal) abrirGrande(enModal);
        return cambioModelo;
      }
    };
  }

  window.TicketSelector = { montar: montar };
})();
