# Receptor do Uso Remoto (só no helper do PS5)
Biblioteca Chiaki do Momiji 1.2.1 (`bcd9cdef`, AGPL-3.0-only com exceção do OpenSSL), sem decodificadores e sem PSN.
Mudanças: `thread.c` e `takion.c` para o PS5, `remote-stubs.c`, `protobuf/takion.pb.*` já gerados.
Junto: Mbed TLS 2.28.10, nanopb, Jerasure e GF-Complete, cada um com sua licença em `third-party/`.

## Mudanças na biblioteca feitas pelo Upvo remote (0.9.1)
- `src/rpcrypt.c`: espaço para o SHA-256 inteiro na versão com Mbed TLS (gravava 32 bytes em 16).
- `src/ecdh.c`: `chiaki_ecdh_set_local_key` não troca mais a chave que acabou de carregar.
- `src/thread.c`: threads com 1 MB de pilha.
