# Registro de cambios

[English](CHANGELOG.md) · **Español** · [Português](CHANGELOG.pt.md)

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
