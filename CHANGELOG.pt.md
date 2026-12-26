# Registo de alterações

[English](CHANGELOG.md) · [Español](CHANGELOG.es.md) · **Português**

## 1.0.0

Primeira versão pública.

### Novidades

- Ver e controlar outro computador pela rede local ou pela internet, com um ID de 9 algarismos, sem conta e sem montar um servidor.
- Encriptação de ponta a ponta (SPAKE2, ML-KEM-768 e AES-256-GCM). Por predefinição, a outra pessoa aceita cada ligação.
- Transferência de ficheiros nos dois sentidos, iniciada apenas por quem se liga. Os envios interrompidos continuam sozinhos.
- Área de transferência partilhada para texto e imagens.
- Teclado no ecrã para enviar combinações de teclas ao computador remoto, com botões rápidos para o Gestor de tarefas, Mostrar ambiente de trabalho e Executar.
- Agenda encriptada, protegida por uma palavra-passe mestra. Pode escolher quanto tempo sem uso demora a bloquear-se. Além disso, o ecrã inicial lembra-se da última ligação.
- Capturas do computador remoto sem perda de qualidade, numa pasta fixa ou onde indicar de cada vez.
- Vídeo H.264 até 60 fps que se adapta à ligação, e nova ligação automática após uma quebra breve.
- O ponteiro do computador remoto é visível e, no Windows, um círculo segue-o para que quem lá está veja o que faz.
- Os dois computadores precisam da mesma versão. Se não coincidir, o Teledesko indica qual deve atualizar.
- Portas configuráveis para a rede local e para a internet.
- Português, inglês e espanhol, com tema claro e escuro e um manual do utilizador em cada língua.
- Pacotes para Windows (`.exe`) e Linux (AppImage e `.tar.gz`).

### Limites conhecidos

- Ainda não passou por uma auditoria de segurança externa.
- Em Linux só foi testado no Ubuntu com ecrãs virtuais. Um computador com Linux só pode ser controlado numa sessão X11, não em Wayland.
- No Windows não mostra nem controla os avisos de administrador (UAC) nem o ecrã de bloqueio.
- Ainda não há som nem envio de pastas completas.
