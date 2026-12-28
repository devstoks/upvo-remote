# Sala: jogar junto pelo Upvo remote

Objetivo: amigos em qualquer aparelho entram no PS5 do dono pela internet, cada um com um controle
que o PS5 reconhece como DualSense, como se estivessem no sofá. O PS5, com o helper aberto, é quem manda.

## Contas
Só um nome, guardado no próprio aparelho ("Stoks", "Batata"). O nome não prova quem é: cada aparelho
também tem uma chave secreta própria, e é ela que o PS5 confere. Assim ninguém entra dizendo "sou o Stoks".

| Papel | Entra | Pode |
| --- | --- | --- |
| Dono | direto | tudo: aprovar, mudar permissões, expulsar, escolher outros donos |
| Jogador | pede, e um dono aprova | só o que o dono liberar: controle, teclado, mouse |

As permissões são conferidas no PS5, nunca só no app de quem entrou.

## Etapas
1. **Controles virtuais no 14.23** (`releases/upvo-sonda-3.elf`): sem isso não há sala.
2. **Sala no helper**: nomes, papéis, pedidos, permissões, expulsar.
3. **Telas**: conta, pedido de entrada, ícones das pessoas com permissões, no Mac, Windows e Android.
4. **Entrada dos amigos**: controle, teclado e mouse de cada um viram um controle próprio.
5. **Vídeo para vários**: a definir com o resultado da sonda. Preferência: o helper recebe a imagem do
   Uso Remoto dentro do próprio PS5 e a repassa sem recodificar.

## Limites conhecidos
- Jogar junto de verdade só em jogos com multijogador local. Nos outros, dá para revezar o controle.
- O jogo só enxerga o controle ligado ao perfil certo; os amigos precisam de um perfil ou de convidado.
- Cada amigo assistindo gasta o upload do dono: a 10 Mbps, três amigos pedem uns 30 Mbps.
