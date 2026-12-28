# UPVO Remote para Android (beta)
Cliente Android para o helper do Orbit Play, em casa ou fora. Funcionou no celular do autor em 28/12/2026, ainda com o nome Orbit Mobile.

- Base: [Momiji](https://github.com/yazanj082/momiji) 1.2.1 (AGPL-3.0), que traz vídeo, áudio, controles, toque e super resolução.
- `overlay/`: a camada Orbit (pareamento, sessão, tela). `momiji.patch`: os encaixes no Momiji.
- `../orbit-play-0.8.1/link/crates/link-android`: Orbit Link embutido no app. Sem VPN.
- `tests/run.sh`: o cliente contra o helper e o servidor reais, em redes separadas (Linux, root).
- `build-apk.sh`: gera o APK.

## Limites conhecidos
- Fora de casa a conexão é direta. O servidor público do Orbit Link não retransmite: se a operadora e o
  roteador de casa bloquearem, não conecta. Saída: servidor próprio com relay (`../orbit-play-0.8.1/link`).
- O PS5 precisa ficar ligado, com jailbreak e helper carregados. Não acorda do repouso.
- O perfil precisa ter o Uso Remoto já configurado (pelo app do Mac).
- Só ARM (64 e 32 bits).
