# Upvo remote
Jogue no seu PS5 desbloqueado, ou no de um amigo, pelo computador ou pelo Android, em casa ou fora, sem PSN.

**Status: beta.** Versões anteriores testadas em um PS5 14.23 (ElNino), um MacBook Air M1 e um celular Android. A 0.9.0 passou nos testes simulados e falta testar no console.

- `releases/`: helper do PS5 (`.elf`), app Android (`.apk`) e apps de Mac e Windows (`.zip`)
- `source/orbit-play-0.8.1/app/orbit_play/window.py` e `widgets.py`: interface nativa do computador (Qt, sem navegador)
- `source/orbit-play-0.8.1/app/tools/repack.py`: monta os apps de Mac e Windows a partir das versões oficiais do Orbit Play 0.8.1
- `source/orbit-play-0.8.1/`: app de computador, helper e Orbit Link (tag Git `original-0.8.1` = original intacto)
- `source/chiaki/`: biblioteca de Remote Play que roda dentro do helper, para mostrar a tela a todos
- `source/orbit-android/`: app Android; `./source/orbit-android/build-apk.sh` gera o APK
- `source/brand/make.py`: gera a marca e os ícones
- `publicar.sh`: publica a versão no GitHub; os apps acham a atualização sozinhos
- `docs/`: auditoria, testes no PS5 e como funciona o jogo com amigos (`SALA.md`)
- [CREDITS.md](CREDITS.md): projetos em que se baseia e licenças

Não inclui jailbreak nem jogos. Jogar fora de casa usa, por enquanto, o servidor público do Orbit Link.
Sem vínculo com a Sony Interactive Entertainment.
