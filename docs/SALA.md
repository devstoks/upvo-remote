# Jogar no PS5 de um amigo

Quem visita digita o nome e o código de amigo, que funciona de qualquer internet (o endereço do PS5 só serve sem internet, na mesma rede). O PS5 mostra quem
pediu, alguém aprova, e o visitante ganha um controle que o PS5 vê como um DualSense próprio.
Ao entrar, escolhe entre ver a tela e usar só o controle.

| Parte | Onde está |
| --- | --- |
| Pedidos, aprovação, permissões e controles, conferidos no PS5 | `ps5/payload/room.c`, `source/vpad/` |
| Página do PS5 (Permitir, Recusar, Pausar, Remover, código) | `ps5/web/friends.html` |
| Tela para todos, dentro do PS5 | `ps5/payload/relay.c`, `relay_chiaki.c`, `source/chiaki/` |
| Tela para todos, em quem assiste | `app/orbit_play/screen.py`, `orbit/RoomScreen.kt`, `ScreenPlayer.kt` |
| Computador: visita e lista de amigos do dono | `app/orbit_play/friends.py`, `window.py` |
| Android: visita e controle na tela | `orbit/OrbitFlow.kt`, `RoomChannel.kt`, `PadActivity.kt`, `PadView.kt` |
| Portas do PS5 vistas pela rede dos amigos | `link/crates/link-core/src/reach.rs` |

## Protocolo (porta 34179)
- `POST /v1/room/ask` com `X-Upvo-Name` (UTF-8 em %XX) devolve um `ticket`. `GET /v1/room/me` diz `waiting` ou `in`; 404 é recusado ou removido.
- `POST /v1/room/play` vira uma conexão de controle: 12 bytes por mudança para o PS5 e 4 bytes de estado de volta.
- Aparelhos de confiança: `GET /v1/room`, `POST /v1/room/<id>/allow|remove|permit-0..7` (1 controle, 2 teclado, 4 mouse).
- O ticket aprovado só abre estado, pareamento e transmissão. Vale até sair, ser removido ou o helper fechar.

## Tela para todos
O Uso Remoto do PS5 atende um aparelho por vez. Por isso o helper é esse aparelho: conecta no próprio console, recebe
o vídeo (60 quadros; H.264 em 720p a 3 Mbps, ou HEVC quando o dono pede mais) e o som (Opus) e repassa os mesmos dados a cada um, sem recomprimir.
- `POST /v1/room/watch` com o ticket devolve registros: 1 byte de tipo, 4 de tamanho, dados. `S` estado, `H` cabeçalho,
  `V` imagem, `I` formato do som, `A` som. Quem entra começa sempre numa imagem inteira.
- `POST /v1/room/screen-0|1` (dono) desliga ou liga. Ligada por padrão.
- O PS5 desliga o controle do perfil em que o Uso Remoto entra e encerra o Uso Remoto quando esse perfil é retomado na TV. Por isso a tela prefere um perfil já pareado que não esteja na frente (`screen-profile`, `screen-key`).
- Se o perfil da tela é o mesmo da TV, ela só abre quando um amigo pede para ver, e não reabre sozinha depois que o PS5 a encerra.
- O Uso Remoto traz um controle próprio, um dos quatro do PS5. Quem o usa é o aparelho do dono ou, sem ele, o primeiro amigo; os demais têm controles virtuais. Se a tela abre depois, essa pessoa troca o controle virtual por ele.
- Se o PS5 encerra a transmissão, o helper abre outra até 4 vezes seguidas; quem assiste recebe o estado 1 e depois 2, com um cabeçalho novo.
- Se o PS5 não aceitar a conexão dele mesmo, o app cai para a imagem direta, que é uma pessoa por vez.

## Limites
- Cada pessoa de longe vendo a tela usa uns 4 Mbps de **envio** da internet do dono: três amigos, uns 12 Mbps. Na qualidade Mínima são uns 2 por pessoa, na Alta uns 7 e, na Excelente, uns 11.
- `POST /v1/room/quality-0|1|2|3` (dono) escolhe Recomendada (3000 kbps, 720p), Alta (6000 kbps, 720p), Excelente (10000 kbps, 1080p) ou Mínima (1300 kbps, 540p). O aparelho que abre HEVC manda `X-Upvo-Video: hevc`; se alguém não mandar, todos recebem H.264.
- A imagem e o som vão em UDP, na porta 34179 do auxiliar, com pedaços de sobra (Reed-Solomon) que refazem os perdidos;
  o que ainda faltar é pedido de novo por até 200 ms. Se o UDP não passar, a conexão TCP carrega a tela como antes.
- Quando a conexão de pelo menos metade de quem vê enche, o auxiliar avisa o PS5. Se não bastar, a tela reabre com
  menos qualidade: 10000, 6000, 3000, 2000, 1300 ou 900 kbps, a partir da qualidade escolhida. A escolha fica guardada em `screen-quality` e volta a subir
  depois de 5 minutos sem problema, na próxima vez que a tela abrir.
- De longe, a conexão é direta entre as duas redes. Algumas (CGNAT dos dois lados, redes de empresa) não deixam.
- Três amigos por vez; com o dono, os quatro jogadores do PS5.
- "Teclado" e "mouse" são declarados pelo app do visitante. Tirar tudo, ou remover, vale para qualquer app.
- Na mesma rede, quem já pareou guarda a chave do Uso Remoto do PS5, e remover não a apaga. De longe, o PS5 fecha as portas.
- Os apps de rede de casa usam HTTP sem criptografia; de longe tudo passa cifrado pelo Orbit Link.
- Contas de dono em vários aparelhos: hoje dono é quem tem o código de confiança do PS5.

## Não testado em PS5 real (0.9.2)
Quatro jogadores ao mesmo tempo, a tela com um perfil que não está na frente na TV e a volta automática. Aprovação na página do console, transmissão de um amigo junto com o dono jogando na TV, e o helper mantendo
credenciais elevadas enquanto há controles virtuais.
