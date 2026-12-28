# Auditoria: Orbit Play 0.8.1 no firmware 14.23

## Causa comprovada
O ELF oficial usa o PS5 Payload SDK v0.43, cuja tabela de firmwares termina no 13.60.
Em firmware desconhecido, `__kernel_init` (`crt/kernel.c`) devolve `-ENOSYS` antes do
`main()`: sem notificação, sem log, sem porta 34179.

Prova: `logs/emulacao-firmware.log`. O início real de cada ELF roda em emulador com o
console respondendo cada firmware. No 14.23 o oficial é recusado com -78 (ENOSYS) e a
`fw14-exp1` segue. A emulação não simula o kernel do PS5: não prova o resto da partida.

## O que mudou
| Arquivo (em `source/orbit-play-0.8.1/ps5`) | Mudança |
| --- | --- |
| `tools/Dockerfile.sdk` | SDK v0.50 oficial e runtime recompilado do commit oficial `dfcd88c` (14.23 entrou em `6dfb63e`; nenhuma release o inclui: a v0.50 para no 14.22) |
| `payload/main.c` | Só em build experimental: notificação e log desde o primeiro passo |
| `tools/build-payload.sh`, `Makefile` | Nome da build (`SF_BUILD`) |

Os offsets de kernel do 14.x vêm do SDK oficial. Nenhum foi criado aqui.
`git diff original-0.8.1 -- source/orbit-play-0.8.1` mostra tudo.

## Dependências de firmware
| Item | Situação no 14.23 |
| --- | --- |
| Offsets de kernel do SDK | Resolvido pelo SDK oficial |
| 154 símbolos importados do console | Mesma lista do oficial. Existência no 14.23: a testar com a sonda |
| Chaves de registro de usuário (`sceRegMgr`) | Fixas no código; a testar |
| Servidor HTTP 34179, PIN, trust code | Sem offsets; a testar |
| Reparo ao vivo da conexão (`live_ps5.c`) | **Só 13.60.** Fora dele, liga só a permissão de Remote Play |
| App do Mac | Não bloqueia por firmware; exige helper versão `0.8.1` (mantida) |
| Vídeo, áudio, DualSense | Ficam no app e no serviço nativo do PS5; a testar |

### O que falta para o reparo ao vivo no 14.23
Do `SceShellCore` 14.23: assinatura de 16 bytes e sua posição (13.60: `0x91e84`), objeto
gerenciador NP (`0x1550d50`), vtable (`0x1448830`), e conferência dos campos internos do
objeto. Exige um dump do módulo. Consequência sem ele: depois de configurar a conta é
preciso reiniciar o PS5 antes de parear.

## Compilação
No Mac M1: Docker Desktop aberto, `./build-mac.sh fw14-exp2`. As imagens base têm versão
arm64. **Essa rota não foi testada**: a `fw14-exp1` foi compilada fora do Docker, com
clang 19.1.1 e Rust 1.97.1 em vez de 1.95 (só o Orbit Link, "jogar fora de casa", usa Rust).

## Testes feitos sem console
- 102 testes do helper: mesmo resultado no original e no port (1 pulado em ambos).
- 86 testes do serviço do app: passam (app sem alterações).
