🇧🇷 Português · [🇺🇸 English](README.en.md)

# Pomar Central de Controle

O painel dos dois interruptores na barra: Wi-Fi, Bluetooth, Não Perturbe, Modo Escuro, tela, teclado, som e o que está tocando.

Faz parte do **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, que dá o jeito do Mac a qualquer computador com Ubuntu 24.04, principalmente aos Macs antigos. O desenvolvimento acontece no `pomar-os`; este repositório é uma cópia sincronizada a cada versão, para quem quer estudar ou reaproveitar só este programa.

![Central de Controle](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/central-de-controle.webp)

## O que faz

- Wi-Fi com a lista de redes e senha de rede nova; Bluetooth com os aparelhos pareados; Modo Avião
- Não Perturbe e Manter Acordado; Modo Escuro troca tudo junto (barra, janelas, Dock, fundo)
- Brilho da tela e do teclado, volume (clicar no alto-falante silencia)
- Em Reprodução: controla qualquer player (MPRIS)
- Abre em cerca de 0,4 s: fica residente; símbolos desenhados no próprio app

## Usar

O jeito mais simples é instalar o Pomar OS inteiro: veja o [guia de instalação](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALAR.md).

Para estudar ou rodar só este programa num Ubuntu 24.04 com KDE Plasma 5, o código está em `src/` (com `src/comum/`, a biblioteca comum dos apps). As dependências de cada app estão na etapa `75-macos.sh` do pomar-os.

Os nomes que aparecem na tela vêm do pacote de marca (`src/comum/marca.py`).

## Testes

Os arquivos `teste_*.py` rodam sem tela (`QT_QPA_PLATFORM=offscreen`), com dados e serviços falsos.

## Licença e autores

GPL-3.0. Criado por **Alan Grossi** e **Claude** (Anthropic), 2026.

