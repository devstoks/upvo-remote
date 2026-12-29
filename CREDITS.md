# Créditos

O **Upvo remote** é uma versão modificada, feita por [devstoks](https://github.com/devstoks) (Theeus: [YouTube](https://www.youtube.com/@o.theeus), [X](https://x.com/distopkis)), destes projetos de código aberto.
Nenhum dos autores abaixo endossa esta versão.

| Projeto | Autor | Uso aqui | Licença |
| --- | --- | --- | --- |
| [Orbit Play 0.8.1](https://github.com/saawant12/orbit-play-ps5) | saawant12 | App de computador, helper do PS5 e Orbit Link | AGPL-3.0 (app e servidor), GPL-3.0-or-later (helper e Orbit Link) |
| [Momiji 1.2.1](https://github.com/yazanj082/momiji) | Yazan Jarrar | Base do app Android | AGPL-3.0 |
| [Chiaki](https://git.sr.ht/~thestr4ng3r/chiaki) | Florian Märkl | Protocolo de Remote Play, também dentro do helper (`source/chiaki`) | AGPL-3.0 com exceção para OpenSSL |
| [chiaki-ng](https://github.com/streetpea/chiaki-ng) | Street Pea | Protocolo de Remote Play | AGPL-3.0 com exceção para OpenSSL |
| [chiaki-ng-android-extended](https://github.com/SalamiTheMan/chiaki-ng-android-extended) | SalamiTheMan | Versão Android do chiaki-ng | AGPL-3.0 |
| [chiaki-py](https://github.com/Rothen/chiaki-py) | Rothen | Motor de vídeo no computador | ver o projeto |
| [Mbed TLS](https://github.com/Mbed-TLS/mbedtls) | The Mbed TLS Contributors | Criptografia no helper | Apache-2.0 ou GPL-2.0-or-later |
| [nanopb](https://github.com/nanopb/nanopb) | Petteri Aimonen | Mensagens do Remote Play | Zlib |
| [Jerasure](https://jerasure.org) e [GF-Complete](http://web.eecs.utk.edu/~jplank/) | James S. Plank e colaboradores | Correção de erros do vídeo | BSD-3-Clause |
| [PyAV](https://github.com/PyAV-Org/PyAV) e [FFmpeg](https://ffmpeg.org) | seus autores | Tela compartilhada no computador | BSD-3-Clause; FFmpeg LGPL/GPL |
| [PS5 Payload SDK](https://github.com/ps5-payload-dev/sdk) | John Törnblom e colaboradores | Compilação do helper; suporte ao 14.23 por EchoStretch | GPL-3.0-or-later |
| [ps5-wireless-pads](https://github.com/AngelLopezTorres/ps5-wireless-pads), do PadBridge PS5 e do AnyPad-PS5 | AngelLopezTorres, X-F1REBALL-X e sinfiltros | Base dos controles virtuais (`source/vpad`) | GPL-3.0-or-later |
| [Outfit](https://github.com/Outfitio/Outfit-Fonts) | The Outfit Project Authors | Fonte | OFL-1.1 |

### Referências e bibliotecas

| Parte | Projetos |
| --- | --- |
| Auxiliar do PS5 | [OffAct](https://github.com/ps5-payload-dev/offact) e [LinkDev](https://github.com/ps5-payload-dev/linkdev), de John Törnblom, e [ActRemoteLink](https://github.com/francoataffarel/ActRemoteLink), de francoataffarel: referências do registro e do pareamento (GPL-3.0-or-later). [Orbit Store](https://github.com/saawant12/orbit-store-ps5) e [PS5 AI CLI](https://github.com/saawant12/ps5-ai-cli), de saawant12: instalação do ícone e checagem do ELF (GPL-3.0-or-later) |
| Orbit Link | [boringtun](https://github.com/cloudflare/boringtun), da Cloudflare (BSD-3-Clause), [smoltcp](https://github.com/smoltcp-rs/smoltcp) (0BSD), [rustls](https://github.com/rustls/rustls), [ring](https://github.com/briansmith/ring), RustCrypto e a biblioteca padrão do Rust. Lista completa em [`link/THIRD_PARTY_NOTICES.md`](source/orbit-play-0.8.1/link/THIRD_PARTY_NOTICES.md) |
| App do computador | Python, [Qt](https://www.qt.io) e [PyQt6](https://www.riverbankcomputing.com/software/pyqt/), [SDL3](https://www.libsdl.org) e PySDL3, NumPy, Pydantic, miniaudio, dualsense-py, PyInstaller e [Pixelify Sans](https://github.com/google/fonts/tree/main/ofl/pixelifysans) (OFL-1.1, no código original) |
| App Android | Kotlin, AndroidX, Material Components, RxJava, Moshi, [Oboe](https://github.com/google/oboe), [curl](https://curl.se), [json-c](https://github.com/json-c/json-c) e [miniupnp](https://github.com/miniupnp/miniupnp), que vêm com o Momiji |

### Não incluídos, mas usados nos testes
O jailbreak **ElNino** (BreadJS, Ascend e GK1899), o **kstuff** e o **Payload Manager**. Nada deles vem neste repositório.

Avisos completos de terceiros: `source/orbit-play-0.8.1/**/THIRD_PARTY_NOTICES.md` e `LICENSE`.

## O que esta versão muda
- Helper compatível com o firmware 14.23, com registro das etapas de partida.
- App Android com pareamento pelo helper e jogo fora de casa sem PSN.
- Interface nativa própria no computador (Qt), no lugar da página web, sem Qt WebEngine.
- Entrada de amigos de qualquer internet, com controle próprio, e tela para todos.
- Imagem e som dos amigos em UDP, com correção de erros e qualidade que se ajusta.
- Atualização pelo próprio app.
- Nome, ícone, cores e fonte próprios.

Os apps de Mac e Windows usam, sem alteração, o motor de vídeo, o SDL, o Python, o Qt e o Orbit Link compilados
nas versões oficiais do Orbit Play 0.8.1; o código-fonte deles está em `orbit-play-0.8.1-third-party-source.tar`, na página dessa versão.

Esta versão segue as mesmas licenças: o código-fonte completo acompanha toda distribuição.

"PlayStation" e "PS5" são marcas da Sony Interactive Entertainment, sem nenhum vínculo com este projeto.
