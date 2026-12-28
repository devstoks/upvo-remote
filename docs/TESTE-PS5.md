# Teste no PS5 14.23

Antes: PS5 ligado e logado no perfil, ElNino carregado, Payload Manager aberto.

## 1. Orbit Play
1. Envie `releases/orbit-play-0.8.1-fw14-exp1.elf` pelo Payload Manager e execute.
2. Esperado: aviso `Orbit Play 0.8.1 fw14-exp1: starting on firmware 14.23` e, logo depois,
   outro com o código de 6 dígitos e o IP.
3. No Mac, app **0.8.1**: Console setup, digite só o IP, **Find console**, digite o código.

Não use **Start helper on PS5** nem **Start the helper by itself on the PS5**: os dois
enviam o helper oficial embutido no app, que não funciona no 14.23.

## 2. Se não aparecer o segundo aviso: sonda
Execute `releases/orbit-sonda-1.elf`. Ela só lê e grava `/data/orbit-probe.txt`.

## 3. Pareamento
Se o app oferecer **Set up Remote Play**, use um perfil sem saves importantes: criar um ID
de conta pode deixar saves existentes inacessíveis. Depois reinicie o PS5, recarregue o
ElNino e o helper, e só então pareie.

## O que mandar de volta
- Quais avisos apareceram na tela (texto).
- `/data/orbit-play/helper.log` e, se rodou a sonda, `/data/orbit-probe.txt`.
- Se o app falhou: mensagem exata e o arquivo de **Export diagnostics**.
Não envie o código de 6 dígitos nem `trust-code.txt`.
