/* Afiliarme — la página de quien se afilia (PLAN_AFILIACION_ONLINE.md, bloque 2).
   Seis pasos, una pantalla cada uno: datos, DNI, selfie, recibo, verificación y
   firma; después la pantalla final. Lo que la persona ya cargó no se pierde al
   volver atrás (los campos siguen en el formulario y las fotos en `foto`).
   Habla con /api/afiliarme/*; el servidor decide todo, esta página solo muestra.
   Todo texto que viene del servidor se dibuja con textContent, nunca como HTML.
   La cámara y la firma están copiadas de templates/afiliacion.html (la
   herramienta de prueba de /entornos), que no se toca. */
(function () {
  'use strict';
  var raiz = document.getElementById('ap-raiz');
  if (!raiz || raiz.dataset.entrada !== 'ok') return;
  var API = '/api/afiliarme';
  var $ = function (id) { return document.getElementById(id); };

  var FASES = { local: 'Controlando tus datos', recibo: 'Leyendo tu recibo', documento: 'Leyendo el DNI',
                vida: 'Prueba de vida', cara: 'Comparando la cara', renaper: 'Consultando RENAPER' };
  var ORDEN_FASES = ['local', 'recibo', 'documento', 'vida', 'cara', 'renaper'];
  var TOPES = { selfie: 5 * 1048576, frente: 10 * 1048576, dorso: 10 * 1048576, recibo: 10 * 1048576 };
  var ARO = 414;                        // 2·PI·66, el perímetro del círculo del SVG
  var PASOS = [
    { clave: 'datos', nombre: 'Tus datos' }, { clave: 'dni', nombre: 'Tu DNI' }, { clave: 'selfie', nombre: 'Tu selfie' },
    { clave: 'recibo', nombre: 'Tu recibo' }, { clave: 'proceso', nombre: 'Verificación' }, { clave: 'firma', nombre: 'Firma' }];

  var cfg = null;                       // lo que dice /estado
  var foto = { frente: null, dorso: null, selfie: null, recibo: null };
  var capturadores = {};
  var mail = { confirmado: false, mail: '', token: '', tokenCodigo: '', cooldown: null };
  var ocupado = false, corrigiendo = false, solicitud = '', cronometro = null;
  var actual = 'datos';
  var enviada = false;                  // la solicitud ya se mandó: recargar muestra la pantalla final
  var CLAVE_ENVIADA = 'afiliarme_enviada';
  var secciones = {};
  [].forEach.call(document.querySelectorAll('[data-paso]'), function (s) { secciones[s.dataset.paso] = s; });
  var form = $('ap-form-datos');

  // ---------------------------------------------------------------- utilidades
  function el(tag, props) {
    var n = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) { n[k] = props[k]; });
    for (var i = 2; i < arguments.length; i++) [].concat(arguments[i]).forEach(function (h) {
      if (h === null || h === undefined || h === false) return;
      n.append(h.nodeType ? h : document.createTextNode(String(h)));
    });
    return n;
  }
  function svg(tag, attrs) {
    var n = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }
  /* replaceChildren con listas anidadas y huecos (null): nunca dibuja «null» ni «[object …]». */
  function poner(caja, hijos) { caja.replaceChildren.apply(caja, [].concat.apply([], hijos).filter(Boolean)); }
  function mostrarError(id, texto) { var e = $(id); e.textContent = texto || ''; e.hidden = !texto; }
  function subir() { window.scrollTo({ top: 0, behavior: 'auto' }); }
  /* Un mensaje debajo del campo (se crea la primera vez). */
  function errorCampo(n, texto) {
    var c = campo(n), caja = c.closest('label') || c.parentNode;
    var e = caja.querySelector('.ap-error-campo');
    if (!texto) { if (e) e.remove(); c.classList.remove('malo'); c.removeAttribute('aria-invalid'); return; }
    if (!e) { e = el('small', { className: 'ap-error-campo', role: 'alert' }); caja.append(e); }
    e.textContent = texto; c.classList.add('malo'); c.setAttribute('aria-invalid', 'true');
  }
  function limpiarErroresCampo() {
    [].forEach.call(form.elements, function (x) { if (x.name) errorCampo(x.name, ''); });
  }

  /* Como pedirJson de /app: un 502 de Render trae HTML y nunca se lee a pelo
     con r.json(). Devuelve el JSON o lanza un Error con `.codigo` y, si el
     servidor lo manda, `.campos`. */
  function pedir(url, opciones) {
    var o = opciones || {};
    o.cache = 'no-store';
    return fetch(url, o).then(function (r) {
      return r.json().then(function (c) { return { r: r, c: c, json: true }; }, function () { return { r: r, c: null, json: false }; });
    }, function () {
      throw new Error('No pudimos comunicarnos con el servidor. Revisá tu conexión y probá de nuevo.');
    }).then(function (x) {
      if (!x.r.ok) {
        var e;
        if (x.json && x.c && typeof x.c.detail === 'string') {
          e = new Error(x.c.detail);
          e.codigo = x.c.codigo || '';
          if (x.c.campos) e.campos = x.c.campos;
        } else {
          e = new Error(x.r.status >= 500 ? 'El servidor no respondió. Probá de nuevo en un minuto.'
            : 'No se pudo completar la operación. Probá de nuevo.');
          e.codigo = 'HTTP ' + x.r.status;
        }
        e.status = x.r.status;
        throw e;
      }
      if (!x.json) { var e2 = new Error('El servidor no respondió. Probá de nuevo en un minuto.'); e2.codigo = 'HTTP ' + x.r.status; throw e2; }
      return x.c;
    });
  }
  function conCodigo(e) { return e.codigo ? e.message + ' (código ' + e.codigo + ')' : e.message; }
  function postJson(url, cuerpo) {
    return pedir(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
  }

  // ---------------------------------------------------------------- cámara
  var mini = document.createElement('canvas');
  function medir(fuente, w, h, anterior) {
    var ancho = 160, alto = Math.max(8, Math.round(ancho * h / w));
    mini.width = ancho; mini.height = alto;
    var ctx = mini.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(fuente, 0, 0, ancho, alto);
    var d = ctx.getImageData(0, 0, ancho, alto).data;
    var n = ancho * alto, g = new Float32Array(n), suma = 0, i, x, y;
    for (i = 0; i < n; i++) { g[i] = 0.299 * d[4 * i] + 0.587 * d[4 * i + 1] + 0.114 * d[4 * i + 2]; suma += g[i]; }
    var s = 0, s2 = 0, c = 0;
    for (y = 1; y < alto - 1; y++) for (x = 1; x < ancho - 1; x++) {
      var p = y * ancho + x, lap = 4 * g[p] - g[p - 1] - g[p + 1] - g[p - ancho] - g[p + ancho];
      s += lap; s2 += lap * lap; c++;
    }
    var mov = 0;
    if (anterior && anterior.length === n) { for (i = 0; i < n; i++) mov += Math.abs(g[i] - anterior[i]); mov /= n; }
    return { media: suma / n, nitidez: s2 / c - (s / c) * (s / c), mov: mov, g: g };
  }
  function consejo(m, modo) {
    if (m.media < 60) return { texto: 'Falta luz: buscá un lugar más iluminado.', ok: false };
    if (m.media > 215) return { texto: 'Hay demasiado brillo: evitá la luz directa o los reflejos.', ok: false };
    if (m.mov > 14) return { texto: 'Mantené el celular quieto.', ok: false };
    if (m.nitidez < 18) return { texto: modo === 'selfie' ? 'Se ve borrosa: acercate un poco y esperá a que enfoque.' : 'Se ve borroso: acercalo un poco y esperá a que enfoque.', ok: false };
    return { texto: 'Se ve bien: podés capturar.', ok: true };
  }
  function capturador(clave, modo, permitePdf) {
    var cont = document.querySelector('[data-captura="' + clave + '"]');
    var visor = el('div', { className: 'ap-visor ' + modo });
    var video = el('video', { playsInline: true, muted: true, autoplay: true });
    video.hidden = true;
    var imagen = el('img', { className: 'foto', alt: '' });
    imagen.hidden = true;
    var vacio = el('div', { className: 'vacio-visor', textContent: modo === 'selfie' ? 'Abrí la cámara para sacarte la selfie.'
      : 'Abrí la cámara para fotografiar' + (modo === 'recibo' ? ' el recibo' : ' el documento') + (permitePdf ? ', o subí un archivo.' : '.') });
    var guia = svg('svg', { 'class': 'guia', viewBox: '0 0 100 100', preserveAspectRatio: 'none' });
    guia.style.display = 'none';
    if (modo === 'selfie') {
      guia.setAttribute('viewBox', '0 0 300 400');
      guia.append(svg('path', { d: 'M0 0H300V400H0Z M150 40 C 215 40 250 100 250 175 C 250 255 205 325 150 325 C 95 325 50 255 50 175 C 50 100 85 40 150 40Z', fill: 'rgba(5,9,15,.55)', 'fill-rule': 'evenodd' }),
        svg('ellipse', { cx: 150, cy: 182, rx: 100, ry: 143, fill: 'none', stroke: 'rgba(255,255,255,.85)', 'stroke-width': 2.5, 'stroke-dasharray': '8 6' }));
    } else if (modo === 'recibo') {
      guia.setAttribute('viewBox', '0 0 300 400');
      guia.append(svg('path', { d: 'M0 0H300V400H0Z M28 18H272V382H28Z', fill: 'rgba(5,9,15,.5)', 'fill-rule': 'evenodd' }),
        svg('rect', { x: 28, y: 18, width: 244, height: 364, rx: 6, fill: 'none', stroke: 'rgba(255,255,255,.85)', 'stroke-width': 2.5, 'stroke-dasharray': '10 7' }));
    } else {
      guia.setAttribute('viewBox', '0 0 400 300');
      var w = 340, h = Math.round(w / 1.586), x = (400 - w) / 2, y = (300 - h) / 2 - 8;
      guia.append(svg('path', { d: 'M0 0H400V300H0Z M' + (x + 14) + ' ' + y + 'H' + (x + w - 14) + 'Q' + (x + w) + ' ' + y + ' ' + (x + w) + ' ' + (y + 14) +
        'V' + (y + h - 14) + 'Q' + (x + w) + ' ' + (y + h) + ' ' + (x + w - 14) + ' ' + (y + h) + 'H' + (x + 14) + 'Q' + x + ' ' + (y + h) + ' ' + x + ' ' + (y + h - 14) +
        'V' + (y + 14) + 'Q' + x + ' ' + y + ' ' + (x + 14) + ' ' + y + 'Z', fill: 'rgba(5,9,15,.5)', 'fill-rule': 'evenodd' }),
        svg('rect', { x: x, y: y, width: w, height: h, rx: 14, fill: 'none', stroke: 'rgba(255,255,255,.85)', 'stroke-width': 2.5, 'stroke-dasharray': '10 7' }));
    }
    var pista = el('div', { className: 'pista' });
    pista.hidden = true;
    visor.append(vacio, video, imagen, guia, pista);

    var bCamara = el('button', { type: 'button', className: 'ap-btn fuerte', textContent: 'Abrir la cámara' });
    var bCapturar = el('button', { type: 'button', className: 'ap-btn captura', textContent: 'Sacar la foto' });
    var bRepetir = el('button', { type: 'button', className: 'ap-btn suave', textContent: 'Sacarla de nuevo' });
    var archivo = el('input', { type: 'file', accept: permitePdf ? 'image/*,application/pdf' : 'image/*' });
    archivo.hidden = true;
    var bArchivo = el('button', { type: 'button', className: 'ap-btn suave', textContent: permitePdf ? 'Subir un archivo' : 'No tengo cámara: subir una foto' });
    var nota = el('span', { className: 'ap-nota-archivo' });
    cont.append(visor, el('div', { className: 'ap-cap-acc' }, bCamara, bCapturar, bRepetir, bArchivo, nota, archivo));

    var flujo = null, cinta = null, previo = null;
    function vista(estado) {            // inicio | camara | listo
      video.hidden = estado !== 'camara'; imagen.hidden = estado !== 'listo'; vacio.hidden = estado !== 'inicio';
      guia.style.display = estado === 'camara' ? '' : 'none'; pista.hidden = estado === 'inicio';
      bCamara.hidden = estado !== 'inicio'; bCapturar.hidden = estado !== 'camara';
      bRepetir.hidden = estado !== 'listo'; bArchivo.hidden = estado === 'listo';
    }
    function apagar() {
      if (cinta) { clearInterval(cinta); cinta = null; }
      if (flujo) { flujo.getTracks().forEach(function (t) { t.stop(); }); flujo = null; }
      video.srcObject = null; previo = null;
    }
    function soltar() { if (foto[clave] && foto[clave].url) URL.revokeObjectURL(foto[clave].url); foto[clave] = null; }
    function listo(f, aviso) {
      soltar(); foto[clave] = f; vista('listo');
      if (f.pdf) { imagen.removeAttribute('src'); imagen.hidden = true; vacio.hidden = false; vacio.textContent = 'Archivo PDF: ' + f.nombre; }
      else { imagen.src = f.url; vacio.hidden = true; }
      pista.className = 'pista ' + (aviso && !aviso.ok ? 'atencion' : 'ok');
      pista.textContent = aviso ? aviso.texto : 'Lista.';
      nota.textContent = '';
      actualizarNavegacion();
    }
    function abrir() {
      nota.textContent = '';
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        nota.textContent = 'Este navegador no deja usar la cámara. Subí un archivo.'; return;
      }
      navigator.mediaDevices.getUserMedia({ audio: false, video: modo === 'selfie'
        ? { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 960 } }
        : { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } } }).then(function (f) {
        flujo = f; video.srcObject = f;
        var p = video.play(); if (p && p.catch) p.catch(function () {});
        vista('camara');
        bCapturar.disabled = true;      // un fotograma negro no sirve: se habilita con la primera imagen real
        pista.className = 'pista'; pista.textContent = 'Buscando la imagen…';
        cinta = setInterval(function () {
          if (!video.videoWidth || video.readyState < 2) return;
          var m = medir(video, video.videoWidth, video.videoHeight, previo);
          previo = m.g;
          if (m.media > 8) bCapturar.disabled = false;
          var c = consejo(m, modo);
          pista.className = 'pista ' + (c.ok ? 'ok' : 'atencion'); pista.textContent = c.texto;
        }, 450);
      }, function (e) {
        nota.textContent = e && e.name === 'NotAllowedError' ? 'No diste permiso para la cámara: habilitalo en el navegador o subí un archivo.'
          : 'No se pudo abrir la cámara. Subí un archivo.';
      });
    }
    function capturar() {
      if (!video.videoWidth) return;
      var w = video.videoWidth, h = video.videoHeight, k = Math.min(1, 1600 / Math.max(w, h));
      var lienzo = document.createElement('canvas');
      lienzo.width = Math.round(w * k); lienzo.height = Math.round(h * k);
      lienzo.getContext('2d').drawImage(video, 0, 0, lienzo.width, lienzo.height);   // sin espejo: se envía como la ve la cámara
      var m = medir(lienzo, lienzo.width, lienzo.height, null);
      if (m.media <= 8) { nota.textContent = 'La imagen salió negra: esperá un segundo y volvé a sacarla.'; bCapturar.disabled = true; return; }
      var c = consejo({ media: m.media, nitidez: m.nitidez, mov: 0 }, modo);
      lienzo.toBlob(function (blob) {
        if (!blob) { nota.textContent = 'No se pudo tomar la foto. Probá de nuevo.'; return; }
        apagar();
        listo({ blob: blob, url: URL.createObjectURL(blob), nombre: clave + '.jpg', pdf: false }, c);
      }, 'image/jpeg', 0.9);
    }
    function repetir() { soltar(); apagar(); vista('inicio'); actualizarNavegacion(); }
    bCamara.addEventListener('click', abrir);
    bCapturar.addEventListener('click', capturar);
    bRepetir.addEventListener('click', repetir);
    bArchivo.addEventListener('click', function () { archivo.click(); });
    archivo.addEventListener('change', function () {
      var f = archivo.files[0]; archivo.value = '';
      if (!f) return;
      var pdf = f.type === 'application/pdf';
      if (pdf && !permitePdf) { nota.textContent = 'La selfie tiene que ser una imagen.'; return; }
      if (!pdf && !/^image\/(jpeg|png|webp)$/.test(f.type)) { nota.textContent = 'Usá una imagen JPG, PNG o WebP' + (permitePdf ? ' o un PDF.' : '.'); return; }
      if (f.size > TOPES[clave]) { nota.textContent = 'El archivo pesa más de ' + (TOPES[clave] / 1048576) + ' MB.'; return; }
      apagar();
      if (pdf) { listo({ blob: f, url: null, nombre: f.name, pdf: true }, { texto: 'PDF cargado.', ok: true }); return; }
      var url = URL.createObjectURL(f), prueba = new Image();
      prueba.onload = function () {
        var m = medir(prueba, prueba.naturalWidth, prueba.naturalHeight, null);
        listo({ blob: f, url: url, nombre: f.name, pdf: false }, consejo({ media: m.media, nitidez: m.nitidez, mov: 0 }, modo));
      };
      prueba.onerror = function () { URL.revokeObjectURL(url); nota.textContent = 'No se pudo leer la imagen.'; };
      prueba.src = url;
    });
    vista('inicio');
    return { apagar: apagar, repetir: repetir };
  }

  // ---------------------------------------------------------------- navegación
  function cuilValido(t) {
    if (window.CuitMT && window.CuitMT.esValido) return window.CuitMT.esValido(t, 'persona');
    var d = String(t || '').replace(/\D/g, '');
    return d.length === 11;
  }
  function campo(n) { return form.elements[n]; }
  var DOS_FECHA = /^(\d{4})-(\d{2})-(\d{2})$/;
  function hoyLocal() {
    var d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  /* Lo obvio, en el navegador y apenas se sale del campo; el servidor decide igual. */
  function errorLocal(n) {
    var v = campo(n).value.trim();
    if (!v) return '';
    if (n === 'dni') { var d = v.replace(/\D/g, ''); return d.length >= 7 && d.length <= 8 ? '' : 'El DNI tiene 7 u 8 números.'; }
    if (n === 'mail') return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v) ? '' : 'El mail no parece válido: revisalo.';
    if (n === 'nacimiento') {
      if (!DOS_FECHA.test(v)) return 'Elegí tu fecha de nacimiento en el calendario.';
      if (v > hoyLocal()) return 'La fecha de nacimiento no puede ser futura: revisala.';
      if (v < '1900-01-01') return 'Revisá la fecha de nacimiento.';
    }
    return '';
  }
  function datosCompletos() {
    return ['cuil', 'nombre', 'apellido', 'dni', 'genero', 'nacimiento', 'mail', 'provincia', 'localidad']
      .every(function (n) { return campo(n).value.trim(); });
  }
  function mailAlDia() { return !cfg.canal_mail || (mail.confirmado && mail.mail === campo('mail').value.trim().toLowerCase()); }
  function puedeAvanzar() {
    if (actual === 'dni') return !!foto.frente;
    if (actual === 'selfie') return !!foto.selfie;
    if (actual === 'recibo') return !!foto.recibo;
    return true;
  }
  function actualizarNavegacion() {
    var bA = $('ap-atras'), bS = $('ap-siguiente');
    bA.hidden = actual === 'datos';
    bS.disabled = !puedeAvanzar();
    var listas = foto.frente && foto.selfie && foto.recibo;
    bS.textContent = actual === 'recibo' ? 'Verificar →'
      : actual === 'datos' && corrigiendo && listas ? 'Volver a verificar →' : 'Siguiente →';
  }
  /* Cada paso entra al historial: Atrás del navegador vuelve al paso anterior en vez
     de sacar a la persona de la página. */
  function mostrar(clave, desdeHistorial) {
    actual = clave;
    if (!desdeHistorial && !(history.state && history.state.ap === clave)) {
      try { history.pushState({ ap: clave }, ''); } catch (e) { /* sin historial: no pasa nada */ }
    }
    Object.keys(secciones).forEach(function (k) { secciones[k].hidden = k !== clave; });
    var i = PASOS.map(function (p) { return p.clave; }).indexOf(clave);
    var enPasos = ['datos', 'dni', 'selfie', 'recibo'].indexOf(clave) >= 0;
    $('ap-nav').hidden = !enPasos;
    $('ap-progreso').hidden = i < 0;
    if (i >= 0) {
      $('ap-prog-paso').textContent = 'Paso ' + (i + 1) + ' de ' + PASOS.length;
      $('ap-prog-nombre').textContent = PASOS[i].nombre;
      $('ap-prog-i').style.width = Math.round((i + 1) * 100 / PASOS.length) + '%';
      var b = $('ap-prog-barra'); b.setAttribute('aria-valuenow', String(i + 1));
    }
    if (enPasos) actualizarNavegacion();
    subir();
  }
  function ir(clave) {
    if (ocupado) return;
    Object.keys(capturadores).forEach(function (k) { capturadores[k].apagar(); });
    mostrar(clave);
  }
  function marcarCampos(campos) {
    var primero = null;
    Object.keys(campos).forEach(function (n) {
      if (campo(n)) { errorCampo(n, campos[n]); primero = primero || campo(n); }
    });
    if (primero) primero.focus();
  }
  function siguiente() {
    if (actual === 'datos') {
      mostrarError('ap-error-datos', ''); limpiarErroresCampo();
      var faltan = ['cuil', 'nombre', 'apellido', 'dni', 'genero', 'nacimiento', 'mail', 'provincia', 'localidad']
        .filter(function (n) { return !campo(n).value.trim(); });
      if (faltan.length) {
        faltan.forEach(function (n) { campo(n).classList.add('malo'); });
        mostrarError('ap-error-datos', 'Completá todos los datos obligatorios para seguir.'); campo(faltan[0]).focus(); return;
      }
      if (!cuilValido(campo('cuil').value)) {
        campo('cuil').classList.add('malo'); mostrarError('ap-error-datos', 'El CUIL no es válido: revisá los 11 números.'); campo('cuil').focus(); return;
      }
      var locales = {};
      ['dni', 'mail', 'nacimiento'].forEach(function (n) { var m = errorLocal(n); if (m) locales[n] = m; });
      if (Object.keys(locales).length) { marcarCampos(locales); return; }
      if (!mailAlDia()) {
        mostrarError('ap-mail-error', 'Confirmá tu mail con el código que te mandamos para seguir.'); campo('mail').focus(); return;
      }
      // El servidor mira lo mismo que mirará al verificar (y si ya estás afiliado) sin gastar nada.
      var bS = $('ap-siguiente'); bS.disabled = true;
      var cuerpo = {};
      ['cuil', 'dni', 'nombre', 'apellido', 'nacimiento', 'genero', 'mail', 'telefono', 'provincia', 'localidad']
        .forEach(function (n) { cuerpo[n] = campo(n).value.trim(); });
      cuerpo.mail_token = mail.token || '';
      postJson(API + '/datos', cuerpo).then(function () {
        bS.disabled = false;
        if (corrigiendo && foto.frente && foto.selfie && foto.recibo) { verificar(); return; }
        ir('dni');
      }).catch(function (e) {
        bS.disabled = false;
        if (e.campos) { marcarCampos(e.campos); return; }
        if (e.codigo === 'E-AFIL-13') { mostrarError('ap-mail-error', e.message); campo('mail').focus(); return; }
        mostrarError('ap-error-datos', conCodigo(e));
      });
      return;
    }
    if (actual === 'dni') { ir('selfie'); return; }
    if (actual === 'selfie') { ir('recibo'); return; }
    if (actual === 'recibo') { verificar(); }
  }
  var DE_PASOS = ['datos', 'dni', 'selfie', 'recibo'];
  window.addEventListener('popstate', function (ev) {
    var destino = ev.state && ev.state.ap;
    if (!destino) return;
    // Mientras se verifica o después de enviar, Atrás no mueve nada: se vuelve a poner el paso actual.
    if (ocupado || enviada || actual === 'fin') { try { history.pushState({ ap: actual }, ''); } catch (e) {} return; }
    if (destino === 'proceso' && !$('ap-proceso').children.length) destino = 'recibo';
    if (destino === 'firma' && !solicitud) destino = 'recibo';
    if (destino === 'fin') destino = actual;
    Object.keys(capturadores).forEach(function (k) { capturadores[k].apagar(); });
    mostrar(destino, true);
  });
  window.addEventListener('beforeunload', function (ev) {
    if (enviada) return;
    var hay = foto.frente || foto.dorso || foto.selfie || foto.recibo ||
      [].some.call(form.elements, function (x) { return x.name && x.value && x.tagName !== 'BUTTON'; });
    if (hay) { ev.preventDefault(); ev.returnValue = ''; return ''; }
  });
  function atras() {
    var orden = ['datos', 'dni', 'selfie', 'recibo'], i = orden.indexOf(actual);
    if (i > 0) ir(orden[i - 1]);
  }

  // ---------------------------------------------------------------- el mail
  function resetMail() { mail.confirmado = false; mail.token = ''; mail.tokenCodigo = ''; $('ap-mail-ok').hidden = true; $('ap-mail-codigo').hidden = true; $('ap-mail-enviar').hidden = false; }
  function enviarCodigo() {
    var m = campo('mail').value.trim().toLowerCase();
    mostrarError('ap-mail-error', '');
    if (!m || m.indexOf('@') < 1) { mostrarError('ap-mail-error', 'Escribí tu mail para mandarte el código.'); return; }
    var b = $('ap-mail-enviar'); b.disabled = true;
    postJson(API + '/mail/codigo', { mail: m }).then(function (d) {
      if (!d.canal) { cfg.canal_mail = false; avisoMail(); return; }
      mail.tokenCodigo = d.token; mail.mail = '';
      $('ap-mail-codigo').hidden = false;
      $('ap-mail-pista').textContent = 'Escribí el código de 6 números que mandamos a ' + (d.pista || 'tu mail');
      $('ap-mail-cod').value = ''; $('ap-mail-cod').focus();
      b.textContent = 'Mandar otro código';
      mail.cooldown = setTimeout(function () { b.disabled = false; }, 30000);
    }).catch(function (e) { mostrarError('ap-mail-error', conCodigo(e)); b.disabled = false; });
  }
  function confirmarCodigo() {
    var m = campo('mail').value.trim().toLowerCase(), cod = $('ap-mail-cod').value.replace(/\D/g, '');
    mostrarError('ap-mail-error', '');
    if (cod.length !== 6) { mostrarError('ap-mail-error', 'El código tiene 6 números.'); return; }
    var b = $('ap-mail-confirmar'); b.disabled = true;
    postJson(API + '/mail/confirmar', { token: mail.tokenCodigo, codigo: cod }).then(function (d) {
      mail.confirmado = true; mail.mail = (d.mail || m).toLowerCase(); mail.token = d.mail_token;
      $('ap-mail-codigo').hidden = true; $('ap-mail-enviar').hidden = true; $('ap-mail-ok').hidden = false;
      $('ap-mail-ok').textContent = 'Mail confirmado: ' + mail.mail;
    }).catch(function (e) { mostrarError('ap-mail-error', conCodigo(e)); }).then(function () { b.disabled = false; });
  }
  function avisoMail() {
    $('ap-mail-canal').hidden = !cfg.canal_mail;
    $('ap-mail-sin').hidden = !!cfg.canal_mail;
  }

  // ---------------------------------------------------------------- la espera y el resultado
  function nuevoAro() {
    var anillo = svg('svg', { 'class': 'anillo', viewBox: '0 0 148 148', 'aria-hidden': 'true' });
    anillo.append(svg('circle', { 'class': 'pista-aro', cx: 74, cy: 74, r: 66 }), svg('circle', { 'class': 'avance', cx: 74, cy: 74, r: 66 }));
    return el('div', { className: 'ap-aro' }, anillo,
      el('div', { className: 'centro' }, el('span', { className: 'n', textContent: '00:00' }), el('span', { className: 'et', textContent: 'Segundos' })));
  }
  function icono(tipo) {
    var s = svg('svg', { 'class': 'icono', viewBox: '0 0 52 52', 'aria-hidden': 'true' });
    if (tipo === 'ok') s.append(svg('path', { d: 'M12 27 L22 37 L40 15' }));
    else if (tipo === 'mal') s.append(svg('path', { d: 'M14 14 L38 38' }), svg('path', { d: 'M38 14 L14 38' }));
    else s.append(svg('path', { d: 'M26 11 L26 29' }), svg('path', { d: 'M26 39 L26 39.4' }));
    return s;
  }
  function pararCronometro() { if (cronometro) { clearInterval(cronometro); cronometro = null; } }
  function mostrarProceso() {
    ocupado = true;
    Object.keys(capturadores).forEach(function (k) { capturadores[k].apagar(); });
    mostrar('proceso');
    var caja = $('ap-proceso'), aro = nuevoAro();
    var fases = el('div', { className: 'ap-fases' }, ORDEN_FASES.map(function (c, i) {
      return el('div', { className: 'ap-fase' + (i === 0 ? ' activa' : '') }, el('span', { className: 'pt' }), el('span', { textContent: FASES[c] }));
    }));
    caja.replaceChildren(aro, el('h2', { textContent: 'Verificando…' }), el('p', { className: 'sub', textContent: 'Puede tardar unos segundos. No cierres esta pantalla.' }), fases);
    var n = aro.querySelector('.n'), avance = aro.querySelector('.avance'), s = 0;
    function mmss(v) { return String(Math.floor(v / 60)).padStart(2, '0') + ':' + String(v % 60).padStart(2, '0'); }
    pararCronometro();
    function tic() {
      n.textContent = mmss(s);
      avance.style.strokeDashoffset = ARO - ARO * ((s % 45) / 45);
      var fase = Math.min(ORDEN_FASES.length - 1, Math.floor(s / 2));
      [].forEach.call(fases.querySelectorAll('.ap-fase'), function (e, i) { e.classList.toggle('activa', i === fase); e.classList.toggle('hecha', i < fase); });
      s++;
    }
    tic(); cronometro = setInterval(tic, 1000);
  }
  function boton(texto, clase, accion) {
    var b = el('button', { type: 'button', className: 'ap-btn ' + clase, textContent: texto });
    b.addEventListener('click', accion);
    return b;
  }
  function volverADatos() { ocupado = false; corrigiendo = true; mostrar('datos'); }
  function empezarDeCero() {
    ocupado = false; corrigiendo = false; solicitud = '';
    Object.keys(capturadores).forEach(function (k) { capturadores[k].repetir(); });
    form.reset(); resetMail(); mail.mail = '';
    mostrar('datos');
  }
  function detalleChequeos(fases) {
    var cuerpo = el('details', { className: 'ap-detalle' }, el('summary', { textContent: 'Ver el detalle de cada control' }));
    var hay = false;
    fases.forEach(function (f) {
      if (!f.chequeos || !f.chequeos.length) return;
      hay = true;
      cuerpo.append(el('h4', { textContent: FASES[f.clave] || f.clave }));
      var ul = el('ul');
      f.chequeos.forEach(function (k) { ul.append(el('li', { className: k.ok === true ? 'ok' : k.ok === false ? 'mal' : 'nd', textContent: k.detalle })); });
      cuerpo.append(ul);
    });
    return hay ? cuerpo : null;
  }
  function finalizar(r) {
    pararCronometro(); ocupado = false;
    var clase = r.resultado === 'aprobable' ? 'ok' : (r.resultado === 'rechazar' || r.resultado === 'error') ? 'mal' : 'rev';
    var caja = $('ap-proceso'), aro = nuevoAro();
    aro.className = 'ap-aro ' + clase;
    aro.querySelector('.centro').replaceChildren(icono(clase));
    var titulo = r.resultado === 'aprobable' ? 'Todo en orden'
      : r.resultado === 'revisar' ? 'Una persona lo va a mirar'
      : r.resultado === 'error' ? 'No pudimos leer el recibo' : 'No pudimos verificarte';
    var texto = r.resultado === 'aprobable' ? 'Tu identidad y tu recibo están en regla. Falta tu firma.'
      : r.resultado === 'revisar' ? 'Algo no se pudo decidir solo. Podés firmar igual: una persona del sindicato lo va a revisar.'
      : r.resultado === 'error' ? ((r.motivos && r.motivos[0]) || 'Probá con otra foto del recibo o con el PDF original.')
      : (r.mensaje || 'No pudimos verificar tu identidad con lo que enviaste, así que no podemos seguir.');
    var lista = el('div', { className: 'ap-fases' }, (r.fases || []).map(function (f) {
      var simbolo = f.estado === 'aprobado' ? '✓' : (f.estado === 'rechazado' || f.estado === 'error') ? '✗' : f.estado === 'revisar' ? '!' : '–';
      return el('div', { className: 'ap-fase' + (f.estado === 'sin_correr' ? '' : ' hecha') },
        el('span', { className: 'pt' }), el('span', { textContent: FASES[f.clave] || f.clave }),
        el('span', { className: 'marca ' + f.estado, textContent: simbolo }));
    }));
    var extra = [];
    if ((r.resultado === 'rechazar' || r.resultado === 'revisar') && r.motivos && r.motivos.length) {
      extra.push(el('p', { className: 'sub', textContent: r.motivos.join(' ') }));
    }
    var botones = [];
    if (r.puede_firmar) {
      solicitud = r.solicitud; cfg.disclaimer = r.disclaimer || cfg.disclaimer;
      botones.push(boton(r.resultado === 'revisar' ? 'Seguir a la firma' : 'Seguir a la firma →', 'principal', irAFirma));
    }
    botones.push(boton('Corregir mis datos y volver a verificar', r.puede_firmar ? 'suave' : 'principal', volverADatos));
    botones.push(boton('Empezar de cero', 'suave', empezarDeCero));
    var detalle = detalleChequeos(r.fases || []);
    if (detalle && r.resultado === 'rechazar') detalle.open = true;     // si no pasó, se ve por qué
    poner(caja, [aro, el('h2', { className: clase, textContent: titulo }), el('p', { className: 'sub', textContent: texto }), extra, lista,
      detalle, el('div', { className: 'ap-botones' }, botones)]);
    subir();
  }
  function finalizarError(e) {
    pararCronometro(); ocupado = false;
    if (e.campos) {                     // datos mal cargados: se vuelve al formulario con lo marcado
      mostrar('datos'); limpiarErroresCampo();
      marcarCampos(e.campos);
      corrigiendo = true; return;
    }
    var caja = $('ap-proceso'), aro = nuevoAro();
    aro.className = 'ap-aro mal';
    aro.querySelector('.centro').replaceChildren(icono('mal'));
    var botones = [];
    var sinSalida = e.codigo === 'E-AFIL-01' || e.codigo === 'E-AFIL-02' || e.codigo === 'E-AFIL-03' || e.codigo === 'E-AFIL-04' || e.codigo === 'E-AFIL-12';
    if (!sinSalida) botones.push(boton('Probar de nuevo', 'principal', volverADatos));
    poner(caja, [aro, el('h2', { className: 'mal', textContent: 'No se pudo completar' }),
      el('p', { className: 'sub', textContent: e.message }),
      e.codigo ? el('p', { className: 'ap-nota', textContent: 'Código ' + e.codigo }) : null,
      el('div', { className: 'ap-botones' }, botones)]);
    subir();
  }
  function verificar() {
    if (ocupado) return;
    if (!datosCompletos() || !foto.frente || !foto.selfie || !foto.recibo) { mostrar('datos'); return; }
    var fd = new FormData();
    ['cuil', 'dni', 'nombre', 'apellido', 'nacimiento', 'genero', 'mail', 'telefono', 'provincia', 'localidad'].forEach(function (n) { fd.append(n, campo(n).value.trim()); });
    fd.append('mail_token', mail.token || '');
    fd.append('frente', foto.frente.blob, foto.frente.nombre);
    if (foto.dorso) fd.append('dorso', foto.dorso.blob, foto.dorso.nombre);
    fd.append('selfie', foto.selfie.blob, foto.selfie.nombre);
    fd.append('recibo', foto.recibo.blob, foto.recibo.nombre);
    mostrarProceso();
    pedir(API + '/verificar', { method: 'POST', body: fd }).then(finalizar).catch(finalizarError);
  }

  // ---------------------------------------------------------------- la firma
  var pad = $('ap-pad'), ctx = pad.getContext('2d'), dibujando = false, trazos = 0, padAncho = 0;
  function ajustarPad() {
    var r = pad.getBoundingClientRect();
    if (!r.width) return;
    padAncho = Math.round(r.width);
    var k = Math.min(2, window.devicePixelRatio || 1);
    pad.width = Math.round(r.width * k); pad.height = Math.round(r.height * k);
    ctx.setTransform(k, 0, 0, k, 0, 0);
    ctx.lineWidth = 2.6; ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.strokeStyle = '#111';
    trazos = 0; actualizarFirma();
  }
  function punto(ev) { var r = pad.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; }
  function actualizarFirma() { $('ap-confirmar-firma').disabled = !($('ap-acepto').checked && trazos > 0); }
  pad.addEventListener('pointerdown', function (ev) {
    ev.preventDefault(); pad.setPointerCapture(ev.pointerId); dibujando = true;
    var p = punto(ev); ctx.beginPath(); ctx.moveTo(p[0], p[1]); ctx.lineTo(p[0] + 0.01, p[1] + 0.01); ctx.stroke(); trazos++;
    mostrarError('ap-error-firma', ''); actualizarFirma();
  });
  pad.addEventListener('pointermove', function (ev) {
    if (!dibujando) return;
    ev.preventDefault(); var p = punto(ev); ctx.lineTo(p[0], p[1]); ctx.stroke();
  });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (t) { pad.addEventListener(t, function () { dibujando = false; }); });
  $('ap-borrar-firma').addEventListener('click', ajustarPad);
  $('ap-acepto').addEventListener('change', actualizarFirma);
  /* En el celular la barra del navegador aparece y desaparece al scrollear y eso dispara
     `resize` sin cambiar el ancho: redibujar entonces borraría la firma que se está haciendo. */
  window.addEventListener('resize', function () {
    if (secciones.firma.hidden) return;
    var ancho = Math.round(pad.getBoundingClientRect().width);
    if (ancho && ancho !== padAncho) ajustarPad();
  });
  function irAFirma() {
    ocupado = false;
    $('ap-disclaimer').textContent = cfg.disclaimer;      // el texto del servidor, completo y como texto
    $('ap-acepto').checked = false;
    mostrar('firma'); ajustarPad();
  }
  $('ap-confirmar-firma').addEventListener('click', function () {
    mostrarError('ap-error-firma', '');
    if (!$('ap-acepto').checked) { mostrarError('ap-error-firma', 'Para enviar la solicitud tenés que marcar «Leí y acepto».'); return; }
    if (!trazos) { mostrarError('ap-error-firma', 'Firmá en el recuadro para continuar.'); return; }
    var b = $('ap-confirmar-firma'); b.disabled = true;
    postJson(API + '/firmar', { solicitud: solicitud, firma: pad.toDataURL('image/png'), acepto: true }).then(final).catch(function (e) {
      mostrarError('ap-error-firma', conCodigo(e));
      if (e.codigo === 'E-AFIL-06') {                      // la verificación venció: hay que repetirla
        $('ap-error-firma').textContent = e.message + ' Volvé a verificar tus datos para seguir.';
        solicitud = ''; corrigiendo = true;
        $('ap-confirmar-firma').disabled = true;
        if (!$('ap-volver-verificar')) { var bv = boton('Volver a verificar', 'principal', volverADatos); bv.id = 'ap-volver-verificar'; $('ap-error-firma').after(bv); }
        return;
      }
      actualizarFirma();
    });
  });
  function final(d) {
    enviada = true;
    try { sessionStorage.setItem(CLAVE_ENVIADA, String(Date.now())); } catch (e) { /* sin almacenamiento: se pierde solo la marca */ }
    mostrar('fin');
    var caja = $('ap-fin'), aro = nuevoAro();
    aro.className = 'ap-aro ok';
    aro.querySelector('.centro').replaceChildren(icono('ok'));
    caja.replaceChildren(aro, el('h2', { className: 'ok', textContent: 'Recibimos tu solicitud' }),
      el('p', { className: 'sub', textContent: d.mensaje || 'Te vamos a avisar por mail cuando el sindicato la acepte.' }),
      el('p', { className: 'sub', textContent: 'Cuando la acepten te mandamos un mail para que elijas tu clave. Ya podés cerrar esta pantalla.' }));
    $('ap-progreso').hidden = true;
    subir();
  }

  // ---------------------------------------------------------------- arranque
  function sugerirLocalidades() {
    var prov = campo('provincia').value, q = campo('localidad').value.trim();
    if (q.length < 2) return;
    pedir(API + '/localidades?provincia=' + encodeURIComponent(prov) + '&q=' + encodeURIComponent(q)).then(function (d) {
      var dl = $('ap-localidades'); dl.replaceChildren();
      (d.localidades || []).forEach(function (l) { dl.append(el('option', { value: l.nombre })); });
    }).catch(function () { /* el autocompletar es una cortesía: se puede escribir a mano */ });
  }
  function iniciar(estado) {
    cfg = estado;
    $('ap-cargando').hidden = true;
    var sind = (estado.sindicato && estado.sindicato.nombre) || 'el sindicato';
    [].forEach.call(document.querySelectorAll('[data-sindicato]'), function (e) { e.textContent = sind; });
    [].forEach.call(document.querySelectorAll('[data-antiguedad]'), function (e) { e.textContent = estado.antiguedad || (estado.meses_recibo + ' meses'); });
    if (!estado.listo) { $('ap-no-listo').hidden = false; return; }
    $('ap-sandbox').hidden = !estado.sandbox;
    avisoMail();
    capturadores.frente = capturador('frente', 'documento', true);
    capturadores.dorso = capturador('dorso', 'documento', true);
    capturadores.selfie = capturador('selfie', 'selfie', false);
    capturadores.recibo = capturador('recibo', 'recibo', true);
    $('ap-asistente').hidden = false;
    $('ap-atras').addEventListener('click', atras);
    $('ap-siguiente').addEventListener('click', siguiente);
    $('ap-mail-enviar').addEventListener('click', enviarCodigo);
    $('ap-mail-confirmar').addEventListener('click', confirmarCodigo);
    form.addEventListener('submit', function (ev) { ev.preventDefault(); });
    form.addEventListener('input', function (ev) {
      if (ev.target.name) errorCampo(ev.target.name, ''); ev.target.classList.remove('malo'); mostrarError('ap-error-datos', '');
      if (ev.target.name === 'mail') {
        if (mail.confirmado && mail.mail !== ev.target.value.trim().toLowerCase()) resetMail();
        mostrarError('ap-mail-error', '');
      }
    });
    ['dni', 'mail', 'nacimiento'].forEach(function (n) {
      campo(n).addEventListener('change', function () { var m = errorLocal(n); if (m) errorCampo(n, m); });
    });
    campo('cuil').addEventListener('blur', function () {      // el DNI sale del medio del CUIL
      var d = campo('cuil').value.replace(/\D/g, '');
      if (d.length === 11 && !campo('dni').value.trim()) campo('dni').value = d.slice(2, 10);
    });
    var espera = null;
    campo('localidad').addEventListener('input', function () { clearTimeout(espera); espera = setTimeout(sugerirLocalidades, 300); });
    window.addEventListener('pagehide', function () { Object.keys(capturadores).forEach(function (k) { capturadores[k].apagar(); }); });
    var marca = 0;
    try { marca = parseInt(sessionStorage.getItem(CLAVE_ENVIADA) || '0', 10) || 0; } catch (e) { marca = 0; }
    try { history.replaceState({ ap: 'datos' }, ''); } catch (e) {}
    if (marca && Date.now() - marca < (estado.pase_minutos || 60) * 60000) {   // ya la envió: no se le muestra el formulario vacío
      final({ mensaje: 'Tu solicitud ya fue enviada. Te vamos a avisar por mail cuando el sindicato la revise.' }); return;
    }
    mostrar('datos', true);
  }
  pedir(API + '/estado').then(iniciar).catch(function (e) {
    $('ap-cargando').hidden = true;
    var sec = $('ap-no-listo');
    sec.querySelector('h1').textContent = e.codigo === 'E-AFIL-01' ? 'Este enlace ya no sirve' : 'No pudimos abrir la afiliación';
    sec.querySelector('p').textContent = e.codigo === 'E-AFIL-01'
      ? 'El enlace venció o tu delegado ya no puede afiliar. Pedile que te muestre un código nuevo y escanealo otra vez.'
      : e.message;
    sec.hidden = false;
  });
})();
