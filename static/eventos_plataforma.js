/* Bloque «MercadoPago de Eventos» de la ficha del sindicato de /plataforma.
   Muestra si hay credenciales (quién y cuándo), deja cargarlas o quitarlas y da la URL del
   webhook del sindicato. Nunca recibe ni dibuja un valor guardado. Los textos entran con
   textContent. */
(function () {
  'use strict';
  var raiz = document.getElementById('evmp');
  if (!raiz) return;
  var $ = function (id) { return document.getElementById(id); };
  var MODOS = {
    real: 'Cobro real: los pagos van a la cuenta de MercadoPago de este sindicato.',
    mock: 'Cobro simulado en este entorno: sirve para probar, no se cobra nada.',
    apagado: 'Cobro apagado en este entorno: solo se pueden publicar eventos gratuitos.'
  };
  var idActual = '';

  async function pedir(url, cuerpo) {
    var init = { credentials: 'same-origin', cache: 'no-store', headers: {} };
    if (cuerpo !== undefined) {
      init.method = 'POST';
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(cuerpo);
    }
    var r;
    try { r = await fetch(url, init); }
    catch (_) { throw new Error('No pudimos comunicarnos con el servidor. Probá de nuevo.'); }
    var d = null, hayJson = true;
    try { d = await r.json(); } catch (_) { hayJson = false; }
    if (!r.ok) {
      var msg = 'El servidor no respondió (código HTTP ' + r.status + ').';
      if (hayJson && d && typeof d.detail === 'string') msg = d.detail;
      else if (hayJson && d && typeof d.mensaje === 'string') msg = d.mensaje;
      var err = new Error(msg);
      err.status = r.status;
      throw err;
    }
    if (!hayJson) throw new Error('El servidor no respondió. Probá de nuevo.');
    return d;
  }

  function error(msg) {
    var e = $('evmp-error');
    e.textContent = msg || '';
    e.hidden = !msg;
    if (msg) aviso('');
  }
  function aviso(msg) {
    var o = $('evmp-ok');
    o.textContent = msg || '';
    o.hidden = !msg;
  }

  function fechaLarga(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(iso || '');
    return m ? m[3] + '/' + m[2] + '/' + m[1] + ' ' + m[4] + ':' + m[5] : (iso || '');
  }

  function pintar(d) {
    $('evmp-modo').textContent = MODOS[d.modo] || MODOS.apagado;
    var est = $('evmp-estado');
    var partes = [];
    if (d.cargadas && d.legibles === false) {
      // Están guardadas pero cifradas con otra clave: para cobrar es como si no estuvieran.
      est.className = 'evmp-estado no';
      partes.push('Hay credenciales guardadas, pero este entorno no las puede leer (cambió la clave de cifrado): el sindicato no puede cobrar entradas. Volvé a cargar las dos.');
      if (d.cargado_por) partes.push('Las había cargado ' + d.cargado_por + (d.cargado_en ? ' el ' + fechaLarga(d.cargado_en) : '') + '.');
    } else if (d.cargadas) {
      est.className = 'evmp-estado si';
      partes.push('Credenciales cargadas.');
      partes.push('Access Token: ' + (d.token ? 'cargado' : 'falta') + '. Secreto del webhook: ' + (d.secreto ? 'cargado' : 'falta') + '.');
      if (d.cargado_por) partes.push('Las cargó ' + d.cargado_por + (d.cargado_en ? ' el ' + fechaLarga(d.cargado_en) : '') + '.');
    } else {
      est.className = 'evmp-estado no';
      partes.push('Todavía no hay credenciales cargadas: el sindicato no puede cobrar entradas.');
      if (d.token || d.secreto) partes.push('Falta ' + (d.token ? 'el secreto del webhook' : 'el Access Token') + '.');
    }
    if (d.cifrado_disponible === false) partes.push('Este entorno no tiene la clave para cifrar credenciales: no se pueden guardar.');
    est.textContent = partes.join(' ');
    $('evmp-quitar').hidden = !(d.token || d.secreto);
  }

  async function consultar() {
    $('evmp-estado').textContent = 'Consultando…';
    $('evmp-estado').className = 'evmp-estado';
    error('');
    $('evmp-campos').hidden = false;
    try { pintar(await pedir('/plataforma/sindicato/' + encodeURIComponent(idActual) + '/mercadopago')); }
    catch (e) {
      if (e.status === 403) {
        // El usuario genérico de transición no puede ni ver ni tocar las credenciales.
        $('evmp-estado').className = 'evmp-estado no';
        $('evmp-estado').textContent = 'Para cargar o quitar las credenciales hay que entrar con un usuario de plataforma con nombre propio.';
        $('evmp-campos').hidden = true;
      } else { $('evmp-estado').textContent = ''; error(e.message); }
    }
  }

  // Se muestra con el módulo «eventos» tildado; con el sindicato aún sin guardar, solo el aviso.
  function refrescar() {
    var chk = document.querySelector('#sind-modulos input[type=checkbox][value="eventos"]');
    var f = document.getElementById('sind-id');
    var conModulo = !!(chk && chk.checked);
    var id = f ? String(f.value || '') : '';
    raiz.hidden = !conModulo;
    if (!conModulo) { idActual = ''; return; }
    $('evmp-nuevo').hidden = !!id;
    $('evmp-cuerpo').hidden = !id;
    $('evmp-token').value = '';
    $('evmp-secreto').value = '';
    if (!id) { idActual = ''; return; }
    if (id !== idActual) {
      idActual = id;
      $('evmp-webhook').value = location.origin + '/api/eventos/mp/webhook/' + encodeURIComponent(id);
    }
    consultar();
  }

  $('evmp-guardar').addEventListener('click', async function () {
    var token = $('evmp-token').value.trim(), secreto = $('evmp-secreto').value.trim();
    aviso('');
    if (!token && !secreto) { error('Cargá el Access Token, el secreto del webhook o los dos.'); return; }
    var b = this; b.disabled = true; error('');
    try {
      var d = await pedir('/plataforma/sindicato/' + encodeURIComponent(idActual) + '/mercadopago',
        { access_token: token, webhook_secret: secreto });
      $('evmp-token').value = ''; $('evmp-secreto').value = '';
      pintar(d);
      aviso('Guardadas.');
    } catch (e) { error(e.message); }
    b.disabled = false;
  });

  $('evmp-quitar').addEventListener('click', async function () {
    if (!window.confirm('Se borran las credenciales de MercadoPago de este sindicato. Sus eventos con precio dejan de poder cobrar. ¿Seguro?')) return;
    var b = this, url = '/plataforma/sindicato/' + encodeURIComponent(idActual) + '/mercadopago';
    b.disabled = true; error('');
    try { pintar(await pedir(url, { quitar: true })); aviso('Credenciales quitadas.'); }
    catch (e) {
      // Hay reservas esperando el pago: sin credenciales no se podría validar. El servidor
      // dice cuántas; quitarlas igual es una segunda decisión, a conciencia.
      if (e.status === 409 && window.confirm(e.message + '\n\n¿Quitar las credenciales de todos modos?')) {
        try { pintar(await pedir(url, { quitar: true, forzar: true })); aviso('Credenciales quitadas.'); }
        catch (e2) { error(e2.message); }
      } else { error(e.message); }
    }
    b.disabled = false;
  });

  $('evmp-copiar').addEventListener('click', async function () {
    var inp = $('evmp-webhook'), b = this;
    try { await navigator.clipboard.writeText(inp.value); }
    catch (_) { inp.select(); document.execCommand('copy'); }
    b.textContent = 'Copiada';
    setTimeout(function () { b.textContent = 'Copiar'; }, 1800);
  });

  var mods = document.getElementById('sind-modulos');
  if (mods) mods.addEventListener('change', refrescar);
  window.EventosMp = { refrescar: refrescar };
  refrescar();
})();
