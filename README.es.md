<h1 align="center">
  <img src="docs/images/banner.png" alt="Teledesko">
</h1>
<p align="center">
  Escritorio remoto de código abierto para Windows y Linux. Dos personas lo abren, una comparte su ID y su contraseña, y ya están conectadas.
</p>
<p align="center">
  <a href="README.md">English</a> · <b>Español</b> · <a href="README.pt.md">Português</a>
</p>
<p align="center">
  <a href="../../releases/latest"><b>Descargar para Windows o Linux</b></a>
</p>

![Una sesión de Teledesko](docs/images/session-es.png)

> [!WARNING]
> Teledesko no ha pasado una auditoría de seguridad externa. En Linux solo se ha probado en Ubuntu con pantallas virtuales, no en
> escritorios de uso diario. El servicio de Windows de la 1.1 es nuevo.
> Lee [Seguridad](#seguridad) y [Límites conocidos](#límites-conocidos) antes de depender de ella.

## Qué hace

- **Ver y controlar** otro equipo, por la red local o por internet.
- **Sin montar un servidor** ni crear una cuenta. Cada equipo tiene un ID de 9 cifras.
- **Transferir ficheros** en los dos sentidos. Los envíos interrumpidos continúan solos, y puedes cancelar cualquiera.
- **Portapapeles compartido.** Copia un texto o una imagen en un equipo y pégalo en el otro.
- **Teclado en pantalla** para enviar al equipo remoto combinaciones como Alt+Tab o Win+R.
- **Agenda cifrada** para tus conexiones y sus contraseñas, protegida con una contraseña maestra.
- **Hacer capturas** del equipo remoto sin pérdida de calidad, en la carpeta que elijas.
- **Fluido en redes malas.** Vídeo H.264 de hasta 60 fps que se adapta a la conexión.
- **Se reconecta solo** si la conexión se corta durante menos de un minuto, aproximadamente.
- **Se queda en la bandeja del sistema** y puede abrirse al iniciar sesión.
- **Acceso sin nadie delante en Windows**, incluso tras reiniciar y sin iniciar sesión, con un servicio opcional.
- **Cifrado de extremo a extremo** y, por defecto, la otra persona tiene que aceptar cada conexión.
- Interfaz en **español, inglés y portugués**, con tema claro y oscuro.

## Instalar

Los dos equipos necesitan la misma versión: si no coincide, Teledesko rechaza la conexión e indica cuál hay que actualizar. Un equipo con Windows y otro con Linux pueden conectarse entre sí.

### Windows

1. Descarga `Teledesko.exe` de la [última versión](../../releases/latest). Necesita Windows de 64 bits y no hay que instalarlo.
2. Ábrelo.

El fichero no está firmado, así que Windows SmartScreen puede avisar la primera vez: elige **Más información > Ejecutar de
todas formas** si lo has descargado de esta página. Cada versión incluye un fichero `SHA256SUMS.txt` para comprobar la descarga.

### Linux

Necesitas un sistema de 64 bits (x86_64): Ubuntu 22.04, Linux Mint 21, Debian 12, Fedora 36 o posteriores. Descarga uno de
estos ficheros de la [última versión](../../releases/latest):

- **AppImage**, un solo fichero que no hay que instalar. Dale permiso de ejecución y ábrelo:

  ```sh
  chmod +x Teledesko-*.AppImage
  ./Teledesko-*.AppImage
  ```

  Si no se abre, instala FUSE (`sudo apt install fuse3` en Ubuntu y Debian) o añade `--appimage-extract-and-run`.
- **tar.gz**, para instalarlo a mano con acceso en el menú. Descomprímelo y ejecuta `./instalar.sh` en su carpeta, o
  `sudo ./instalar.sh` para todos los usuarios. Para desinstalarlo, ejecuta `./instalar.sh --quitar`.

Puedes comprobar la descarga con `SHA256SUMS-linux.txt`.

> [!IMPORTANT]
> En un escritorio **Wayland**, el sistema pide permiso la primera vez que alguien se conecta, o cuando pulsas **Dar permiso
> ahora** en Inicio. Activa también la opción de interacción remota en esa ventana: si no, solo podrán ver la pantalla. Después
> recuerda tu respuesta. Los escritorios sin portal de control remoto, como Sway o Hyprland, solo se pueden ver.

### Desde el código

Necesitas [Python](https://www.python.org/downloads/) 3.12 o posterior.

- **Windows:** descarga el código y haz doble clic en `iniciar.bat`. Para crear el `.exe`, haz doble clic en `generar_exe.bat`.
- **Linux:** para generar los paquetes, consulta [cómo colaborar](docs/es/CONTRIBUTING.md#paquetes-de-linux).

  ```sh
  python -m venv .venv
  .venv/bin/pip install -r requirements.txt
  .venv/bin/python main.py
  ```

## Conectarse

![Pantalla de inicio](docs/images/home-es.png)

1. En el equipo que quieres controlar, dicta el **ID** y la **contraseña temporal**.
2. En el otro, escríbelos en **Controlar otro equipo** y pulsa **Conectar**.
3. En el primer equipo, pulsa **Aceptar**.

Teledesko recuerda el último equipo al que te conectaste: la próxima vez solo hará falta la contraseña.

Si el cortafuegos de Windows pregunta, permite el acceso en **redes privadas**. En una red local también sirve la dirección IP.
En Linux, si hay un cortafuegos activo, permite TCP 21210 y UDP 21211, por ejemplo con `sudo ufw allow 21210/tcp` y
`sudo ufw allow 21211/udp`.

Durante una sesión, pulsa **Ctrl+Alt+Intro** para entrar o salir de la pantalla completa, o usa el botón de la barra.
Si alguien mueve el ratón en el equipo remoto, también ves moverse su puntero.
En Windows, un círculo sigue al puntero en el equipo remoto mientras lo mueves, para que quien está allí vea lo que haces.

![Teclado en pantalla](docs/images/keyboard-es.png)

### Bandeja e inicio automático

Al minimizar o cerrar la ventana, Teledesko va a la bandeja del sistema y sigue aceptando conexiones. Pulsa su icono con el botón
derecho para mostrar la ventana o salir. En **Ajustes > Inicio y bandeja del sistema** puedes hacer que se abra al iniciar sesión, o
que al minimizar se quede en la barra de tareas. En los escritorios de Linux sin bandeja, cerrar la ventana cierra el programa.

### Entrar sin nadie delante (Windows)

El **servicio de Windows** permite conectarse tras un reinicio, antes de que nadie inicie sesión, y controlar la pantalla de inicio de
sesión, la de bloqueo y los avisos de administrador. Está desactivado por defecto. Para activarlo:

1. En **Ajustes**, pon una **contraseña fija**.
2. Activa **Servicio de Windows** y da permiso de administrador.

Con una contraseña fija, Teledesko no pide permiso en cada conexión, haya o no alguien delante. Si alguien ha iniciado sesión, le
muestra quién está conectado. El servicio se quita con el mismo interruptor, y con él se borra su contraseña fija. Tras cambiar
`Teledesko.exe` por una versión nueva, pulsa **Actualizar** en Ajustes para actualizar también el servicio.

### Agenda

![Agenda](docs/images/address-book-es.png)

Elige una contraseña maestra de 12 caracteres o más y añade tus conexiones. Guarda la **contraseña fija** del otro equipo,
que se pone en sus Ajustes: la temporal cambia en cada conexión.

Para todo lo demás, consulta el [manual de usuario](docs/manual/teledesko-manual-es.pdf) (PDF).

## Seguridad

- El tráfico va cifrado de extremo a extremo con AES-256-GCM. Un mensaje alterado, repetido o cambiado de orden cierra la conexión.
- La contraseña nunca se envía. SPAKE2 impide que quien grabe el tráfico pruebe contraseñas sin conexión, y la clave se
  combina con ML-KEM-768 para resistir a futuros ordenadores cuánticos.
- La contraseña temporal cambia en cada arranque, después de cada sesión y tras 5 intentos fallidos.
- Cinco intentos fallidos bloquean la entrada 60 segundos, y el doble cada vez que se repite, hasta 15 minutos.
- El ID no es secreto. Lo que protege tu equipo es la contraseña: dásela solo a personas de confianza.
- La agenda va cifrada con AES-256-GCM. Su clave sale de la contraseña maestra con Argon2id (128 MB por intento). La maestra
  no se guarda, así que si se olvida no se puede recuperar. La agenda se bloquea tras 10 minutos sin usarla;
  en Ajustes se puede cambiar ese tiempo o desactivar el bloqueo.
- El portapapeles solo se comparte durante una sesión y solo con lo que copies mientras está abierta, nunca si la sesión es de
  solo ver. No se envía lo que los gestores de contraseñas marcan como privado. Se puede desactivar en Ajustes.
- El servicio de Windows funciona con todos los permisos del sistema. Por eso exige una contraseña fija, solo se ejecuta desde una copia
  en Archivos de programa, y cambiar quién puede entrar pide permiso de administrador. Los ficheros se transfieren con los permisos de la
  persona que ha iniciado sesión, y se rechazan si no hay nadie.
- **Dar permiso**, en el aviso de la sesión, da a Teledesko permisos de administrador hasta que se cierra. Mientras tanto, quien se conecte
  también los tiene, incluso para los ficheros. Para quitarlos, sal de Teledesko y vuelve a abrirlo.
- Solo quien se conecta puede iniciar una transferencia de ficheros, en los dos sentidos. Si la permites, quien se conecte puede acceder a todos los ficheros de tu usuario.

> [!CAUTION]
> Nadie legítimo te llamará por sorpresa para pedirte que le dejes entrar en tu equipo. Si ocurre, es una estafa.

¿Has encontrado una vulnerabilidad? Consulta [cómo avisar](docs/es/SECURITY.md).

## Cómo funciona la conexión por internet

En casa o en el trabajo, varios aparatos comparten la conexión a internet detrás de un router, que no deja entrar llamadas de fuera.
Por eso dos equipos no pueden llamarse sin más: algo tiene que ponerlos en contacto. Para eso Teledesko usa la biblioteca libre
[iroh](https://iroh.computer), y así no tienes que montar un servidor.

1. **Estar localizable.** Mientras Teledesko está abierto, mantiene el contacto con uno de los repetidores de iroh, que son servidores
   en internet, y el servicio de búsqueda de iroh anota cómo llegar a él. No figura con tu nombre, sino con una clave calculada a partir del ID.
2. **Encontrar el otro equipo.** Al escribir un ID, Teledesko lo busca primero en tu red local. Si no está, calcula esa misma clave y
   pregunta a iroh cómo llegar.
3. **Abrir un camino directo.** El repetidor pone en contacto a los dos equipos, y cada uno averigua con qué dirección sale el otro a
   internet. Entonces se llaman a la vez: cada router toma la llamada del otro por la respuesta a la suya y la deja pasar.
4. **Si no hay camino directo**, como en algunas redes de empresa o de móvil, el repetidor hace llegar los datos. Va más lento. Según los
   autores de iroh, unas 9 de cada 10 conexiones son directas.

La ventana de control dice qué camino se está usando:

| Estado | Por dónde van la pantalla y los ficheros |
|---|---|
| **Red local** | De un equipo a otro, dentro de tu red |
| **Directa** | De un equipo a otro, por internet. Los servidores solo han ayudado a encontrarse |
| **Por repetidor** | A través de un repetidor de iroh, cifrados |

Que te encuentren no significa que puedan entrar: hace falta la contraseña. Los repetidores no pueden leer la pantalla, las teclas ni los
ficheros, porque solo los dos equipos tienen las claves del cifrado, pero sí ven las direcciones IP, la hora y la cantidad de datos. Si
conoces STUN y TURN, estos servicios cumplen la misma función.

Los servidores son de [n0](https://n0.computer), la empresa que hace iroh. Son gratuitos, tienen límite de tráfico y no ofrecen garantías, y sus
autores los recomiendan para desarrollo y uso personal. Si se cayeran, podrían fallar las conexiones nuevas por internet, pero la red
local seguiría funcionando. Puedes desactivar las conexiones por internet en Ajustes.

### Si la conexión va lenta

El estado de la ventana de control se ve verde, ámbar o rojo según el retardo: bien por debajo de 100 ms, mal desde 300 ms.
La ventana de control avisa cuando otros programas del equipo remoto están ocupando la red. Para saber más, pulsa el icono de pulso
(**Medir la conexión**): en unos dos minutos compara la línea entre los dos equipos con lo que tarda Teledesko y guarda un informe
sin direcciones ni contraseñas. Gasta unos 15 MB y contacta con servidores públicos de Google y Cloudflare, que ven la dirección IP
de cada equipo. Solo se mide si tú lo pides.

### Puertos

Normalmente no hay que cambiarlos. En **Ajustes > Puertos** puedes elegir:

- **Puerto en la red local** (TCP 21210), si otro programa lo está usando. Conectarse por ID sigue funcionando igual. Por IP
  hay que añadir el puerto, por ejemplo `192.168.1.34:5000`.
- **Puerto para internet** (UDP, automático). Uno fijo solo sirve si abres en tu router ese puerto y el siguiente para conseguir conexión directa. Vale en cualquiera de los dos equipos, y es útil cuando el otro usa datos móviles.

Los equipos se encuentran en la red local por UDP 21211, que no se puede cambiar.

## Límites conocidos

- Sin el servicio de Windows, no se ven ni se controlan los avisos de administrador (UAC) ni la pantalla de bloqueo. Para controlar ventanas abiertas como administrador, alguien debe pulsar allí **Dar permiso** en el aviso de Teledesko, o hay que abrir allí Teledesko como administrador.
- No se puede enviar Ctrl+Alt+Supr.
- El portapapeles lleva texto sin formato e imágenes de hasta 12 MB, no ficheros ni texto con formato.
- Cerrar la sesión de Windows corta la conexión: vuelve a conectarte para llegar a la pantalla de inicio de sesión.
- Aún no hay sonido, envío de carpetas completas ni un servicio para entrar sin nadie delante en Linux.
- Al controlar un escritorio Wayland, solo se pueden escribir los caracteres de su distribución de teclado, y el portapapeles solo se comparte mientras Teledesko es allí la ventana activa.
- En macOS no se ha probado.

## Colaborar

Se agradecen los avisos de errores, las ideas y las traducciones. Consulta [cómo colaborar](docs/es/CONTRIBUTING.md).

Los cambios de cada versión están en el [registro de cambios](CHANGELOG.es.md).

## Licencia

[GPL-3.0-or-later](LICENSE). Las bibliotecas que usa están en [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
