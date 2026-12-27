# Registo de alterações

[English](CHANGELOG.md) · [Español](CHANGELOG.es.md) · **Português**

## 1.1.5

Atualize o Teledesko nos dois computadores: a 1.1.5 não se liga a versões anteriores. As suas definições, o ID e a agenda são mantidos.

- **Cancelar uma transferência de ficheiros.** Cada ficheiro em curso tem um **✕** à direita. Para apenas esse ficheiro e apaga a parte já copiada.
- **Limpar concluídas.** Um botão por cima da lista de transferências retira as concluídas, canceladas e com erro. Não apaga ficheiros.
- **Aviso se outro programa ocupar a rede.** Se a ligação estiver lenta e outros programas do computador remoto estiverem a enviar dados, a janela de controlo avisa.
- **Estado da ligação a cores.** O estado na janela de controlo fica verde, âmbar ou vermelho conforme o atraso: boa abaixo de 100 ms, má a partir de 300 ms. Ao passar o rato, aparece uma explicação.
- **Medir a ligação.** Um novo botão na janela de controlo descobre porque é que uma ligação está lenta. Compara a linha entre os dois computadores com o que o Teledesko demora e guarda um relatório sem endereços nem palavras-passe. Para isso contacta servidores públicos da Google e da Cloudflare.
- **Janelas de administrador.** Se o programa que está à frente no computador remoto funcionar como administrador (Gestor de tarefas, Monitor de Recursos), a janela de controlo explica porque é que não responde e tem um botão para mostrar o ambiente de trabalho. No computador remoto, **Dar permissão**, no aviso do Teledesko, pede permissão ao Windows, e a sessão continua a controlar também esses programas.
- **Aviso enquanto se espera uma permissão.** Enquanto o Windows pede permissão de administrador no computador remoto, a janela de controlo diz que se está à espera da resposta da outra pessoa.
- **Mais nitidez em ligações lentas**, como os dados móveis. O débito disponível é mais bem aproveitado e a imagem continua a melhorar até o texto se conseguir ler.
- **Menos atraso em redes lentas ou instáveis.** O vídeo, o rato e as mensagens de controlo adaptam-se melhor aos picos de atraso e aos retransmissores lentos.
- **Mais fácil conseguir ligação direta.** A porta fixa para a internet serve agora também no computador que controla. Abra no router essa porta e a seguinte.
- Ao passar o rato por «Por repetidor» explica-se o que significa e o que fazer.
- Corrigido: em ecrãs estreitos, o botão **Desligar** aparecia cortado em ecrã inteiro. Agora a barra encurta os seus textos para caber.
- Corrigido: o Teledesko mantinha ocupada a sua porta de internet ao terminar uma sessão ou mudar as definições, e a ligação seguinte podia não ser direta.

## 1.1.0

Atualize o Teledesko nos dois computadores: a 1.1.0 não se liga à 1.0.0. As suas definições, o ID e a agenda são mantidos.

### Novidades

- **Área de notificação, no Windows e no Linux.** Ao minimizar ou fechar a janela, o Teledesko continua na área de notificação, pronto para receber ligações. Clique no ícone com o botão direito para **Mostrar janela principal** ou **Sair**. Nas Definições pode escolher que ao minimizar vá para a barra de tarefas.
- **Arranque automático.** O Teledesko pode abrir na área de notificação ao iniciar sessão.
- **Serviço do Windows (opcional, desativado por predefinição).** Permite ligar-se com a palavra-passe fixa após um reinício, antes de alguém iniciar sessão, e controlar o ecrã de início de sessão, o de bloqueio e os avisos de administrador. Ao ativá-lo, pede permissão de administrador.
- **É possível controlar computadores Linux com Wayland.** O ambiente de trabalho pede permissão uma vez e lembra-se da resposta.
- Com uma palavra-passe fixa, o Teledesko já não pede permissão em cada ligação. Sem ela, pede como antes.
- Se os ecrãs do computador remoto mudarem durante uma sessão, a sessão adapta-se.
- Ao abrir o Teledesko duas vezes, é mostrada a janela que já estava aberta.
- No Linux, a janela para guardar capturas aparece na língua da aplicação.

### Limites conhecidos

- Ainda não passou por uma auditoria de segurança externa.
- Em Linux só foi testado no Ubuntu com ecrãs virtuais, e em Wayland só com o GNOME. Os ambientes sem portal de controlo remoto, como o Sway ou o Hyprland, só podem ser vistos.
- Terminar a sessão do Windows corta a ligação: volte a ligar-se para chegar ao ecrã de início de sessão.
- O serviço é só para Windows. Não é possível enviar Ctrl+Alt+Delete.
- Ainda não há som nem envio de pastas completas.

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
