# Jogar no PS5 de um amigo

Quem visita digita o nome e o endereço (mesma rede) ou um código de amigo (outro lugar). O PS5 mostra quem
pediu, alguém aprova, e o visitante ganha um controle que o PS5 vê como um DualSense próprio.

| Parte | Onde está |
| --- | --- |
| Pedidos, aprovação, permissões e controles, conferidos no PS5 | `ps5/payload/room.c`, `source/vpad/` |
| Página do PS5 (Permitir, Recusar, Pausar, Remover, código) | `ps5/web/friends.html` |
| Computador: visita e lista de amigos do dono | `app/orbit_play/friends.py`, `window.py` |
| Android: visita e controle na tela | `orbit/OrbitFlow.kt`, `RoomChannel.kt`, `PadActivity.kt`, `PadView.kt` |
| Portas do PS5 vistas pela rede dos amigos | `link/crates/link-core/src/reach.rs` |

## Protocolo (porta 34179)
- `POST /v1/room/ask` com `X-Upvo-Name` (UTF-8 em %XX) devolve um `ticket`. `GET /v1/room/me` diz `waiting` ou `in`; 404 é recusado ou removido.
- `POST /v1/room/play` vira uma conexão de controle: 12 bytes por mudança para o PS5 e 4 bytes de estado de volta.
- Aparelhos de confiança: `GET /v1/room`, `POST /v1/room/<id>/allow|remove|permit-0..7` (1 controle, 2 teclado, 4 mouse).
- O ticket aprovado só abre estado, pareamento e transmissão. Vale até sair, ser removido ou o helper fechar.

## Limites
- **Imagem para um por vez.** Os demais jogam com controle olhando a TV. Vários ao mesmo tempo exige que o helper repasse o vídeo; não está feito.
- Três amigos por vez; com o dono, os quatro jogadores do PS5.
- "Teclado" e "mouse" são declarados pelo app do visitante. Tirar tudo, ou remover, vale para qualquer app.
- Na mesma rede, quem já pareou guarda a chave do Uso Remoto do PS5, e remover não a apaga. De longe, o PS5 fecha as portas.
- Os apps de rede de casa usam HTTP sem criptografia; de longe tudo passa cifrado pelo Orbit Link.
- Contas de dono em vários aparelhos: hoje dono é quem tem o código de confiança do PS5.

## Não testado em PS5 real (exp4)
Aprovação na página do console, transmissão de um amigo junto com o dono jogando na TV, e o helper mantendo
credenciais elevadas enquanto há controles virtuais.
