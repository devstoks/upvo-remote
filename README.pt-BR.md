<p align="center"><img src="docs/imagens/icone.png" width="128" alt="Ícone do Upvo remote"></p>
<h1 align="center">Upvo remote</h1>
<p align="center">
  <b>Seu PS5 onde você estiver.</b><br>
  Jogue pelo Mac, Windows ou Android: de outro cômodo, fora de casa ou sem internet.<br>
  Sozinho ou com até três amigos, sem entrar na PSN.
</p>
<p align="center">
  <a href="https://github.com/devstoks/upvo-remote/releases/latest"><b>Baixar a versão mais nova</b></a> ·
  <a href="#instalação">Instalar</a> · <a href="#como-usar">Como usar</a> · <a href="#o-que-cada-tela-faz">Telas</a> · <a href="#problemas-comuns">Problemas</a>
</p>
<p align="center">
  <b>🇧🇷 Projeto 100% brasileiro.</b><br>
  Feito por <b>Theeus</b>: <a href="https://upvo-remote-site.vercel.app">Site</a> · <a href="https://www.youtube.com/@o.theeus">YouTube</a> · <a href="https://x.com/distopkis">X</a> · <a href="README.md">Read in English</a>
</p>

![Tela inicial do Upvo remote no computador](docs/imagens/mac-inicio.png)

> [!WARNING]
> **Versão beta, para PS5 já desbloqueado.** O projeto não inclui jailbreak nem jogos.
> Testado no firmware 14.23, com três amigos jogando ao mesmo tempo.

## Índice
- [Objetivo](#objetivo)
- [O que ele faz](#o-que-ele-faz)
- [Latência](#latência)
- [O que você precisa](#o-que-você-precisa)
- [Instalação](#instalação)
- [Como usar](#como-usar): [no seu PS5](#jogar-no-seu-ps5) · [fora de casa](#jogar-fora-de-casa) · [com amigos](#jogar-com-amigos)
- [O que cada tela faz](#o-que-cada-tela-faz): [computador](#no-computador) · [PS5](#no-ps5) · [Android](#no-android)
- [Teclado e mouse](#teclado-e-mouse)
- [Problemas comuns](#problemas-comuns)
- [Como funciona](#como-funciona)
- [Privacidade e segurança](#privacidade-e-segurança)
- [O que foi testado](#o-que-foi-testado)
- [Para quem desenvolve](#para-quem-desenvolve)
- [Créditos e licenças](#créditos-e-licenças)
- [Acompanhe](#acompanhe)

## Objetivo
O Uso Remoto oficial exige uma conta da PSN e atende um aparelho por vez. O Upvo remote nasceu para mudar isso em um
PS5 desbloqueado. São quatro jeitos de jogar, todos com um perfil local e sem entrar na PSN:

1. **De outro cômodo:** a TV está ocupada e você continua no quarto, pela rede da casa.
2. **Fora de casa:** o PS5 fica ligado em casa e você joga de onde estiver.
3. **Sem internet:** se ela cair, ligue o **Modo local**. Basta o roteador ligado, em jogos que rodam sem internet.
4. **Com os amigos no mesmo PS5**, cada um na sua casa, como se todos estivessem no sofá com um controle na mão.

Ele é uma versão modificada do [Orbit Play](https://github.com/saawant12/orbit-play-ps5), com app Android baseado no
[Momiji](https://github.com/yazanj082/momiji). Veja os [créditos](#créditos-e-licenças).

## O que ele faz

| | |
| --- | --- |
| **Jogo remoto** | Até 1080p a 60 quadros, em H.264 ou HEVC, com som, microfone, vibração e gatilhos adaptáveis |
| **Sem PSN** | O pareamento acontece entre o app e o seu PS5 |
| **Fora de casa** | Conexão direta e cifrada pelo Orbit Link, sem VPN. Na maioria das redes, sem mexer no roteador |
| **Modo local** | Só precisa do roteador, mesmo que ele esteja sem internet |
| **Amigos** | Até 3 convidados, cada um com um controle próprio, aprovados por você |
| **Tela para todos** | Cada amigo escolhe entre ver a tela e usar só o controle |
| **Qualidade** | O dono escolhe entre quatro, de 540p a 1080p, e cada pessoa ajusta o que vê na própria tela |
| **Hub no jogo** | O jogo abre dentro do app, com tela, controle, som e qualidade à mão. Em tela cheia sobra só um botão pequeno |
| **Permissões** | Tire e devolva controle, teclado ou mouse de cada pessoa, ou remova quem quiser |
| **Atualização** | O próprio app procura e instala a versão nova. O do computador também atualiza o PS5 |

## Latência

### Em uma partida de verdade
Três amigos jogaram ao mesmo tempo em um PS5 14.23, **dois deles de outro estado**.

- Na prática, o atraso foi quase imperceptível.
- O PS5 estava no **Wi-Fi, sem cabo**, e isso causou oscilação às vezes. O cabo no PS5 é a primeira coisa a melhorar.

Essa é a sensação de quem jogou. Não foi medido com câmera.

### Em laboratório
Medido na 0.11.0, com **três amigos vendo e jogando ao mesmo tempo** pelo túnel cifrado de verdade. A internet é simulada: 12 ms de ida, 50 Mbps de envio e 0,5% de perda.

| Qualidade | Imagem, típico | Imagem, 95% até | Controle, típico | Controle, 95% até |
| --- | --- | --- | --- | --- |
| **Mínima**, 540p | 13 ms | 14 ms | 17 ms | 21 ms |
| **Recomendada**, 720p | 15 ms | 16 ms | 18 ms | 21 ms |
| **Alta**, 720p | 14 ms | 15 ms | 17 ms | 21 ms |
| **Excelente**, 1080p | 14 ms | 14 ms | 17 ms | 21 ms |

Todas mantiveram 60 quadros. Tirando os 12 ms da própria rede, o Upvo remote somou **cerca de 1 a 3 ms à imagem**.

Em redes mais difíceis, ainda com três amigos, na Recomendada:

| Rede | Imagem, típico | Imagem, 95% até | Controle, típico |
| --- | --- | --- | --- |
| 25 ms de ida | 28 ms | 29 ms | 31 ms |
| 2% de perda | 15 ms | 17 ms | 17 ms |
| Só 15 Mbps de envio | 21 ms | 33 ms | 17 ms |

**O que entra na conta:** do momento em que o auxiliar do PS5 tem a imagem até ela chegar inteira a cada amigo, e do analógico do amigo até o lado do PS5.
**O que fica de fora:** o PS5 gerar a imagem, o aparelho do amigo decodificar e o monitor ou a TV. O atraso total que se sente é maior.

Para repetir o teste, use [`tools/latency`](source/orbit-play-0.8.1/tools/latency/run.sh).

## O que você precisa

| Aparelho | Requisito |
| --- | --- |
| **PS5** | Jailbreak carregado e um jeito de abrir payloads, como o Payload Manager. Testado no firmware **14.23** com ElNino |
| **Mac** | Chip Apple (M1 ou mais novo) e macOS 15 ou mais novo |
| **Windows** | Windows 10 ou 11, 64 bits |
| **Android** | Android 7 ou mais novo, processador ARM |
| **Rede** | Na primeira vez, o PS5 e o app na mesma rede. Cabo ou Wi-Fi de 5 GHz deixam a imagem mais estável |
| **Internet** | Para jogar fora de casa ou com amigos. Cada amigo vendo a tela usa cerca de **4 Mbps de envio** da internet do dono, ou mais se ele [aumentar a qualidade](#qualidade-para-os-amigos). Se faltar, a qualidade baixa sozinha |

Um controle é opcional: dá para jogar com teclado e mouse no computador ou com os botões na tela do celular.

## Instalação
Baixe em [Releases](https://github.com/devstoks/upvo-remote/releases/latest). O nome termina assim:

| Arquivo | Para |
| --- | --- |
| `macos-arm64.zip` | Mac |
| `windows-x64.zip` | Windows |
| `android.apk` | Android |
| `upvo-remote-helper-….elf` | PS5 |

**Mac**
1. Abra o zip e arraste **Upvo remote** para **Aplicativos**.
2. Abra o app. Se o Mac bloquear, vá em **Ajustes do Sistema > Privacidade e Segurança > Abrir Mesmo Assim**. O app não tem a assinatura paga da Apple.
3. Permita o acesso à **rede local**. Sem isso ele não acha o PS5.

**Windows**
1. Extraia a pasta inteira do zip e abra `UPVORemote.exe`.
2. Se o SmartScreen avisar, escolha **Mais informações > Executar assim mesmo**.
3. Ao entrar no PS5 de um amigo pela primeira vez, o Windows pergunta se o app pode usar a rede. Escolha **Sim**. É uma vez só, e a mesma pergunta conserta um bloqueio antigo.

**Android**
1. Abra o APK e permita a instalação por essa fonte quando o Android pedir.

**PS5**
1. Carregue o jailbreak e entre no perfil com que você quer jogar.
2. Abra o arquivo `.elf` pelo Payload Manager. Se preferir, o app do computador envia por você, em **Iniciar auxiliar no PS5**.
3. A TV mostra o **endereço do PS5** e um **código de 6 números**. O ícone **Upvo remote** aparece na tela inicial do PS5.

O auxiliar (o programa que roda no PS5) precisa ser aberto de novo sempre que o console reinicia, depois do jailbreak.
Para isso ficar automático, ligue **Iniciar o auxiliar sozinho no PS5**, em **Meu PS5 > Opções de perfil e conexão**.

## Como usar

### Jogar no seu PS5
1. Deixe o auxiliar aberto no PS5.
2. No computador, abra **Meu PS5**, digite o endereço do PS5 e escolha **Encontrar console**.
   No Android, toque em **Conectar meu PS5**.
3. Digite o código de 6 números que está na TV. Só é pedido na primeira vez.
4. Escolha **Parear localmente** (no Android, o pareamento é automático).
5. Escolha **Começar a jogar** ou, no Android, **Jogar**.

Se o app disser que o perfil ainda não tem o Uso Remoto, ele oferece configurar.

> [!CAUTION]
> A configuração da conta é experimental. Se o app propuser criar um ID local, os saves que já existem naquele perfil
> podem ficar inacessíveis. Use um perfil novo ou sem saves importantes.

### Jogar fora de casa
1. **Em casa**, uma vez só: no computador, abra **Meu PS5 > Jogar fora de casa > Ativar**. No Android, toque em **Fora de casa**.
2. Fora de casa, abra o app e jogue normalmente.

O PS5 precisa ficar **ligado, com internet e com o auxiliar aberto**. No modo repouso ele não responde.

### Jogar com amigos

**Quem é o dono do PS5**
1. No PS5, abra **Upvo remote > Amigos**. No computador, o mesmo código está em **Convidar**.
2. Mande o código para o amigo. Cada código serve para **uma pessoa**; depois de usado, aparece outro.
3. Quando o pedido chegar, escolha **Permitir**, na TV ou no app do computador.

**Quem vai entrar**
1. Abra o Upvo remote e escolha **Entrar no PS5 de um amigo**.
2. Digite seu nome e o código. Pode ser de **qualquer internet**.
3. Depois de aprovado, escolha **Ver a tela** ou **Só o controle**. Dá para trocar depois.
4. Aperte o botão **PS** e escolha quem você é: um perfil diferente do dono, ou convidado.

> [!IMPORTANT]
> **Para jogar na TV com amigos vendo a tela, você precisa de um segundo perfil no PS5.** O Uso Remoto entra com um perfil,
> desliga o controle que estava nele e para se alguém pega esse perfil de volta. É uma regra do PS5. Veja abaixo como preparar.

#### Preparar o perfil da tela (uma vez)
1. Crie um usuário no PS5, por exemplo **Remote**, sem senha de login, e entre nele. Se já tem outro usuário, ele serve.
2. Com ele aberto, abra **Upvo remote > Amigos**. Se aparecer **Usar na tela**, escolha. Se a página pedir, reinicie o PS5, carregue o jailbreak e o auxiliar, e entre no **Remote** mais uma vez.
3. Espere o aviso de que a tela dos amigos está pronta. Ele aparece sozinho, sem escolher mais nada.
4. Aperte **PS** e volte para o **seu** perfil. A página deve dizer **Tela pronta com o perfil Remote**.

Daí em diante, jogue na TV com o seu perfil. Os amigos não devem escolher nem o seu nem o Remote.

O PS5 aceita quatro controles: por exemplo, uma pessoa na TV e três a distância.

> [!TIP]
> Se o dono também for jogar a distância, deixe os amigos entrarem **antes** de clicar em Começar a jogar. O PS5 só
> atende um player direto por vez: se o dono abrir primeiro, os amigos veem o aviso de tela ocupada até ele fechar e abrir de novo.

## O que cada tela faz

### No computador

**Menu principal.** Tudo o que se usa no dia a dia: jogar no seu PS5, entrar no de um amigo, ver quem está nele e ligar o modo local. A imagem está no começo desta página.

**Tela.** Aparece no menu enquanto você joga. O jogo abre dentro do app, com um hub embaixo.

![Tela do jogo com o hub](docs/imagens/mac-tela.png)

| No hub | O que faz |
| --- | --- |
| **Tela**, **Controle** e **Som** | Ligam e desligam cada um, sem sair do jogo |
| **Qualidade** | Nitidez da imagem. Veja [Qualidade para os amigos](#qualidade-para-os-amigos) |
| **Ver controles** | Mostra as teclas e os botões |
| **Abrir em janela** | Passa o jogo para uma janela separada. O app lembra da escolha |
| **Tela cheia** | Só o jogo, com um botão pequeno no topo que abre o hub |
| **Sair** | Encerra a transmissão ou sai do PS5 do amigo |

**Meu PS5.** Conecta o app ao seu PS5 em três passos.

| 1. Encontrar | 2. Confiar | 3. Jogar |
| --- | --- | --- |
| ![Endereço do console](docs/imagens/mac-console-1-procurar.png) | ![Código da TV](docs/imagens/mac-console-2-codigo.png) | ![Pronto para jogar](docs/imagens/mac-console-3-pronto.png) |
| Digite o endereço que aparece na TV. **Iniciar auxiliar no PS5** envia e abre o programa do console | Digite os 6 números da TV. O PS5 lembra deste computador | **Começar a jogar** abre a tela do jogo. Dá para escolher um jogo que já abre junto |

- **Não está em casa? Configure de qualquer lugar:** conecta sem nunca ter estado na rede do PS5, com um código da página **Jogar fora de casa** do console.
- **Opções de perfil e conexão:** iniciar o auxiliar sozinho, restaurar a conta, portas, **Exportar diagnóstico** e esquecer conexões.

**Amigos.** Em cima, entre no PS5 de outra pessoa. Embaixo, cuide de quem está no seu.

![Tela Amigos](docs/imagens/mac-amigos.png)

- Os três botões ao lado de cada nome liberam ou bloqueiam **controle**, **teclado** e **mouse**.
- **Mostrar a tela para os amigos** decide se eles podem ver a imagem.

| Convite | Pedido de entrada |
| --- | --- |
| ![Código para o amigo](docs/imagens/mac-convite.png) | ![João quer entrar](docs/imagens/mac-pedido.png) |
| O código do próximo amigo, pronto para copiar | Aparece quando alguém quer entrar no seu PS5 |

| A pergunta ao entrar | Dentro do PS5 do amigo |
| --- | --- |
| ![Ver a tela ou só o controle](docs/imagens/mac-amigo-pergunta.png) | ![Controle funcionando](docs/imagens/mac-amigo-dentro.png) |
| **Só o controle** é para quem já vê a TV ou a imagem por outro meio | Use um controle ligado ao computador, ou o teclado com o app na frente. A tela pode ser ligada a qualquer hora |

#### Qualidade para os amigos

O dono escolhe, e vale para todos: em **Amigos**, no hub ou na página Amigos do PS5.

![Escolha da qualidade](docs/imagens/mac-qualidade.png)

| Opção | Imagem | Envio do dono, por amigo |
| --- | --- | --- |
| **Mínima** | 540p, 1,3 Mbps | uns 2 Mbps |
| **Recomendada** (padrão) | 720p, 3 Mbps | uns 4 Mbps |
| **Alta** | 720p, 6 Mbps, HEVC | uns 7 Mbps |
| **Excelente** | 1080p, 10 Mbps, HEVC | uns 11 Mbps |

Se a internet não aguentar, a qualidade baixa sozinha. O HEVC só é usado quando todos que estão vendo conseguem abrir.

**Só na sua tela.** Cada pessoa também escolhe, no próprio computador, entre **Leve** (540p a 30 quadros, para computador fraco), **Igual ao PS5** e **Mais nítida**. Isso não muda a imagem dos outros nem o uso de internet: o PS5 manda uma imagem só para todos.

**No seu próprio PS5,** jogando sozinho, o mesmo botão troca a imagem que vem do console, de 540p a 1080p, sem sair do jogo.

**Configurações > Imagem.** Para quando você joga sozinho: resolução, quadros, codec, taxa de bits, formato da imagem, som, vibração e gatilhos. Também tem reconexão automática e desligar o PS5 ao parar.

![Configurações de imagem](docs/imagens/mac-reproducao.png)

**Configurações > Controles.** Troque as teclas, mire com o mouse, confira se o controle foi reconhecido e mude o que cada botão faz.

![Configurações de controles](docs/imagens/mac-controles.png)

**Configurações > App.** Idioma, modo local e atualização. **Obter auxiliar do PS5** salva o arquivo `.elf` para você enviar por conta própria.

![Configurações do app](docs/imagens/mac-configuracoes.png)

### No PS5
Abra o ícone **Upvo remote** na tela inicial do console, com o auxiliar já em execução.

| Conexão local | Amigos |
| --- | --- |
| ![Endereço e código](docs/imagens/ps5-inicio.png) | ![Pedidos e convite](docs/imagens/ps5-amigos.png) |
| O endereço e o código para conectar o **seu** computador ou celular. Não passe esse código a ninguém | O código do **amigo**, quem pediu para entrar e quem está jogando. Aqui você permite, pausa, remove e liga ou desliga a tela para todos |

| Jogar fora de casa | Computadores confiáveis |
| --- | --- |
| ![Código para outra rede](docs/imagens/ps5-fora-de-casa.png) | ![Aparelhos salvos](docs/imagens/ps5-computadores.png) |
| Gera um código para conectar o **seu** computador que está em outra rede | Mostra quantos aparelhos entram sem código. **Esquecer computadores** tira o acesso de todos |

### No Android
<sub>As imagens do Android são ilustrações feitas com os textos, as cores e as medidas do app. Pode haver pequenas diferenças no celular.</sub>

| Início | Conectar meu PS5 | PS5 de um amigo |
| --- | --- | --- |
| ![Início no Android](docs/imagens/android-inicio.png) | ![Conectar no Android](docs/imagens/android-meu-ps5.png) | ![Entrar no PS5 de um amigo](docs/imagens/android-amigo.png) |
| Jogar, entrar no PS5 de um amigo, modo local, jogo fora de casa, imagem e **Procurar atualização** | O endereço e o código de 6 números que estão na TV | Seu nome e o código do amigo |

| A pergunta ao entrar | O controle na tela |
| --- | --- |
| ![Ver a tela ou só o controle](docs/imagens/android-pergunta.png) | ![Controle na tela do celular](docs/imagens/android-controle.png) |
| Escolha se quer ver o jogo no celular ou só controlar | Todos os botões do controle. Um controle ligado ao celular também funciona. Com a tela aberta, o jogo aparece atrás dos botões |

**Hub.** Toque no símbolo do Upvo, no topo, ou volte com o gesto do Android. Ali ficam a tela, os botões, a transparência e a saída.

![Hub do Android](docs/imagens/android-hub.png)

## Teclado e mouse
Estas são as teclas de fábrica no computador. Mude em **Configurações > Controles**.

| Tecla | Ação | Tecla | Ação |
| --- | --- | --- | --- |
| Setas | Botões direcionais | W A S D | Analógico esquerdo |
| Enter, Espaço ou clique | ✕ | I J K L | Analógico direito |
| Esc, Backspace ou clique direito | ○ | C / V | L3 / R3 |
| Z / X | □ / △ | O / R | Options / Create |
| Q / E | L1 / R1 | P | Botão PS |
| 1 / 3 | L2 / R2 | Tab ou clique do meio | Touchpad |

Durante o jogo: **M** microfone, **N** som, **B** formato da imagem, **T** miniplayer, **F** estatísticas, **F1** guia dos controles e **F2** solta o mouse.

## Problemas comuns

| O que acontece | O que fazer |
| --- | --- |
| O app não acha o PS5 | Confira se o auxiliar está aberto e se os dois estão na mesma rede. No Mac, veja **Ajustes do Sistema > Privacidade e Segurança > Rede Local** |
| Abri o ícone no PS5 e nada carrega | O auxiliar não está em execução. Abra o `.elf` de novo pelo Payload Manager |
| O código do amigo não funciona | Cada código vale uma vez e por pouco tempo. No PS5, em **Amigos**, escolha **Gerar novo código** |
| O código do amigo não aparece | O PS5 precisa de internet para criar o código |
| De longe, o código funciona mas não conecta | As duas internets não se ligaram direto. No roteador do PS5, ligue o **UPnP** ou abra a porta **UDP 41701** para o endereço do PS5. Se a operadora usa **CGNAT**, peça um IP público |
| O app do Windows baixa a atualização e volta na versão antiga | Até a 0.9.7 o Windows não deixava trocar a pasta. Baixe o zip da versão nova uma vez; daí em diante o botão funciona |
| O Windows pergunta se o Upvo remote pode usar a rede | Escolha **Sim**. É uma vez só, e o pedido aparece em nome do netsh, uma ferramenta do próprio Windows. Se você já disse não, entre no PS5 do amigo de novo e responda **Sim** |
| "O Windows protegeu o computador" | O app não tem assinatura digital. Se você baixou da [página oficial](https://github.com/devstoks/upvo-remote/releases/latest), escolha **Mais informações > Executar assim mesmo**. As atualizações pelo botão do app não passam por esse aviso |
| O antivírus apagou um arquivo | Não desligue o antivírus. Confira a soma SHA-256 na página da versão e envie o arquivo para [análise da Microsoft](https://www.microsoft.com/wdsi/filesubmission) |
| Os amigos só conseguem entrar depois que o dono abre o app no computador | Atualize o auxiliar do PS5 para a 0.10.2: antes, ele podia ficar fora do ar depois do Modo Repouso |
| "O dono está usando a tela direto deste PS5" | O dono escolhe **Sair** no hub e depois **Começar a jogar** de novo |
| O controle do amigo parece atrasado | Quase sempre é a imagem que chega tarde. Use a 0.9.9 ou mais nova nos dois lados, o PS5 no cabo e Wi-Fi de 5 GHz ou cabo no amigo. Pause downloads e envios na casa do dono |
| A tela demora para abrir | [Prepare um perfil só para ela](#preparar-o-perfil-da-tela-uma-vez): assim ela já fica aberta enquanto houver amigos na sala. O **Registro** do PS5 mostra quanto cada etapa levou |
| A tela do amigo não abre | O controle continua funcionando. No PS5, abra **Registro** logo depois: ele diz em que passo parou. Se o auxiliar fechar por causa da tela, na próxima vez ele abre com ela desligada; ligue de novo em Amigos |
| Meu controle desliga quando um amigo abre a tela, ou a tela cai quando eu entro na TV | A tela está usando o seu perfil. [Prepare um perfil só para ela](#preparar-o-perfil-da-tela-uma-vez) |
| Aparece um jogador que ninguém controla | É o controle que o Uso Remoto cria. A partir da 0.9.5 ele fica com um dos amigos. Atualize o auxiliar do PS5 |
| O jogo não separa os jogadores | Cada pessoa precisa apertar **PS** e escolher um perfil diferente |
| A imagem trava ou perde qualidade | Sozinho, diminua a taxa de bits em **Configurações > Imagem**. Com amigos, volte a qualidade para **Recomendada** ou **Mínima**. Cabo ou Wi-Fi de 5 GHz também ajudam |
| "Uso remoto conectado" fica na tela | É um aviso do próprio PS5. Para tirar dos jogos, abra no console **Configurações > Sistema > Uso remoto** e ligue **Ocultar status de conexão do Uso remoto**. Segundo a Sony, ele aparece quando há outro usuário conectado: jogando sozinho, sair dos outros perfis deve tirá-lo também da tela inicial |
| A imagem dos amigos está pixelada | O dono pode escolher **Alta** ou **Excelente** em [Qualidade para os amigos](#qualidade-para-os-amigos), se tiver envio de sobra |
| O app não se atualiza no Mac | Ele precisa estar na pasta Aplicativos |

Se não resolver, [abra uma issue](https://github.com/devstoks/upvo-remote/issues) com uma foto da página **Registro** do PS5 ou com o arquivo de **Meu PS5 >
Opções de perfil e conexão > Exportar diagnóstico**. Leia o arquivo antes de publicar e **nunca** poste o código de 6 números.

## Como funciona

```mermaid
flowchart LR
  subgraph PS5
    U[Uso Remoto do PS5]
    H[Auxiliar do Upvo remote]
  end
  D[App do dono] <-- "imagem e controles" --> U
  D <-- "pareamento e aprovação" --> H
  H <-- "tela para todos" --> U
  A1[Amigo 1] <-- "controle próprio e tela" --> H
  A2[Amigo 2] <-- "controle próprio e tela" --> H
  S[(Servidor Orbit Link)] -. "só apresenta os aparelhos" .- H
  S -.- A1
  S -.- A2
```

- **O auxiliar** lê o perfil aberto e obtém o PIN do Uso Remoto dentro do console. Por isso não é preciso entrar na PSN.
- **Cada amigo** vira um controle virtual que o PS5 enxerga como um DualSense separado.
- **A tela para todos** existe porque o Uso Remoto atende um aparelho só: o auxiliar é esse aparelho e repassa o vídeo (720p ou 1080p, 60 quadros) a quem quiser ver.
- **O Orbit Link** apresenta os aparelhos uns aos outros. Depois disso, imagem e comandos vão direto e cifrados entre eles.

Detalhes do modo com amigos em [docs/SALA.md](docs/SALA.md) e do protocolo em [protocol.md](source/orbit-play-0.8.1/ps5/docs/protocol.md).

## Privacidade e segurança
- O projeto não tem conta, anúncio nem coleta de dados. O app só pergunta ao GitHub qual é a versão mais nova, e dá para desligar isso no computador.
- Pareamentos e chaves ficam no seu aparelho e no seu PS5.
- **Código de 6 números** dá acesso de dono. **Código de amigo** só permite *pedir* para entrar. Não confunda os dois.
- Na rede de casa, a comunicação com o auxiliar usa HTTP sem criptografia. Use uma rede em que você confia.
- Quem pareou direto na sua rede local guarda a chave do Uso Remoto, e removê-lo da lista de amigos não apaga essa chave.
- Fora de casa, o app usa por enquanto o servidor público do Orbit Link (`link.orbitplay.dev`), que não é mantido por este projeto.
- As atualizações vêm deste repositório e só são instaladas se o arquivo bater com o tamanho e a soma SHA-256 publicados.

## O que foi testado

| | Situação |
| --- | --- |
| Jogar do Mac e do Android, em casa e fora | Funcionou em um PS5 14.23 com ElNino |
| Três amigos ao mesmo tempo, dois de outro estado | Funcionou no mesmo PS5, no Wi-Fi. Veja [Latência](#latência) |
| Amigos entrando pelo Mac, Windows e celular, com a tela para todos | Funcionou no mesmo PS5 |
| As quatro qualidades e a tela dentro do app, da 0.10.0 e da 0.11.0 | Testes simulados. HEVC e 1080p para os amigos ainda falta confirmar no console |
| Volta do PS5 à internet depois de perder a rede e pergunta do Firewall, da 0.10.2 | Testes simulados; falta confirmar no console e no Windows |
| Ligação de longe | Depende da rede de cada um. Algumas operadoras bloqueiam a ligação direta |
| Outros firmwares | Não testados por este projeto |

## Para quem desenvolve

| Pasta | O que tem |
| --- | --- |
| `source/orbit-play-0.8.1/app` | App do computador (Python e Qt) |
| `source/orbit-play-0.8.1/ps5` | Auxiliar do PS5 (C) |
| `source/orbit-play-0.8.1/link` | Orbit Link (Rust) |
| `source/orbit-android` | App Android, como mudanças sobre o Momiji |
| `source/chiaki` | Biblioteca de Remote Play usada na tela para todos |
| `source/vpad` | Controles virtuais |
| `source/brand` | Marca e ícones |
| `docs`, `logs` | Documentação e registros de build e teste |

```sh
./build-mac.sh                                        # auxiliar do PS5, com o Docker aberto
./source/orbit-android/build-apk.sh --instalar        # APK, instalando antes o que falta pelo Homebrew
make -C source/orbit-play-0.8.1/ps5 test              # testes do auxiliar, sem console
make -C source/orbit-play-0.8.1/ps5 test-screen       # o receptor de vídeo real, com verificação de memória
./publicar.sh                                         # publica a versão atual no GitHub
```

- Os apps de Mac e Windows são montados por [`app/tools/repack.py`](source/orbit-play-0.8.1/app/tools/repack.py) a partir das versões oficiais do Orbit Play 0.8.1, que trazem o motor de vídeo já compilado.
- A chave que assina o APK fica em `~/.orbit-mobile`, fora do repositório. Sem ela, o Android recusa atualizar o app: guarde uma cópia.
- A tag `original-0.8.1` guarda o Orbit Play sem alterações, para comparação.

## Créditos e licenças
O Upvo remote só existe por causa destes projetos: **Orbit Play** (saawant12), **Momiji** (Yazan Jarrar), **Chiaki** (Florian Märkl),
**chiaki-ng** (Street Pea), **chiaki-py** (Rothen), **PS5 Payload SDK** (John Törnblom e colaboradores) e **ps5-wireless-pads**
(AngelLopezTorres, X-F1REBALL-X e sinfiltros). A lista completa, com o uso e a licença de cada um, está em [CREDITS.md](CREDITS.md).
O caminho até o firmware 14.23 veio do trabalho de EchoStretch no SDK. Nenhum desses autores endossa esta versão.

O código segue as licenças dos projetos de origem: os apps são **AGPL-3.0**; o auxiliar e o motor do Orbit Link são
**GPL-3.0-or-later**, e a biblioteca Chiaki dentro do auxiliar é **AGPL-3.0**. O texto está em [LICENSE](LICENSE) e nas pastas de cada parte.

"PlayStation", "PS5" e "DualSense" são marcas da Sony Interactive Entertainment, que não tem vínculo com este projeto.
Use somente em um console seu e respeite as leis do seu país.

## Acompanhe
- **YouTube:** [@o.theeus](https://www.youtube.com/@o.theeus)
- **X:** [@distopkis](https://x.com/distopkis)
- **Problemas e ideias:** [issues](https://github.com/devstoks/upvo-remote/issues)
