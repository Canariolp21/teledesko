<h1 align="center">
  <img src="docs/images/banner.png" alt="Teledesko">
</h1>
<p align="center">
  Ambiente de trabalho remoto de código aberto para Windows e Linux. Duas pessoas abrem-no, uma partilha o ID e a palavra-passe, e ficam ligadas.
</p>
<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <b>Português</b>
</p>
<p align="center">
  <a href="../../releases/latest"><b>Transferir para Windows ou Linux</b></a>
</p>

![Uma sessão do Teledesko](docs/images/session-pt.png)

> [!WARNING]
> O Teledesko não passou por uma auditoria de segurança externa. Em Linux só foi testado no Ubuntu com ecrãs virtuais, não em
> ambientes de uso diário. O serviço do Windows da 1.1 é novo. Leia [Segurança](#segurança) e [Limites conhecidos](#limites-conhecidos) antes de depender dela.

## O que faz

- **Ver e controlar** outro computador, pela rede local ou pela internet.
- **Sem montar um servidor** nem criar uma conta. Cada computador tem um ID de 9 algarismos.
- **Transferir ficheiros** nos dois sentidos. Os envios interrompidos continuam sozinhos, e pode cancelar qualquer um.
- **Área de transferência partilhada.** Copie um texto ou uma imagem num computador e cole-o no outro.
- **Teclado no ecrã** para enviar ao computador remoto combinações como Alt+Tab ou Win+R.
- **Agenda encriptada** para as suas ligações e palavras-passe, protegida por uma palavra-passe mestra.
- **Fazer capturas** do computador remoto sem perda de qualidade, na pasta que escolher.
- **Fluido em redes fracas.** Vídeo H.264 até 60 fps que se adapta à ligação.
- **Volta a ligar-se sozinho** se a ligação cair durante menos de um minuto, aproximadamente.
- **Fica na área de notificação** e pode abrir ao iniciar sessão.
- **Acesso sem ninguém presente no Windows**, mesmo após reiniciar e sem sessão iniciada, com um serviço opcional.
- **Encriptação de ponta a ponta** e, por predefinição, a outra pessoa tem de aceitar cada ligação.
- Interface em **português, inglês e espanhol**, com tema claro e escuro.

## Instalar

Os dois computadores precisam da mesma versão: se não coincidir, o Teledesko recusa a ligação e indica qual deve atualizar. Um computador com Windows e outro com Linux podem ligar-se entre si.

### Windows

1. Transfira o `Teledesko.exe` da [versão mais recente](../../releases/latest). Precisa de Windows de 64 bits e não requer instalação.
2. Abra-o.

O ficheiro não está assinado, por isso o Windows SmartScreen pode avisar na primeira vez: escolha **Mais informações > Executar
mesmo assim** se o transferiu desta página. Cada versão inclui um ficheiro `SHA256SUMS.txt` para verificar a transferência.

### Linux

Precisa de um sistema de 64 bits (x86_64): Ubuntu 22.04, Linux Mint 21, Debian 12, Fedora 36 ou posteriores. Transfira um
destes ficheiros da [versão mais recente](../../releases/latest):

- **AppImage**, um só ficheiro que não requer instalação. Dê-lhe permissão de execução e abra-o:

  ```sh
  chmod +x Teledesko-*.AppImage
  ./Teledesko-*.AppImage
  ```

  Se não abrir, instale o FUSE (`sudo apt install fuse3` no Ubuntu e no Debian) ou acrescente `--appimage-extract-and-run`.
- **tar.gz**, para instalar à mão com entrada no menu. Descomprima-o e execute `./instalar.sh` na pasta, ou
  `sudo ./instalar.sh` para todos os utilizadores. Para desinstalar, execute `./instalar.sh --remover`.

Pode verificar a transferência com `SHA256SUMS-linux.txt`.

> [!IMPORTANT]
> Num ambiente **Wayland**, o sistema pede permissão na primeira vez que alguém se liga, ou quando escolhe **Dar permissão agora**
> em Início. Ative também a opção de interação remota nessa janela: caso contrário, só poderão ver o ecrã. Depois lembra-se da sua
> resposta. Os ambientes sem portal de controlo remoto, como o Sway ou o Hyprland, só podem ser vistos.

### A partir do código

Precisa do [Python](https://www.python.org/downloads/) 3.12 ou posterior.

- **Windows:** transfira o código e faça duplo clique em `iniciar.bat`. Para criar o `.exe`, faça duplo clique em `generar_exe.bat`.
- **Linux:** para criar os pacotes, veja [como contribuir](docs/pt/CONTRIBUTING.md#pacotes-de-linux).

  ```sh
  python -m venv .venv
  .venv/bin/pip install -r requirements.txt
  .venv/bin/python main.py
  ```

## Ligar-se

![Ecrã inicial](docs/images/home-pt.png)

1. No computador que quer controlar, dite o **ID** e a **palavra-passe temporária**.
2. No outro, escreva-os em **Controlar outro computador** e escolha **Ligar**.
3. No primeiro computador, escolha **Aceitar**.

O Teledesko lembra-se do último computador a que se ligou: da próxima vez só será precisa a palavra-passe.

Se a firewall do Windows perguntar, permita o acesso em **redes privadas**. Numa rede local também pode usar o endereço IP.
No Linux, se houver uma firewall ativa, permita TCP 21210 e UDP 21211, por exemplo com `sudo ufw allow 21210/tcp` e
`sudo ufw allow 21211/udp`.

Durante uma sessão, prima **Ctrl+Alt+Enter** para entrar ou sair do ecrã inteiro, ou use o botão da barra.
Se alguém mover o rato no computador remoto, também vê o respetivo ponteiro a mover-se.
No Windows, um círculo segue o ponteiro no computador remoto enquanto o move, para que quem lá está veja o que faz.

![Teclado no ecrã](docs/images/keyboard-pt.png)

### Área de notificação e arranque automático

Ao minimizar ou fechar a janela, o Teledesko vai para a área de notificação e continua a aceitar ligações. Clique no ícone com o botão
direito para mostrar a janela ou sair. Em **Definições > Arranque e área de notificação** pode fazer com que abra ao iniciar sessão, ou
que ao minimizar fique na barra de tarefas. Nos ambientes Linux sem área de notificação, fechar a janela fecha o programa.

### Entrar sem ninguém presente (Windows)

O **serviço do Windows** permite ligar-se após um reinício, antes de alguém iniciar sessão, e controlar o ecrã de início de sessão, o de
bloqueio e os avisos de administrador. Está desativado por predefinição. Para o ativar:

1. Em **Definições**, defina uma **palavra-passe fixa**.
2. Ative **Serviço do Windows** e dê permissão de administrador.

Com uma palavra-passe fixa, o Teledesko não pede permissão em cada ligação, esteja ou não alguém presente. Se alguém tiver a sessão
iniciada, mostra-lhe quem está ligado. O serviço remove-se com o mesmo interruptor, e com ele apaga-se a palavra-passe fixa. Depois de
atualizar o `Teledesko.exe`, escolha **Atualizar** nas Definições para atualizar também o serviço.

### Agenda

![Agenda](docs/images/address-book-pt.png)

Escolha uma palavra-passe mestra com pelo menos 12 caracteres e adicione as suas ligações. Guarde a **palavra-passe fixa**
do outro computador, que se define nas Definições dele: a temporária muda em cada ligação.

Para tudo o resto, consulte o [manual do utilizador](docs/manual/teledesko-manual-pt.pdf) (PDF).

## Segurança

- O tráfego é encriptado de ponta a ponta com AES-256-GCM. Uma mensagem alterada, repetida ou fora de ordem fecha a ligação.
- A palavra-passe nunca é enviada. O SPAKE2 impede que quem grave o tráfego teste palavras-passe sem ligação, e a chave é
  combinada com ML-KEM-768 para resistir a futuros computadores quânticos.
- A palavra-passe temporária muda em cada arranque, depois de cada sessão e após 5 tentativas falhadas.
- Cinco tentativas falhadas bloqueiam a entrada durante 60 segundos, e o dobro de cada vez que se repete, até 15 minutos.
- O ID não é secreto. O que protege o seu computador é a palavra-passe: dê-a apenas a pessoas de confiança.
- A agenda é encriptada com AES-256-GCM. A chave é obtida da palavra-passe mestra com Argon2id (128 MB por tentativa). A
  mestra não é guardada, por isso não pode ser recuperada se a esquecer. A agenda bloqueia-se após 10 minutos sem uso;
  nas Definições pode alterar esse tempo ou desativar o bloqueio.
- A área de transferência só é partilhada durante uma sessão e só com o que copiar enquanto está aberta, nunca se a sessão for
  apenas de visualização. O que os gestores de palavras-passe marcam como privado não é enviado. Pode desativá-la nas Definições.
- O serviço do Windows funciona com todas as permissões do sistema. Por isso exige uma palavra-passe fixa, só é executado a partir de uma
  cópia na pasta de programas, e alterar quem pode entrar pede permissão de administrador. Os ficheiros são transferidos com as permissões
  de quem tem a sessão iniciada, e são recusados se não houver ninguém.
- **Dar permissão**, no aviso da sessão, dá ao Teledesko permissões de administrador até ser fechado. Entretanto, quem se ligar também as tem,
  incluindo para os ficheiros. Para as retirar, saia do Teledesko e volte a abri-lo.
- Só quem se liga pode iniciar uma transferência de ficheiros, nos dois sentidos. Se a permitir, quem se ligar pode aceder a todos os ficheiros do seu utilizador.

> [!CAUTION]
> Ninguém legítimo lhe ligará de surpresa a pedir acesso ao seu computador. Se acontecer, é uma burla.

Encontrou uma vulnerabilidade? Veja [como avisar](docs/pt/SECURITY.md).

## Como funciona a ligação pela internet

Em casa ou no trabalho, vários aparelhos partilham a ligação à internet atrás de um router, que não deixa entrar chamadas de fora. Por
isso, dois computadores não podem simplesmente ligar um ao outro: algo tem de os pôr em contacto. Para isso, o Teledesko usa a
biblioteca livre [iroh](https://iroh.computer), e assim não precisa de montar um servidor.

1. **Estar localizável.** Enquanto o Teledesko está aberto, mantém o contacto com um dos retransmissores do iroh, que são servidores na
   internet, e o serviço de procura do iroh regista como chegar a ele. Não aparece com o seu nome, mas com uma chave calculada a partir do ID.
2. **Encontrar o outro computador.** Ao escrever um ID, o Teledesko procura-o primeiro na sua rede local. Se não estiver lá, calcula essa
   mesma chave e pergunta ao iroh como chegar.
3. **Abrir um caminho direto.** O retransmissor põe os dois computadores em contacto, e cada um descobre com que endereço o outro sai para
   a internet. Então chamam-se ao mesmo tempo: cada router toma a chamada do outro pela resposta à sua e deixa-a passar.
4. **Se não houver caminho direto**, como em algumas redes de empresas ou móveis, o retransmissor faz chegar os dados. É mais lento.
   Segundo os autores do iroh, cerca de 9 em cada 10 ligações são diretas.

A janela de controlo indica que caminho está a ser usado:

| Estado | Por onde vão o ecrã e os ficheiros |
|---|---|
| **Rede local** | De um computador para o outro, dentro da sua rede |
| **Direta** | De um computador para o outro, pela internet. Os servidores só ajudaram a encontrarem-se |
| **Por repetidor** | Através de um retransmissor do iroh, encriptados |

Ser encontrado não significa que possam entrar: é preciso a palavra-passe. Os retransmissores não podem ler o ecrã, as teclas nem os
ficheiros, porque só os dois computadores têm as chaves da encriptação, mas veem os endereços IP, a hora e a quantidade de dados. Se
conhece STUN e TURN, estes serviços cumprem a mesma função.

Os servidores são da [n0](https://n0.computer), a empresa que faz o iroh. São gratuitos, têm limite de tráfego e não oferecem garantias, e os seus
autores recomendam-nos para desenvolvimento e uso pessoal. Se falhassem, as novas ligações pela internet poderiam não funcionar, mas a
rede local continuaria a funcionar. Pode desativar as ligações pela internet nas Definições.

### Se a ligação estiver lenta

O estado na janela de controlo fica verde, âmbar ou vermelho conforme o atraso: boa abaixo de 100 ms, má a partir de 300 ms.
A janela de controlo avisa quando outros programas do computador remoto estão a ocupar a rede. Para saber mais, clique no ícone de
pulso (**Medir a ligação**): em cerca de dois minutos compara a linha entre os dois computadores com o que o Teledesko demora e guarda
um relatório sem endereços nem palavras-passe. Gasta cerca de 15 MB e contacta servidores públicos da Google e da Cloudflare, que
veem o endereço IP de cada computador. Só se mede se o pedir.

### Portas

Normalmente não é preciso alterá-las. Em **Definições > Portas** pode escolher:

- **Porta na rede local** (TCP 21210), se outro programa a estiver a usar. A ligação pelo ID continua a funcionar da mesma
  forma. Pelo IP é preciso acrescentar a porta, por exemplo `192.168.1.34:5000`.
- **Porta para a internet** (UDP, automática). Uma fixa só é útil se abrir no router essa porta e a seguinte para conseguir ligação direta. Serve em qualquer dos dois computadores, e é útil quando o outro usa dados móveis.

Os computadores encontram-se na rede local por UDP 21211, que não pode ser alterada.

## Limites conhecidos

- Sem o serviço do Windows, não mostra nem controla os avisos de administrador (UAC) nem o ecrã de bloqueio. Para controlar janelas abertas como administrador, alguém tem de carregar lá em **Dar permissão** no aviso do Teledesko, ou é preciso abrir lá o Teledesko como administrador.
- Não é possível enviar Ctrl+Alt+Delete.
- A área de transferência leva texto simples e imagens até 12 MB, não ficheiros nem texto formatado.
- Terminar a sessão do Windows corta a ligação: volte a ligar-se para chegar ao ecrã de início de sessão.
- Ainda não há som, envio de pastas completas nem um serviço para entrar sem ninguém presente no Linux.
- Ao controlar um ambiente Wayland, só é possível escrever os carateres da sua disposição de teclado, e a área de transferência só é partilhada enquanto o Teledesko for lá a janela ativa.
- No macOS não foi testado.

## Contribuir

Agradecem-se avisos de erros, ideias e traduções. Veja [como contribuir](docs/pt/CONTRIBUTING.md).

As alterações de cada versão estão no [registo de alterações](CHANGELOG.pt.md).

## Licença

[GPL-3.0-or-later](LICENSE). As bibliotecas que usa estão em [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
