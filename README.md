🇧🇷 Português · [🇺🇸 English](README.en.md)

# Pomar Central de Controle

O painel dos dois interruptores na barra, como no macOS Tahoe: grade de controles que você edita, Wi-Fi, Bluetooth, Foco, Tela, Som e o que está tocando.

Faz parte do **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, que dá o jeito do Mac a qualquer computador com Ubuntu 24.04, principalmente aos Macs antigos. O desenvolvimento acontece no `pomar-os`; este repositório é uma cópia sincronizada a cada versão, para quem quer estudar ou reaproveitar só este programa.

![Central de Controle](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/central-de-controle.webp)

## O que faz

- Grade de controles como no macOS Tahoe, em tamanhos pequeno, médio, grande e largo
- “Editar Controles”: acrescentar, tirar, mudar o tamanho e arrastar para reordenar; a escolha fica
- Clicar no círculo liga e desliga; clicar no nome abre os detalhes: redes, aparelhos Bluetooth, modos de Foco com duração, Tela (brilho, Modo Escuro, Night Shift), Som (volume e saída), Em Reprodução, Acessibilidade e Bateria
- Som: as saídas com os mesmos nomes dos Ajustes ▸ Som
- Conectividade com Wi-Fi, Bluetooth e [Compartilhar](compartilhar.md) (o Tossbox), um embaixo do outro, como no Mac
- Indicadores de privacidade: ponto verde quando a câmera está em uso e laranja para o microfone, com o nome do app
- Em Reprodução: controla qualquer player (MPRIS)
- Abre na hora: fica residente; símbolos desenhados no próprio app

## Usar

O jeito mais simples é instalar o Pomar OS inteiro: veja o [guia de instalação](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALAR.md).

Para estudar ou rodar só este programa num Ubuntu 24.04 com KDE Plasma 5, o código está em `src/` (com `src/comum/`, a biblioteca comum dos apps). As dependências de cada app estão na etapa `75-macos.sh` do pomar-os.

Os nomes que aparecem na tela vêm do pacote de marca (`src/comum/marca.py`).

## Testes

Os arquivos `teste_*.py` rodam sem tela (`QT_QPA_PLATFORM=offscreen`), com dados e serviços falsos.

## Licença e autores

GPL-3.0. Criado por **Alan Grossi** e **Claude** (Anthropic), 2026.

