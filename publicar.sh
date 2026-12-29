#!/bin/bash
# Publica a versão atual do Upvo remote no GitHub. Depois disso, os apps acham a versão
# nova sozinhos pelo botão "Procurar atualização". Rode no Mac:
#   ./publicar.sh
# A chave que assina o APK (~/.orbit-mobile) nunca é enviada: guarde uma cópia dela.
set -euo pipefail
cd "$(dirname "$0")"
REPO=devstoks/upvo-remote          # o mesmo que está dentro dos apps
VERSION=$(cat source/orbit-play-0.8.1/VERSION); TAG=v$VERSION
MAC=releases/UPVORemote-$VERSION-macos-arm64.zip
WIN=releases/UPVORemote-$VERSION-windows-x64.zip
APK=releases/UPVORemote-$VERSION-android.apk
ELF=releases/upvo-remote-helper-$VERSION.elf

falta() { echo "ERRO: $*" >&2; exit 1; }
command -v git >/dev/null || falta "instale o git: xcode-select --install"
command -v gh >/dev/null || falta "instale o GitHub CLI: brew install gh"
gh auth status >/dev/null 2>&1 || falta "entre na sua conta do GitHub: gh auth login"
for f in "$MAC" "$WIN" "$ELF"; do [ -f "$f" ] || falta "não achei $f"; done
LC_ALL=C grep -aqF "\"version\":\"$VERSION\"" "$ELF" || falta "o arquivo do PS5 não se apresenta como $VERSION"
[ -z "$(git status --porcelain --untracked-files=no)" ] || falta "há mudanças sem commit; veja com: git status"
grep -q "versionName \"$VERSION\"" source/orbit-android/momiji.patch || falta "a versão do Android não é $VERSION"
gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1 && falta "a versão $VERSION já está publicada"

if [ "$(uname -s)" = Darwin ]; then
  echo "== Conferindo o app do Mac"
  T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
  ditto -x -k "$MAC" "$T"
  codesign --verify "$T/Upvo remote.app" || falta "o macOS não aceitou a assinatura do app"
fi

if [ ! -f "$APK" ]; then
  echo "== Gerando o APK (demora na primeira vez)"
  source/orbit-android/build-apk.sh
  [ -f "$APK" ] || falta "o APK não saiu em $APK"
fi

python3 - "$VERSION" "$MAC" "$WIN" "$APK" "$ELF" > releases/release.json <<'P'
import hashlib, json, pathlib, sys
files = [pathlib.Path(name) for name in sys.argv[2:]]
print(json.dumps({'product': 'Upvo remote', 'version': sys.argv[1], 'artifacts': [
    {'file': f.name, 'bytes': f.stat().st_size, 'sha256': hashlib.sha256(f.read_bytes()).hexdigest()} for f in files]}, indent=2))
P

echo
echo "Vou publicar em https://github.com/$REPO (repositório PÚBLICO: código e histórico ficam visíveis):"
for f in "$MAC" "$WIN" "$APK" "$ELF"; do echo "  $(basename "$f")"; done
printf 'Publicar a versão %s? [s/N] ' "$VERSION"; read -r R
case $R in s|S|sim) ;; *) echo "Nada foi publicado."; exit 1;; esac

gh auth setup-git
gh repo view "$REPO" >/dev/null 2>&1 || gh repo create "$REPO" --public --description "Upvo remote: Remote Play próprio para PS5, com amigos de qualquer internet"
git push "https://github.com/$REPO.git" HEAD:refs/heads/main
NOTAS=docs/versoes/$VERSION.md; [ -f "$NOTAS" ] || falta "faltam as notas em $NOTAS"
# Rascunho até tudo subir, para nenhum app achar uma versão pela metade
gh release create "$TAG" --repo "$REPO" --target "$(git rev-parse HEAD)" --title "Upvo remote $VERSION" --notes-file "$NOTAS" --draft \
  "$MAC" "$WIN" "$APK" "$ELF" releases/release.json
gh release edit "$TAG" --repo "$REPO" --draft=false --latest
echo "Pronto: https://github.com/$REPO/releases/tag/$TAG"
