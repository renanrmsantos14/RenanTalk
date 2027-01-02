#!/usr/bin/env bash
# Compila o motor do ditado sem internet para o app: app/src/main/jniLibs/<abi>/librenantalk_motor.so (fora do Git).
# Precisa de rustup e do NDK (ANDROID_NDK_LATEST_HOME ou ANDROID_NDK_HOME; os runners do GitHub já têm).
set -euo pipefail
cd "$(dirname "$0")"
ndk="${ANDROID_NDK_LATEST_HOME:-${ANDROID_NDK_HOME:?defina ANDROID_NDK_HOME}}"
bin=$(echo "$ndk"/toolchains/llvm/prebuilt/*/bin)
saida=../app/src/main/jniLibs
api=26 # minSdk do app
paginas="-C link-arg=-Wl,-z,max-page-size=16384" # páginas de 16 KB: exigidas em celulares novos (Android 15+)

compilar() { # abi, alvo do Rust, prefixo do clang, flags a mais
  local abi=$1 alvo=$2 clang=$3 var
  var=$(echo "$alvo" | tr 'a-z-' 'A-Z_')
  rustup target add "$alvo"
  env "CARGO_TARGET_${var}_LINKER=$bin/$clang$api-clang" RUSTFLAGS="$paginas ${4:-}" \
    cargo build --release --locked --lib --target "$alvo"
  mkdir -p "$saida/$abi"
  cp "target/$alvo/release/librenantalk_motor.so" "$saida/$abi/"
}

compilar arm64-v8a aarch64-linux-android aarch64-linux-android
compilar armeabi-v7a armv7-linux-androideabi armv7a-linux-androideabi "-C target-feature=+neon" # o TinyASR pede NEON
compilar x86_64 x86_64-linux-android x86_64-linux-android # emulador e Chromebook
ls -l "$saida"/*/
