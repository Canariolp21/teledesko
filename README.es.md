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
> Esta es la primera versión pública (1.0). No ha pasado una auditoría de seguridad externa. En Linux solo se ha probado en
> Ubuntu con pantallas virtuales, no en escritorios de uso diario.
> Lee [Seguridad](#seguridad) y [Límites conocidos](#límites-conocidos) antes de depender de ella.

## Qué hace

- **Ver y controlar** otro equipo, por la red local o por internet.
- **Sin montar un servidor** ni crear una cuenta. Cada equipo tiene un ID de 9 cifras.
- **Transferir ficheros** en los dos sentidos. Los envíos interrumpidos continúan solos.
- **Portapapeles compartido.** Copia un texto o una imagen en un equipo y pégalo en el otro.
- **Teclado en pantalla** para enviar al equipo remoto combinaciones como Alt+Tab o Win+R.
- **Agenda cifrada** para tus conexiones y sus contraseñas, protegida con una contraseña maestra.
- **Hacer capturas** del equipo remoto sin pérdida de calidad, en la carpeta que elijas.
- **Fluido en redes malas.** Vídeo H.264 de hasta 60 fps que se adapta a la conexión.
- **Se reconecta solo** si la conexión se corta durante menos de un minuto, aproximadamente.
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
> Que otros vean y controlen un equipo Linux solo funciona en una sesión **X11 (Xorg)**. En una sesión **Wayland** puedes
> controlar otros equipos, y Teledesko lo avisa en la pantalla de inicio. Con `echo $XDG_SESSION_TYPE` sabrás cuál usas. En
> Ubuntu 22.04 y 24.04, elige **Ubuntu en Xorg** en la rueda dentada al iniciar sesión. Ubuntu 25.10 y posteriores ya no lo
> ofrecen con su escritorio habitual.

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
- Solo quien se conecta puede iniciar una transferencia de ficheros, en los dos sentidos. Si la permites, quien se conecte puede acceder a todos los ficheros de tu usuario.

> [!CAUTION]
> Nadie legítimo te llamará por sorpresa para pedirte que le dejes entrar en tu equipo. Si ocurre, es una estafa.

¿Has encontrado una vulnerabilidad? Consulta [cómo avisar](docs/es/SECURITY.md).

## Cómo funciona la conexión por internet

Teledesko usa la biblioteca libre [iroh](https://iroh.computer) para encontrar el otro equipo y abrir un camino directo entre
los dos routers. Cuando la red no lo permite, los datos cifrados pasan por los repetidores públicos de iroh. No pueden
leerlos, pero sí ven las direcciones IP, la hora y la cantidad de datos.

Esos servicios públicos son gratuitos, tienen límite de tráfico y no ofrecen garantías. Sus autores los recomiendan para
desarrollo y uso personal. Puedes desactivar las conexiones por internet en Ajustes. En una red local no se usan.

### Puertos

Normalmente no hay que cambiarlos. En **Ajustes > Puertos** puedes elegir:

- **Puerto en la red local** (TCP 21210), si otro programa lo está usando. Conectarse por ID sigue funcionando igual. Por IP
  hay que añadir el puerto, por ejemplo `192.168.1.34:5000`.
- **Puerto para internet** (UDP, automático). Uno fijo solo sirve si lo abres en tu router para conseguir conexión directa.

Los equipos se encuentran en la red local por UDP 21211, que no se puede cambiar.

## Límites conocidos

- En Windows no se ven ni se controlan los avisos de administrador (UAC), la pantalla de bloqueo ni las ventanas abiertas como administrador.
- No se puede enviar Ctrl+Alt+Supr.
- El portapapeles lleva texto sin formato e imágenes de hasta 12 MB, no ficheros ni texto con formato.
- Aún no hay sonido, envío de carpetas completas ni servicio de Windows para acceso desatendido.
- En Linux, la pantalla solo se puede compartir en sesiones X11, no en Wayland. En macOS no se ha probado.

## Colaborar

Se agradecen los avisos de errores, las ideas y las traducciones. Consulta [cómo colaborar](docs/es/CONTRIBUTING.md).

Los cambios de cada versión están en el [registro de cambios](CHANGELOG.es.md).

## Licencia

[GPL-3.0-or-later](LICENSE). Las bibliotecas que usa están en [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
