/* Afiliaciones — la pestaña de /admin (PLAN_AFILIACION_ONLINE.md, bloque 2).
   Bandeja de solicitudes, detalle con las fotos, aceptar / rechazar / reenviar y,
   para el Super Admin, la configuración. Habla con /admin/afiliaciones/*.
   Todo lo que escribió una persona (nombre, mail, motivo, texto del sindicato)
   se dibuja con textContent: nunca como HTML. Las fotos se abren solo como
   descarga autenticada y cada apertura queda registrada en el servidor. */
(function () {
  'use strict';
  var panel = document.getElementById('panel-afiliaciones');
  if (!panel) return;
  var BASE = '/admin/afiliaciones';
  var ES_SUPER = panel.dataset.super === '1';
  var SINDICATO = panel.dataset.sindicato || 'el sindicato';
  var $ = function (id) { return document.getElementById(id); };
  var est = { estado: 'pendiente', q: '', pagina: 1, paginas: 1, cargada: false, abierta: 0, espera: null, cfgCargada: false, muestra: '' };

  var RESULTADO = { aprobable: 'Todo en orden', revisar: 'Con dudas' };
  var ESTADO = { pendiente: 'Para revisar', aceptada: 'Aceptada', rechazada: 'Rechazada' };
  var FASES = { local: 'Datos declarados', recibo: 'Recibo de sueldo', documento: 'DNI', vida: 'Prueba de vida', cara: 'Comparación de la cara', renaper: 'RENAPER' };
  var IMAGENES = { dni_frente: 'DNI (frente)', dni_dorso: 'DNI (dorso)', selfie: 'Selfie', recibo: 'Recibo de sueldo' };

  function h(tag, props) {
    var e = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      var v = props[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k === 'on') Object.keys(v).forEach(function (ev) { e.addEventListener(ev, v[ev]); });
      else e.setAttribute(k, v === true ? '' : v);
    });
    for (var i = 2; i < arguments.length; i++) [].concat(arguments[i]).forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      e.append(c.nodeType ? c : document.createTextNode(String(c)));
    });
    return e;
  }
  /* append que ignora los huecos (null / false): nunca dibuja «null». */
  function anexar(padre) { for (var i = 1; i < arguments.length; i++) if (arguments[i]) padre.append(arguments[i]); }
  function vaciar(e) { while (e.firstChild) e.removeChild(e.firstChild); return e; }
  function fecha(t) {
    var m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}:\d{2}))?/.exec(t || '');
    return m ? m[3] + '/' + m[2] + '/' + m[1] + (m[4] ? ' ' + m[4] : '') : (t || '—');
  }
  function cuilConGuiones(c) { var d = String(c || '').replace(/\D/g, ''); return d.length === 11 ? d.slice(0, 2) + '-' + d.slice(2, 10) + '-' + d.slice(10) : (c || ''); }

  /* Un 502 de Render trae HTML: nunca se lee a pelo con r.json(). */
  function pedir(url, opciones) {
    return fetch(url, Object.assign({ headers: { 'Accept': 'application/json' }, cache: 'no-store' }, opciones || {})).then(function (r) {
      return r.json().then(function (c) { return { r: r, c: c, json: true }; }, function () { return { r: r, c: null, json: false }; });
    }, function () {
      throw new Error('No pudimos comunicarnos con el servidor. Revisá tu conexión y probá de nuevo.');
    }).then(function (x) {
      if (!x.r.ok || !x.json) {
        var msg = x.json && x.c && typeof x.c.detail === 'string' ? x.c.detail
          : (x.r.status >= 500 ? 'El servidor no respondió. Probá de nuevo en un minuto.' : 'No se pudo completar la operación.');
        var e = new Error(msg);
        e.codigo = (x.json && x.c && x.c.codigo) || ('HTTP ' + x.r.status);
        if (x.json && x.c && x.c.campos) e.campos = x.c.campos;
        e.status = x.r.status;
        throw e;
      }
      return x.c;
    });
  }
  function postJson(url, cuerpo) {
    return pedir(url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' }, body: JSON.stringify(cuerpo || {}) });
  }
  function conCodigo(e) { return e.message + (e.codigo ? ' (código ' + e.codigo + ')' : ''); }
  /* El porcentaje en formato argentino: 1.5 -> «1,5» (el « %» lo pone quien lo muestra). */
  function pctTexto(v) {
    var n = parseFloat(String(v).replace(',', '.'));
    if (!(n > 0)) return '';
    return (Math.round(n * 100) / 100).toString().replace('.', ',');
  }
  function aviso(id, texto) { var e = $(id); e.textContent = texto || ''; e.hidden = !texto; }

  // ---------------------------------------------------------------- bandeja
  function chip(estado, extra) {
    return h('span', { class: 'afa-chip ' + estado, text: ESTADO[estado] || estado });
  }
  function verificacion(r) {
    if (!r) return h('span', { class: 'afa-chip nd', text: '—' });
    return h('span', { class: 'afa-chip res-' + r, text: RESULTADO[r] || r });
  }
  function cargar(pagina) {
    if (pagina) est.pagina = pagina;
    aviso('afa-error', '');
    var qs = '?estado=' + encodeURIComponent(est.estado) + '&q=' + encodeURIComponent(est.q) + '&pagina=' + est.pagina;
    return pedir(BASE + '/lista' + qs).then(function (d) {
      est.cargada = true; est.pagina = d.pagina; est.paginas = d.paginas;
      ['pendiente', 'aceptada', 'rechazada'].forEach(function (k) { $('afa-n-' + k).textContent = String((d.conteos || {})[k] || 0); });
      var cuerpo = vaciar($('afa-filas'));
      (d.filas || []).forEach(function (f) {
        var tr = h('tr', { class: 'afa-fila', tabindex: '0', 'aria-label': 'Abrir la solicitud de ' + f.nombre,
          on: { click: function () { abrir(f.id); }, keydown: function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); abrir(f.id); } } } },
          h('td', { text: f.nombre || '—' }),
          h('td', { class: 'afa-cuil', text: cuilConGuiones(f.cuil) }),
          h('td', { text: fecha(f.enviada || f.creada) }),
          h('td', { text: f.seccional || '—' }),
          h('td', null, verificacion(f.resultado)),
          h('td', null, chip(f.estado)),
          h('td', null, h('button', { type: 'button', class: 'sec mini', text: 'Abrir', 'data-afa-abrir': String(f.id),
            on: { click: function (ev) { ev.stopPropagation(); abrir(f.id); } } })));
        cuerpo.append(tr);
      });
      $('afa-tabla').hidden = !(d.filas || []).length;
      $('afa-vacio').hidden = !!(d.filas || []).length;
      $('afa-pager').hidden = d.paginas <= 1;
      $('afa-pag').textContent = 'Página ' + d.pagina + ' de ' + d.paginas + ' · ' + d.total + ' solicitudes';
      $('afa-ant').disabled = d.pagina <= 1; $('afa-sig').disabled = d.pagina >= d.paginas;
    }).catch(function (e) { aviso('afa-error', conCodigo(e)); });
  }
  [].forEach.call(document.querySelectorAll('#afa-pastillas .afa-pastilla'), function (b) {
    b.addEventListener('click', function () {
      est.estado = b.dataset.estado;
      [].forEach.call(document.querySelectorAll('#afa-pastillas .afa-pastilla'), function (x) { x.classList.toggle('activa', x === b); });
      cargar(1);
    });
  });
  $('afa-q').addEventListener('input', function () {
    clearTimeout(est.espera);
    est.espera = setTimeout(function () { est.q = $('afa-q').value.trim(); cargar(1); }, 300);
  });
  $('afa-ant').addEventListener('click', function () { cargar(est.pagina - 1); });
  $('afa-sig').addEventListener('click', function () { cargar(est.pagina + 1); });

  // ---------------------------------------------------------------- detalle
  function par(k, v) { return h('div', { class: 'afa-par' }, h('dt', { text: k }), h('dd', { text: v === null || v === undefined || v === '' ? '—' : String(v) })); }
  function seccion(titulo, ...hijos) { return h('section', { class: 'afa-sec' }, h('h4', { text: titulo }), hijos); }

  function bloqueFases(fases) {
    var cuerpo = h('div', { class: 'afa-fases' });
    (fases || []).forEach(function (f) {
      var simbolo = f.estado === 'aprobado' ? '✓' : (f.estado === 'rechazado' || f.estado === 'error') ? '✗' : f.estado === 'revisar' ? '!' : '–';
      var li = h('div', { class: 'afa-fase ' + f.estado },
        h('div', { class: 'afa-fase-cab' }, h('span', { class: 'afa-fase-marca', text: simbolo }), h('b', { text: FASES[f.clave] || f.clave }),
          h('span', { class: 'afa-fase-est', text: f.estado === 'sin_correr' ? 'no se corrió' : f.estado })));
      var ul = h('ul', { class: 'afa-chequeos' });
      (f.chequeos || []).forEach(function (k) { ul.append(h('li', { class: k.ok === true ? 'ok' : k.ok === false ? 'mal' : 'nd', text: k.detalle })); });
      if (ul.children.length) li.append(ul);
      cuerpo.append(li);
    });
    return cuerpo;
  }
  function bloqueImagenes(d) {
    if (d.estado !== 'pendiente') {
      return h('p', { class: 'muted', text: 'Las fotos se borran cuando la solicitud se resuelve: esta ya no las tiene.' });
    }
    var cont = h('div', null);
    cont.append(h('p', { class: 'afa-aviso-fotos', role: 'note' },
      'Cada vez que abrís una foto queda registrado quién la abrió y cuándo. Se descargan como archivo: no se muestran en pantalla.'));
    var lista = h('div', { class: 'afa-imgs' });
    (d.imagenes || []).forEach(function (im) {
      lista.append(h('a', { class: 'afa-img-enlace', href: BASE + '/' + d.id + '/imagen/' + encodeURIComponent(im.tipo),
        download: '', rel: 'noopener' }, (IMAGENES[im.tipo] || im.tipo) + ' · ' + Math.max(1, Math.round(im.bytes / 1024)) + ' KB'));
    });
    if (!lista.children.length) lista.append(h('span', { class: 'muted', text: 'No hay fotos disponibles.' }));
    cont.append(lista);
    var vistas = d.vistas || [];
    if (vistas.length) {
      var ul = h('ul', { class: 'afa-vistas' });
      vistas.forEach(function (v) { ul.append(h('li', { text: (v.quien || 'Alguien') + ' abrió «' + (IMAGENES[v.tipo] || v.tipo) + '» el ' + fecha(v.cuando) })); });
      cont.append(h('p', { class: 'afa-sub-mini', text: 'Quién las abrió' }), ul);
    }
    return cont;
  }
  function acciones(d) {
    var caja = h('div', { class: 'afa-acciones' });
    if (d.estado === 'pendiente') {
      var seleccion = $('afa-sec-opciones');
      var opciones = [].slice.call(seleccion.options);
      var elegir;
      if (opciones.length > 1) {
        elegir = h('select', { id: 'afa-aceptar-sec', 'aria-label': 'Seccional de destino' });
        elegir.append(h('option', { value: '', text: 'Elegí la seccional' }));
        opciones.forEach(function (o) { elegir.append(h('option', { value: o.value, text: o.textContent })); });
        if (d.seccional_id) elegir.value = String(d.seccional_id);
      } else if (opciones.length === 1) {
        elegir = h('span', { class: 'afa-fija' }, 'Va a tu seccional: ', h('b', { text: opciones[0].textContent }));
      } else {
        elegir = h('span', { class: 'afa-fija', text: 'Va a la seccional del delegado.' });
      }
      var bAceptar = h('button', { type: 'button', id: 'afa-aceptar', text: 'Aceptar la afiliación' });
      var bRechazar = h('button', { type: 'button', class: 'sec', text: 'Rechazar' });
      bAceptar.addEventListener('click', function () {
        var sec = opciones.length > 1 ? $('afa-aceptar-sec').value : (opciones.length === 1 ? opciones[0].value : '');
        if (opciones.length > 1 && !sec) { aviso('afa-m-error', 'Elegí a qué seccional va la persona.'); return; }
        aviso('afa-m-error', '');
        confirmarAceptar(d, caja, sec);
      });
      bRechazar.addEventListener('click', function () { formRechazo(d, caja); });
      caja.append(h('div', { class: 'afa-dest' }, h('label', null, 'Seccional de destino ', elegir)), h('div', { class: 'afa-botones' }, bAceptar, bRechazar));
    } else if (d.estado === 'aceptada') {
      var bRe = h('button', { type: 'button', class: 'sec', text: 'Reenviar el mail para elegir la clave' });
      bRe.addEventListener('click', function () {
        bRe.disabled = true; aviso('afa-m-error', '');
        postJson(BASE + '/' + d.id + '/reenviar').then(function (r) {
          aviso('afa-m-ok', r.mail_enviado ? 'Mail reenviado.' : 'No pudimos mandar el mail. Probá de nuevo más tarde.');
        }).catch(function (e) { aviso('afa-m-error', conCodigo(e)); }).then(function () { bRe.disabled = false; });
      });
      caja.append(h('div', { class: 'afa-botones' }, bRe),
        h('p', { class: 'muted', text: 'Sirve solo si la persona todavía no eligió su clave; el enlace nuevo reemplaza al anterior.' }));
    }
    return caja;
  }
  /* Aceptar no se deshace (empadrona, manda el mail, borra las fotos): hay un
     segundo paso DENTRO del modal, como el rechazo. */
  function confirmarAceptar(d, caja, sec) {
    vaciar(caja);
    var bSi = h('button', { type: 'button', id: 'afa-aceptar-si', text: 'Sí, aceptar' });
    var bVolver = h('button', { type: 'button', class: 'sec', text: 'Volver',
      on: { click: function () { aviso('afa-m-error', ''); caja.replaceWith(acciones(d)); } } });
    bSi.addEventListener('click', function () {
      bSi.disabled = true; bVolver.disabled = true; aviso('afa-m-error', '');
      postJson(BASE + '/' + d.id + '/aceptar', sec ? { seccional_id: parseInt(sec, 10) } : {}).then(function (r) {
        var a = r.mail_enviado ? 'Afiliación aceptada. Le enviamos el mail a ' + (r.mail || 'su casilla') + ' para que elija su clave.'
          : r.cuenta_existente ? 'Afiliación aceptada. Ya tenía cuenta: entra con su clave de siempre.'
          : 'Afiliación aceptada. No pudimos mandarle el mail (el envío no está disponible o falló): usá «Reenviar el mail» más tarde.';
        resultado(a);
      }).catch(function (e) { aviso('afa-m-error', conCodigo(e)); bSi.disabled = false; bVolver.disabled = false; });
    });
    caja.append(h('div', { class: 'afa-confirma', role: 'alert' },
      h('p', null, h('b', { text: '¿Aceptar esta afiliación? ' }),
        'Se suma al padrón, se le envía el mail para elegir su clave y se borran las fotos. No se puede deshacer.')),
      h('div', { class: 'afa-botones' }, bSi, bVolver));
    bSi.focus();
  }
  function formRechazo(d, caja) {
    vaciar(caja);
    var t = h('textarea', { id: 'afa-motivo', rows: '3', maxlength: '500', placeholder: 'Por qué se rechaza' });
    var b = h('button', { type: 'button', text: 'Confirmar el rechazo' });
    b.addEventListener('click', function () {
      var motivo = t.value.trim();
      if (!motivo) { aviso('afa-m-error', 'Escribí el motivo del rechazo.'); t.focus(); return; }
      b.disabled = true; aviso('afa-m-error', '');
      postJson(BASE + '/' + d.id + '/rechazar', { motivo: motivo }).then(function (r) {
        resultado(r.mail_enviado ? 'Rechazada. Le avisamos a la persona por mail.' : 'Rechazada.');
      }).catch(function (e) { aviso('afa-m-error', conCodigo(e)); b.disabled = false; });
    });
    caja.append(h('label', { class: 'afa-motivo' }, h('span', null, 'Motivo del rechazo ', h('i', { text: '(es interno: la persona no lo ve)' })), t),
      h('div', { class: 'afa-botones' }, b, h('button', { type: 'button', class: 'sec', text: 'Volver', on: { click: function () { vaciar(caja); caja.replaceWith(acciones(d)); } } })));
    t.focus();
  }
  function resultado(texto) {
    aviso('afa-m-ok', texto);
    cargar();
    pedir(BASE + '/' + est.abierta).then(function (d) { dibujar(d); aviso('afa-m-ok', texto); $('afa-m-ok').scrollIntoView({ block: 'nearest' }); }).catch(function () {});
  }
  function dibujar(d) {
    var c = d.datos || {};
    var cuerpo = vaciar($('afa-m-cuerpo'));
    $('afa-m-titulo').textContent = ((c.nombre || '') + ' ' + (c.apellido || '')).trim() || 'Solicitud de afiliación';
    anexar(cuerpo,
      h('div', { class: 'afa-estado' }, chip(d.estado), verificacion(d.resultado),
        d.estado !== 'pendiente' ? h('span', { class: 'muted', text: 'Resuelta el ' + fecha(d.resuelta_en) + (d.resuelta_por ? ' por ' + d.resuelta_por : '') }) : null),
      d.estado === 'rechazada' && d.motivo ? h('p', { class: 'afa-motivo-visto' }, h('b', null, 'Motivo: '), d.motivo) : null,
      h('div', { class: 'afa-msg msg err', id: 'afa-m-error', role: 'alert', hidden: true }),
      h('div', { class: 'afa-msg msg ok', id: 'afa-m-ok', role: 'status', hidden: true }),
      seccion('Lo que declaró', h('dl', { class: 'afa-datos' },
        par('CUIL', cuilConGuiones(c.cuil)), par('DNI', c.dni), par('Nacimiento', fecha(c.nacimiento)), par('Género', c.genero),
        par('Mail', c.mail + (c.mail_confirmado ? ' (confirmado)' : ' (sin confirmar)')), par('Teléfono', c.telefono),
        par('Provincia', c.provincia), par('Localidad', c.localidad), par('Seccional', d.seccional || 'Sin asignar'))),
      seccion('Quién la inició', h('dl', { class: 'afa-datos' },
        par('Delegado', (d.delegado && d.delegado.nombre) || '—'), par('CUIL del delegado', cuilConGuiones(d.delegado && d.delegado.cuil)),
        par('Delegado activo', d.delegado_activo ? 'Sí' : 'No (ya no es delegado)'), par('Enviada', fecha(d.enviada || d.creada)))),
      seccion('Qué se verificó', bloqueFases(d.fases),
        d.recibo && (d.recibo.periodo || d.recibo.empleador) ? h('dl', { class: 'afa-datos' }, par('Recibo del período', d.recibo.periodo), par('Empleador', d.recibo.empleador),
          par('CUIT del empleador', d.recibo.cuit_empleador), par('Antigüedad del recibo (meses)', d.recibo.meses)) : null),
      seccion('Fotos', bloqueImagenes(d)),
      seccion('Firma', d.tiene_firma
        ? h('img', { class: 'afa-firma', alt: 'Firma de la persona', src: BASE + '/' + d.id + '/firma' })
        : h('p', { class: 'muted', text: 'Esta solicitud no tiene firma.' })),
      seccion('Texto que aceptó', h('div', { class: 'afa-texto', text: d.disclaimer_texto || '—' }),
        h('p', { class: 'muted', text: 'Cuota sindical aceptada: ' + (pctTexto(d.cuota_pct) ? pctTexto(d.cuota_pct) + ' %' : '—') })),
      acciones(d));
  }
  /* Foco del modal: al abrir entra al título, Tab no sale mientras está abierto
     y al cerrar vuelve al botón «Abrir» de la fila. */
  var FOCO = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  function abrir(id) {
    est.abierta = id;
    est.disparador = document.activeElement;
    est.disparadorId = id;
    $('afa-overlay').classList.add('abierto');
    var tit = $('afa-m-titulo'); tit.setAttribute('tabindex', '-1');
    vaciar($('afa-m-cuerpo')).append(document.createTextNode('Cargando…'));
    setTimeout(function () { tit.focus(); }, 0);
    pedir(BASE + '/' + id).then(dibujar).catch(function (e) {
      vaciar($('afa-m-cuerpo')).append(h('div', { class: 'afa-msg msg err', role: 'alert', text: conCodigo(e) }));
    });
  }
  function cerrar() {
    var estabaAbierto = $('afa-overlay').classList.contains('abierto');
    $('afa-overlay').classList.remove('abierto');
    var id = est.disparadorId, previo = est.disparador;
    est.abierta = 0;
    if (!estabaAbierto) return;
    var destino = previo && document.body.contains(previo) && previo.offsetParent ? previo
      : (id ? document.querySelector('[data-afa-abrir="' + id + '"]') : null) || $('afa-q');
    if (destino) destino.focus();
  }
  document.addEventListener('keydown', function (ev) {
    var ov = $('afa-overlay');
    if (!ov.classList.contains('abierto')) return;
    if (ev.key === 'Escape') { cerrar(); return; }
    if (ev.key !== 'Tab') return;
    var caja = ov.querySelector('.modal-recibo');
    var items = [].filter.call(caja.querySelectorAll(FOCO), function (e) { return e.offsetParent !== null; });
    if (!items.length) { ev.preventDefault(); return; }
    var primero = items[0], ultimo = items[items.length - 1], activo = document.activeElement;
    if (!caja.contains(activo)) { ev.preventDefault(); primero.focus(); }
    else if (ev.shiftKey && (activo === primero || activo === $('afa-m-titulo'))) { ev.preventDefault(); ultimo.focus(); }
    else if (!ev.shiftKey && activo === ultimo) { ev.preventDefault(); primero.focus(); }
  });

  // ---------------------------------------------------------------- subpestañas
  [].forEach.call(document.querySelectorAll('.afa-subtab'), function (b) {
    b.addEventListener('click', function () {
      [].forEach.call(document.querySelectorAll('.afa-subtab'), function (x) { x.classList.toggle('activa', x === b); });
      [].forEach.call(document.querySelectorAll('.afa-subpanel'), function (p) { p.classList.toggle('activo', p.id === 'afa-sub-' + b.dataset.afsub); });
      if (b.dataset.afsub === 'config') cargarConfig();
    });
  });

  // ---------------------------------------------------------------- configuración
  function previa() {
    var cuota = $('afa-cuota').value, pct = pctTexto(cuota);
    $('afa-cuota-aviso').hidden = !!pct;
    var base = $('afa-texto').value.trim() || est.muestra;
    var largo = $('afa-texto').value.length;
    $('afa-cuenta').textContent = largo + ' de ' + (est.topeTexto || 4000) + ' caracteres' + ($('afa-texto').value.trim() ? '' : ' · vacío: se usa el texto de muestra');
    $('afa-previa').textContent = pct
      ? base.split('{porcentaje}').join(pct).split('{sindicato}').join(SINDICATO)
      : 'Sin una cuota mayor que cero no hay texto que mostrar: los delegados no pueden generar el código.';
  }
  function cargarConfig() {
    if (!ES_SUPER || est.cfgCargada) return;
    pedir(BASE + '/configuracion').then(function (d) {
      est.cfgCargada = true; est.muestra = d.muestra || ''; est.topeTexto = d.tope_texto;
      $('afa-cuota').value = d.cuota_pct ? String(d.cuota_pct).replace('.', ',') : '';
      $('afa-meses').value = d.meses_recibo; $('afa-tope').value = d.tope_diario;
      $('afa-texto').value = d.disclaimer || ''; $('afa-texto').maxLength = d.tope_texto || 4000;
      $('afa-didit').hidden = !!d.didit;
      previa();
    }).catch(function (e) { aviso('afa-cfg-error', conCodigo(e)); });
  }
  function limpiarCampos() {
    ['cuota', 'meses', 'tope', 'texto'].forEach(function (k) { aviso('afa-e-' + k, ''); $('afa-' + k).classList.remove('malo'); });
  }
  if (ES_SUPER) {
    ['afa-cuota', 'afa-meses', 'afa-tope', 'afa-texto'].forEach(function (id) { $(id).addEventListener('input', limpiarCampos); });
    ['afa-cuota', 'afa-texto'].forEach(function (id) { $(id).addEventListener('input', previa); });
    // El texto de muestra, con sus marcadores, al campo: para editarlo sin tener que
    // copiarlo de la vista previa, donde la cuota ya está reemplazada por el número.
    // Si ya hay un texto escrito, pide un segundo toque en el mismo botón (sin
    // diálogos del navegador); escribir en el campo cancela.
    var ROTULO_MUESTRA = 'Partir del texto de muestra', muestraArmada = false;
    function desarmarMuestra() { muestraArmada = false; $('afa-usar-muestra').textContent = ROTULO_MUESTRA; }
    $('afa-usar-muestra').addEventListener('click', function () {
      var t = $('afa-texto');
      if (!est.muestra) return;            // todavía no llegó la configuración
      if (t.value.trim() && !muestraArmada) {
        muestraArmada = true; this.textContent = 'Sí, reemplazar mi texto por el de muestra'; return;
      }
      t.value = est.muestra; desarmarMuestra(); limpiarCampos(); previa(); t.focus();
    });
    $('afa-texto').addEventListener('input', desarmarMuestra);
    $('afa-cfg').addEventListener('submit', function (ev) {
      ev.preventDefault();
      aviso('afa-cfg-error', ''); aviso('afa-cfg-ok', ''); limpiarCampos();
      var b = $('afa-guardar'); b.disabled = true;
      postJson(BASE + '/configuracion', { cuota_pct: $('afa-cuota').value.replace(',', '.') || '0', meses_recibo: $('afa-meses').value,
        tope_diario: $('afa-tope').value, disclaimer: $('afa-texto').value }).then(function () {
        aviso('afa-cfg-ok', 'Guardado.');
      }).catch(function (e) {
        if (e.campos) {                   // un mensaje por campo, junto al campo
          var ids = { cuota_pct: 'cuota', meses_recibo: 'meses', tope_diario: 'tope', disclaimer: 'texto' };
          Object.keys(e.campos).forEach(function (k) {
            if (!ids[k]) return;
            aviso('afa-e-' + ids[k], e.campos[k]); $('afa-' + ids[k]).classList.add('malo');
          });
          var primero = Object.keys(e.campos).map(function (k) { return ids[k]; }).filter(Boolean)[0];
          if (primero) $('afa-' + primero).focus();
        } else aviso('afa-cfg-error', conCodigo(e));
      }).then(function () { b.disabled = false; });
    });
  }

  // ---------------------------------------------------------------- arranque
  var btn = document.querySelector('.tab-btn[data-panel="afiliaciones"]');
  function alAbrir() { if (!est.cargada) cargar(1); }
  if (btn) btn.addEventListener('click', alAbrir);
  if (panel.classList.contains('activo')) alAbrir();
  window.addEventListener('hashchange', function () { if (location.hash === '#afiliaciones') setTimeout(alAbrir, 0); });
  window.AfiliacionesAdmin = { cerrar: cerrar, abrir: abrir, cargar: cargar };
})();
