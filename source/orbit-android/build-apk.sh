#!/bin/bash
# Gera o APK do Upvo remote (Android 7+, ARM de 64 e 32 bits). Mac ou Linux.
#   ./build-apk.sh              verifica o que falta e compila
#   ./build-apk.sh --instalar   no Mac, instala antes o que falta pelo Homebrew
# Resultado: releases/UPVORemote-<versão>-android.apk na raiz do projeto.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../.." && pwd)
WORK=${ORBIT_ANDROID_WORK:-$HERE/.work}; SRC=$WORK/momiji
MOMIJI=https://github.com/yazanj082/momiji.git
COMMIT=bcd9cdef1427b9ad1303b20373dec4d7406c96fe
NDK=26.1.10909125
KEYS=$HOME/.orbit-mobile
MAC=; [ "$(uname -s)" = Darwin ] && MAC=1

if [ "${1:-}" = --instalar ] && [ -n "$MAC" ]; then
  command -v brew >/dev/null || { echo "Instale o Homebrew primeiro: https://brew.sh"; exit 1; }
  brew install openjdk@17 protobuf cmake python@3.12 rustup
  brew install --cask android-commandlinetools
fi
if [ -n "$MAC" ] && command -v brew >/dev/null; then
  B=$(brew --prefix)
  export PATH="$B/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
  [ -d "$B/opt/openjdk@17" ] && export JAVA_HOME="$B/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home"
fi
if [ -z "${ANDROID_HOME:-}" ]; then
  for d in "$HOME/Library/Android/sdk" "$HOME/Android/Sdk" "${B:-/nada}/share/android-commandlinetools"; do
    [ -d "$d" ] && export ANDROID_HOME=$d && break
  done
fi
FALTA=
for c in git python3 protoc rustup cargo; do command -v $c >/dev/null || FALTA="$FALTA $c"; done
[ -n "${ANDROID_HOME:-}" ] || FALTA="$FALTA android-sdk"
"${JAVA_HOME:+$JAVA_HOME/bin/}java" -version >/dev/null 2>&1 || FALTA="$FALTA java17"
[ -z "$FALTA" ] || { echo "Falta instalar:$FALTA"; [ -n "$MAC" ] && echo "Rode: $0 --instalar"; exit 1; }

SDKM=$(command -v sdkmanager || ls "$ANDROID_HOME"/cmdline-tools/*/bin/sdkmanager 2>/dev/null | tail -1 || true)
if [ ! -d "$ANDROID_HOME/ndk/$NDK" ] || [ ! -d "$ANDROID_HOME/platforms/android-36" ] || [ ! -d "$ANDROID_HOME/cmake/3.22.1" ]; then
  [ -n "$SDKM" ] || { echo "sdkmanager não encontrado em $ANDROID_HOME"; exit 1; }
  echo "Baixando o NDK e a plataforma do Android. Se o Google pedir, leia e aceite as licenças."
  "$SDKM" --sdk_root="$ANDROID_HOME" "platform-tools" "platforms;android-36" "build-tools;35.0.0" "ndk;$NDK" "cmake;3.22.1"
fi

echo "== Código do Momiji"
[ -d "$SRC/.git" ] || git clone "$MOMIJI" "$SRC"
git -C "$SRC" cat-file -e "$COMMIT" 2>/dev/null || git -C "$SRC" fetch origin
git -C "$SRC" checkout -q -f "$COMMIT"
git -C "$SRC" submodule update --init --recursive
git -C "$SRC" apply "$HERE/momiji.patch"
rm -rf "$SRC/android/app/src/main/java/com/metallic/chiaki/orbit"
cp -R "$HERE/overlay/." "$SRC/"

echo "== Orbit Link para Android"
rustup toolchain list | grep -q . || rustup default stable
rustup target add aarch64-linux-android armv7-linux-androideabi
BIN=$(echo "$ANDROID_HOME/ndk/$NDK/toolchains/llvm/prebuilt/"*/bin)
( cd "$ROOT/source/orbit-play-0.8.1/link"
  export CC_aarch64_linux_android="$BIN/aarch64-linux-android24-clang" AR_aarch64_linux_android="$BIN/llvm-ar"
  export CC_armv7_linux_androideabi="$BIN/armv7a-linux-androideabi24-clang" AR_armv7_linux_androideabi="$BIN/llvm-ar"
  export CARGO_TARGET_ARMV7_LINUX_ANDROIDEABI_LINKER="$BIN/armv7a-linux-androideabi24-clang"
  export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$BIN/aarch64-linux-android24-clang"
  # Páginas de 16 KB, exigidas por celulares novos
  export CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS="-C link-arg=-Wl,-z,max-page-size=16384"
  export CARGO_TARGET_DIR="$WORK/link-target" ORBIT_LINK_PUBLIC_SERVER=https://link.orbitplay.dev
  cargo build --release --locked -p link-android --target aarch64-linux-android --target armv7-linux-androideabi )
JNI="$SRC/android/app/src/main/jniLibs"; mkdir -p "$JNI/arm64-v8a" "$JNI/armeabi-v7a"
cp "$WORK/link-target/aarch64-linux-android/release/liborbit_link.so" "$JNI/arm64-v8a/"
cp "$WORK/link-target/armv7-linux-androideabi/release/liborbit_link.so" "$JNI/armeabi-v7a/"

echo "== APK"
# A mesma chave em toda build, senão o Android recusa atualizar o app. Guarde a pasta ~/.orbit-mobile.
if [ ! -f "$KEYS/key.jks" ]; then
  mkdir -p "$KEYS"; chmod 700 "$KEYS"
  python3 -c "import secrets; print(secrets.token_hex(16))" > "$KEYS/password"; chmod 600 "$KEYS/password"
  "${JAVA_HOME:+$JAVA_HOME/bin/}keytool" -genkeypair -keystore "$KEYS/key.jks" -alias orbit -keyalg RSA -keysize 3072 -validity 10000 \
    -dname "CN=Upvo remote" -storepass:file "$KEYS/password" -keypass:file "$KEYS/password"
fi
PW=$(cat "$KEYS/password")
printf 'sdk.dir=%s\nchiakiKeystore=%s\nchiakiKeystorePW=%s\nchiakiKeyAlias=orbit\nchiakiKeyPW=%s\n' "$ANDROID_HOME" "$KEYS/key.jks" "$PW" "$PW" > "$SRC/android/local.properties"
# O gerador nanopb usa o protoc do grpcio-tools, que combina com o protobuf instalado junto.
# O protoc do Homebrew costuma ser mais novo que o pacote Python e quebra a geração.
[ -x "$WORK/venv/bin/python3" ] || python3 -m venv "$WORK/venv"
"$WORK/venv/bin/pip" install -q "grpcio-tools==1.76.0" "setuptools<81"
export PATH="$WORK/venv/bin:$PATH"
( cd "$SRC/android" && bash ./gradlew --no-daemon assembleFdroidRelease )
VERSION=$(sed -n 's/.*versionName "\(.*\)".*/\1/p' "$SRC/android/app/build.gradle" | head -1)
mkdir -p "$ROOT/releases"
cp "$SRC"/android/app/build/outputs/apk/fdroid/release/*.apk "$ROOT/releases/UPVORemote-$VERSION-android.apk"
echo "Pronto: releases/UPVORemote-$VERSION-android.apk"
