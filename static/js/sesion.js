async function cargarEstadoUsuarioGlobal() {
  const btn = document.getElementById('userNavBtn');
  if (!btn) return;

  btn.href = '/formulario.html';

  try {
    const res = await fetch('/api/sesion', { cache: 'no-store' });
    if (!res.ok) return;
    const data = await res.json();

    if (data.autenticado && data.foto_perfil) {
      const nombreSeguro = String(data.nombre || 'Mi perfil')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');

      const fotoSegura = String(data.foto_perfil)
        .replace(/&/g, '&amp;')
        .replace(/"/g, '&quot;');

      btn.title = `Perfil de ${nombreSeguro}`;
      btn.innerHTML = `
        <img src="${fotoSegura}" alt="${nombreSeguro}"
             style="width:40px; height:40px; border-radius:50%; object-fit:cover; border:2.5px solid #0B8A42; display:block;">
      `;
    }
  } catch {
    // Mantiene el ícono por defecto si no hay conexión con el servidor
  }
}

document.addEventListener('DOMContentLoaded', cargarEstadoUsuarioGlobal);

window.estadoUsuarioGlobal = { autenticado: false, es_admin: false, usuario: null };

async function cargarEstadoUsuarioGlobal() {
  const btn = document.getElementById('userNavBtn');
  if (!btn) return;
  btn.href = '/formulario.html';

  try {
    const res = await fetch('/api/sesion', { cache: 'no-store' });
    if (!res.ok) return;
    const data = await res.json();

    if (data.autenticado) {
      window.estadoUsuarioGlobal = {
        autenticado: true,
        es_admin: Boolean(data.es_admin),
        usuario: data
      };

      if (data.foto_perfil) {
        const nombreSeguro = String(data.nombre || 'Mi perfil')
          .replace(/&/g, '&amp;')
          .replace(/</g, '&lt;')
          .replace(/>/g, '&gt;')
          .replace(/"/g, '&quot;');
        const fotoSegura = String(data.foto_perfil)
          .replace(/&/g, '&amp;')
          .replace(/"/g, '&quot;');

        btn.title = `${nombreSeguro}${data.es_admin ? ' (Admin)' : ''}`;
        btn.innerHTML = `
          <img src="${fotoSegura}" alt="${nombreSeguro}"
               style="width:40px; height:40px; border-radius:50%; object-fit:cover; border:2.5px solid ${data.es_admin ? '#1565C0' : '#0B8A42'}; display:block;">
        `;
      }
    }
    document.dispatchEvent(new CustomEvent('sesionCargada', { detail: window.estadoUsuarioGlobal }));
  } catch {
    // Mantiene el ícono por defecto si no hay conexión
  }
}

document.addEventListener('DOMContentLoaded', cargarEstadoUsuarioGlobal);

window.estadoUsuarioGlobal = {
  autenticado: false,
  es_admin: false,
  usuario: null
};

function escaparHtml(texto) {
  return String(texto ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

async function cargarEstadoUsuarioGlobal() {
  const btn = document.getElementById('userNavBtn');
  if (btn) {
    btn.href = '/formulario.html';
  }

  try {
    const res = await fetch('/api/sesion', { cache: 'no-store' });
    if (!res.ok) {
      document.dispatchEvent(new CustomEvent('sesionCargada', { detail: window.estadoUsuarioGlobal }));
      return;
    }

    const data = await res.json();

    if (data && data.autenticado) {
      const esAdmin = Boolean(data.es_admin || data.rol === 'admin');
      window.estadoUsuarioGlobal = {
        autenticado: true,
        es_admin: esAdmin,
        usuario: data
      };

      if (btn && data.foto_perfil) {
        const nombreSeguro = escaparHtml(data.nombre || 'Mi perfil');
        const fotoSegura = escaparHtml(data.foto_perfil);
        const colorBorde = esAdmin ? '#1565C0' : '#0B8A42';

        btn.title = `${nombreSeguro}${esAdmin ? ' (Admin)' : ''}`;
        btn.innerHTML = `
          <img
            src="${fotoSegura}"
            alt="${nombreSeguro}"
            style="width:40px; height:40px; border-radius:50%; object-fit:cover; border:2.5px solid ${colorBorde}; display:block;"
          >
        `;
      }
    }
  } catch (err) {
    console.warn('No se pudo consultar /api/sesion:', err);
  }

  document.dispatchEvent(new CustomEvent('sesionCargada', { detail: window.estadoUsuarioGlobal }));
}

document.addEventListener('DOMContentLoaded', cargarEstadoUsuarioGlobal);