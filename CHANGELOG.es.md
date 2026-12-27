# Registro de cambios

[English](CHANGELOG.md) · **Español** · [Português](CHANGELOG.pt.md)

## 1.1.5

Actualiza Teledesko en los dos equipos: la 1.1.5 no se conecta con versiones anteriores. Se conservan tus ajustes, tu ID y la agenda.

- **Cancelar una transferencia de ficheros.** Cada fichero en curso tiene una **✕** a la derecha. Detiene solo ese fichero y borra la parte ya copiada.
- **Limpiar completados.** Un botón encima de la lista de transferencias quita las terminadas, canceladas y con error. No borra ficheros.
- **Aviso si otro programa ocupa la red.** Si la conexión va lenta y otros programas del equipo remoto están subiendo datos, la ventana de control lo dice.
- **Estado de la conexión en color.** El estado de la ventana de control se pone verde, ámbar o rojo según el retardo: bien por debajo de 100 ms, mal desde 300 ms. Al pasar el ratón se explica.
- **Medir la conexión.** Un botón nuevo en la ventana de control averigua por qué una conexión va lenta. Compara la línea entre los dos equipos con lo que tarda Teledesko y guarda un informe sin direcciones ni contraseñas. Para ello contacta con servidores públicos de Google y Cloudflare.
- **Ventanas de administrador.** Si el programa que está delante en el equipo remoto funciona como administrador (Administrador de tareas, Monitor de recursos), la ventana de control explica por qué no responde y tiene un botón para mostrar el escritorio. En el equipo remoto, **Dar permiso**, en el aviso de Teledesko, pide permiso a Windows, y la sesión sigue controlando también esos programas.
- **Aviso mientras se espera un permiso.** Mientras Windows pide permiso de administrador en el equipo remoto, la ventana de control dice que se está esperando a que la otra persona responda.
- **Más nitidez con conexiones lentas**, como los datos móviles. Se aprovecha mejor el caudal disponible, y la imagen se sigue afinando hasta que el texto se lee.
- **Menos retardo en redes lentas o inestables.** El vídeo, el ratón y los mensajes de control se adaptan mejor a los picos de retardo y a los repetidores lentos.
- **Más fácil conseguir conexión directa.** El puerto fijo para internet sirve ahora también en el equipo que controla. Abre en el router ese puerto y el siguiente.
- Al pasar el ratón por «Por repetidor» se explica qué significa y qué hacer.
- Corregido: en pantallas estrechas, el botón **Desconectar** salía cortado a pantalla completa. Ahora la barra acorta sus textos para que quepa.
- Corregido: Teledesko mantenía ocupado su puerto de internet al terminar una sesión o cambiar los ajustes, y la conexión siguiente podía no ser directa.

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
