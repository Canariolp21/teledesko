# Registro de cambios

[English](CHANGELOG.md) · **Español** · [Português](CHANGELOG.pt.md)

## 1.1.0

Actualiza Teledesko en los dos equipos: la 1.1.0 no se conecta con la 1.0.0. Se conservan tus ajustes, tu ID y la agenda.

### Novedades

- **Bandeja del sistema, en Windows y Linux.** Al minimizar o cerrar la ventana, Teledesko sigue en la bandeja, listo para recibir conexiones. Pulsa su icono con el botón derecho para **Mostrar ventana principal** o **Salir**. En Ajustes puedes elegir que al minimizar vaya a la barra de tareas.
- **Inicio automático.** Teledesko puede abrirse en la bandeja al iniciar sesión.
- **Servicio de Windows (opcional, desactivado por defecto).** Permite conectarse con la contraseña fija tras un reinicio, antes de que nadie inicie sesión, y controlar la pantalla de inicio de sesión, la de bloqueo y los avisos de administrador. Al activarlo pide permiso de administrador.
- **Se pueden controlar equipos Linux con Wayland.** El escritorio pide permiso una vez y recuerda la respuesta.
- Con una contraseña fija, Teledesko ya no pide permiso en cada conexión. Sin ella, lo pide como antes.
- Si cambian las pantallas del equipo remoto durante una sesión, la sesión se adapta.
- Al abrir Teledesko dos veces, se muestra la ventana que ya estaba abierta.
- En Linux, el diálogo para guardar capturas sale en el idioma de la aplicación.

### Límites conocidos

- Aún no ha pasado una auditoría de seguridad externa.
- En Linux solo se ha probado en Ubuntu con pantallas virtuales, y en Wayland solo con GNOME. Los escritorios sin portal de control remoto, como Sway o Hyprland, solo se pueden ver.
- Cerrar la sesión de Windows corta la conexión: vuelve a conectarte para llegar a la pantalla de inicio de sesión.
- El servicio es solo para Windows. No se puede enviar Ctrl+Alt+Supr.
- Aún no hay sonido ni envío de carpetas completas.

## 1.0.0

Primera versión pública.

### Novedades

- Ver y controlar otro equipo por la red local o por internet, con un ID de 9 cifras, sin cuenta y sin montar un servidor.
- Cifrado de extremo a extremo (SPAKE2, ML-KEM-768 y AES-256-GCM). Por defecto, la otra persona acepta cada conexión.
- Transferencia de ficheros en los dos sentidos, que solo inicia quien se conecta. Los envíos interrumpidos continúan solos.
- Portapapeles compartido para texto e imágenes.
- Teclado en pantalla para enviar combinaciones de teclas al equipo remoto, con botones rápidos para el Administrador de tareas, Mostrar escritorio y Ejecutar.
- Agenda cifrada, protegida con una contraseña maestra. Tú eliges cuánto tiempo sin usarse tarda en bloquearse. Además, Inicio recuerda la última conexión.
- Capturas del equipo remoto sin pérdida de calidad, en una carpeta fija o donde digas cada vez.
- Vídeo H.264 de hasta 60 fps que se adapta a la conexión, y reconexión automática tras un corte breve.
- Se ve el puntero del equipo remoto y, en Windows, un círculo lo sigue para que quien está allí vea lo que haces.
- Los dos equipos necesitan la misma versión. Si no coincide, Teledesko dice cuál hay que actualizar.
- Puertos configurables para la red local y para internet.
- Español, inglés y portugués, con tema claro y oscuro y un manual de usuario en cada idioma.
- Paquetes para Windows (`.exe`) y Linux (AppImage y `.tar.gz`).

### Límites conocidos

- Aún no ha pasado una auditoría de seguridad externa.
- En Linux solo se ha probado en Ubuntu con pantallas virtuales. Un equipo Linux solo se puede controlar en una sesión X11, no en Wayland.
- En Windows no se ven ni se controlan los avisos de administrador (UAC) ni la pantalla de bloqueo.
- Aún no hay sonido ni envío de carpetas completas.
