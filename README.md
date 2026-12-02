# ARES EDU — versión preparada para Render

Plataforma web Flask con acceso por roles, alumnado, importación masiva CSV/Excel, calificaciones y medias ponderadas. No incluye Google Classroom.

## Publicación en Render

1. Descomprime `ARES_EDU_PRO`.
2. Sube el contenido de esa carpeta a un repositorio privado de GitHub.
3. En Render, crea un **Blueprint** y conecta ese repositorio.
4. Render leerá `render.yaml` y propondrá crear el servicio web y la base de datos PostgreSQL.
5. En la configuración del Blueprint, introduce un valor largo y único para `ARES_ADMIN_PASSWORD`. El usuario inicial será `admin`.
6. Espera a que termine el despliegue y abre la dirección `https://ares-edu.onrender.com` que Render asigne.
7. Inicia sesión con `admin` y la contraseña que configuraste.

Render usa Gunicorn para servir Flask y la aplicación tiene un endpoint `/health` para comprobar que está activa.

## MUY IMPORTANTE: persistencia y coste

El `render.yaml` deja el servicio web y PostgreSQL en el plan gratuito para que puedas probarlo. **La base de datos PostgreSQL gratuita de Render caduca a los 30 días**; después hay un plazo de gracia de 14 días para pasarla a un plan de pago antes de que se elimine. No guardes información importante ahí sin resolver antes la persistencia. Para conservar los datos a largo plazo, un adulto responsable debe revisar los planes, costes y condiciones de Render y actualizar la base de datos a un plan de pago antes de la fecha de caducidad.

El servicio web gratuito puede quedarse inactivo cuando no se usa y tardar un poco en volver a arrancar. La base de datos PostgreSQL, no SQLite, es la que comparte los datos entre todos los dispositivos.

## Prueba local en Windows

```bat
py -m venv .venv
.venv\Scripts\activate
py -m pip install -r requirements.txt
py app.py
```

Abre `http://127.0.0.1:5000`.

Cuentas de demostración SOLO en local:
- Dirección: `admin` / `admin123`
- Profesor: `profe` / `profe123`
- Alumno: `alumno` / `alumno123`

En Render no se crean estas cuentas de demostración. Se crea únicamente el administrador configurado con `ARES_ADMIN_USER` y `ARES_ADMIN_PASSWORD`.

## Importar alumnado

Desde Dirección, usa la opción de importar CSV o Excel. Las columnas admitidas son `nombre`, `apellidos`, `curso`, `usuario` y `contraseña`. Si usuario o contraseña están vacíos, la aplicación los genera. Al terminar, el navegador descarga un CSV con las credenciales iniciales; guárdalo de forma privada y entrégalo por un canal seguro.

## Seguridad y privacidad

Esta versión es un prototipo educativo. Antes de usarla con alumnado real, debe revisarla el centro y un adulto responsable: faltan funciones de administración avanzada, recuperación/cambio de contraseñas, auditoría y una revisión completa de privacidad y protección de datos. Utiliza únicamente datos ficticios durante las pruebas. No subas nombres, notas, datos de contacto ni otra información real de menores a una demo pública.

No compartas la contraseña de Dirección. No publiques archivos CSV de credenciales en repositorios ni chats.
