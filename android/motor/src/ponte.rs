//! Funções nativas de `com.renantalk.Motor`. Todo erro vira RuntimeException; nenhum pânico atravessa para a JVM.
use crate::{nucleos, Motor, PARAR};
use jni::objects::{JByteArray, JClass, JString};
use jni::sys::{jboolean, jlong, jstring};
use jni::JNIEnv;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::sync::atomic::Ordering::Relaxed;

fn guardar<'l, T>(env: &mut JNIEnv<'l>, falha: T, f: impl FnOnce(&mut JNIEnv<'l>) -> Result<T, String>) -> T {
    let erro = match catch_unwind(AssertUnwindSafe(|| f(env))) {
        Ok(Ok(valor)) => return valor,
        Ok(Err(erro)) => erro,
        Err(_) => "o motor do TinyASR falhou".to_owned(),
    };
    if !env.exception_check().unwrap_or(true) {
        let _ = env.throw_new("java/lang/RuntimeException", erro);
    }
    falha
}

fn texto(env: &mut JNIEnv, s: &JString) -> Result<String, String> {
    env.get_string(s).map(Into::into).map_err(|e| e.to_string())
}

#[no_mangle]
pub extern "system" fn Java_com_renantalk_Motor_carregar<'l>(
    mut env: JNIEnv<'l>,
    _classe: JClass<'l>,
    modelo: JString<'l>,
    vad: JString<'l>,
) -> jlong {
    guardar(&mut env, 0, |env| {
        let (modelo, vad) = (texto(env, &modelo)?, texto(env, &vad)?);
        let motor = Motor::carregar(&modelo, &vad, nucleos::prender())?;
        Ok(Box::into_raw(Box::new(motor)) as jlong)
    })
}

/// `motor`: de `carregar`, ainda não solto. `termos`: um por linha.
#[no_mangle]
pub extern "system" fn Java_com_renantalk_Motor_transcrever<'l>(
    mut env: JNIEnv<'l>,
    _classe: JClass<'l>,
    motor: jlong,
    pcm: JByteArray<'l>,
    termos: JString<'l>,
) -> jstring {
    guardar(&mut env, std::ptr::null_mut(), |env| {
        // SAFETY: Offline.kt só passa um ponteiro vivo, e sempre da mesma linha de execução que carrega e solta.
        let motor = unsafe { (motor as *const Motor).as_ref() }.ok_or("motor não carregado")?;
        let bytes = env.convert_byte_array(&pcm).map_err(|e| e.to_string())?;
        let pcm: Vec<i16> = bytes.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]])).collect();
        let termos = texto(env, &termos)?;
        let termos: Vec<&str> = termos.lines().filter(|t| !t.trim().is_empty()).collect();
        let ouvido = motor.transcrever(&pcm, &termos)?;
        env.new_string(ouvido).map(|s| s.into_raw()).map_err(|e| e.to_string())
    })
}

#[no_mangle]
pub extern "system" fn Java_com_renantalk_Motor_parar<'l>(_env: JNIEnv<'l>, _classe: JClass<'l>, sim: jboolean) {
    PARAR.store(sim != 0, Relaxed);
}

#[no_mangle]
pub extern "system" fn Java_com_renantalk_Motor_soltar<'l>(mut env: JNIEnv<'l>, _classe: JClass<'l>, motor: jlong) {
    guardar(&mut env, (), |_| {
        if motor != 0 {
            // SAFETY: o ponteiro veio de Box::into_raw em `carregar` e Offline.kt o esquece ao soltar.
            drop(unsafe { Box::from_raw(motor as *mut Motor) });
        }
        Ok(())
    })
}
