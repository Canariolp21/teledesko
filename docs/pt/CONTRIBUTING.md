# Contribuir

[English](../../CONTRIBUTING.md) · [Español](../es/CONTRIBUTING.md) · **Português**

Pode escrever os problemas e as propostas de alteração em português, inglês ou espanhol.

## Erros e ideias

Abra um problema e preencha o formulário. Nos erros, anexe a parte relevante do registo
(`%APPDATA%\Teledesko\teledesko.log` no Windows, `~/.config/teledesko/teledesko.log` no Linux) sem dados pessoais. Para as vulnerabilidades, siga [estes passos](SECURITY.md).

## Código

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt pytest     # no Windows: .venv\Scripts\pip
.venv/bin/python -m pytest
```

- Abra um problema antes de começar uma alteração grande.
- Os comentários do código estão em espanhol. Siga o estilo do ficheiro que editar.
- Acrescente um teste quando alterar a ligação, a encriptação ou a transferência de ficheiros.
- Todos os textos da interface ficam em `teledesko/i18n.py`, nas três línguas.

| Ficheiro | Conteúdo |
|---|---|
| `teledesko/canal.py` | Autenticação e encriptação |
| `teledesko/red.py`, `internet.py` | Rede local e internet |
| `teledesko/anfitrion.py`, `cliente.py` | Computador controlado e computador que controla |
| `teledesko/pantalla.py`, `video.py`, `ritmo.py` | Captura, compressão e adaptação à rede |
| `teledesko/entrada.py`, `teclado_x11.py`, `ficheros.py` | Rato e teclado, ficheiros |
| `teledesko/puntero.py` | Posição e forma do ponteiro |
| `teledesko/agenda.py` | Agenda encriptada |
| `teledesko/portal.py`, `pipewire.py`, `teclas_wayland.py` | Ecrã, rato e teclado em Wayland |
| `teledesko/servicio/` | Serviço do Windows |
| `teledesko/inicio.py` | Arranque automático |
| `teledesko/ui/` | Interface |

## Pacotes de Linux

Isto cria o AppImage e o `.tar.gz` e deixa-os em `dist/`. Faça-o no Ubuntu 22.04: os pacotes só funcionam em sistemas tão
recentes como o que os cria. Instala com `apt` os pacotes do sistema de que precisar.

```sh
bash linux/fuentes/generar.sh dist
```

Ao contribuir aceita que o seu trabalho seja distribuído com a [licença](../../LICENSE) do projeto.
