//! Orbit Link inside the Orbit Play Android app: the engine the PS5 helper
//! embeds, on the computer's side of the network. The app calls it through JNI
//! (`com.metallic.chiaki.orbit.NativeLink`). No page and no local API port, so
//! other apps on the phone cannot use it.

use std::path::PathBuf;
use std::sync::{Arc, Mutex, OnceLock};

use jni::objects::{JClass, JObjectArray, JString};
use jni::sys::{jboolean, jstring, JNI_FALSE, JNI_TRUE};
use jni::JNIEnv;
use link_core::app::{Embedded, Platform};

struct Phone {
    dir: PathBuf,
    name: String,
}

impl Platform for Phone {
    fn notify(&self, message: &str) {
        link_core::log!("notification: {message}");
    }
    fn data_dir(&self) -> PathBuf {
        self.dir.clone()
    }
    fn kind(&self) -> &'static str {
        link_core::proto::KIND_COMPUTER
    }
    fn default_name(&self) -> String {
        self.name.clone()
    }
    /// The other devices never reach this phone's ports.
    fn serve(&self) -> bool {
        false
    }
}

static LINK: OnceLock<Embedded> = OnceLock::new();
static STARTING: Mutex<()> = Mutex::new(());

/// Starts the engine with its files in `dir`; also true when it already runs.
#[no_mangle]
pub extern "system" fn Java_com_metallic_chiaki_orbit_NativeLink_start(
    mut env: JNIEnv,
    _class: JClass,
    dir: JString,
    name: JString,
) -> jboolean {
    let Ok(_starting) = STARTING.lock() else { return JNI_FALSE };
    if LINK.get().is_some() {
        return JNI_TRUE;
    }
    let (Ok(dir), Ok(name)) = (env.get_string(&dir), env.get_string(&name)) else { return JNI_FALSE };
    let phone = Phone { dir: PathBuf::from(String::from(dir)), name: name.into() };
    match Embedded::open(Arc::new(phone)) {
        Ok(link) => {
            let _ = LINK.set(link);
            JNI_TRUE
        }
        Err(_) => JNI_FALSE,
    }
}

/// Runs an action with `fields` (name, value, name, value, ...) and returns its
/// JSON answer, or null when the engine is not running.
#[no_mangle]
pub extern "system" fn Java_com_metallic_chiaki_orbit_NativeLink_call(
    mut env: JNIEnv,
    _class: JClass,
    action: JString,
    fields: JObjectArray,
) -> jstring {
    let null = std::ptr::null_mut();
    let Some(link) = LINK.get() else { return null };
    let Ok(action) = env.get_string(&action).map(String::from) else { return null };
    let mut values = Vec::new();
    for index in 0..env.get_array_length(&fields).unwrap_or(0) {
        let Ok(item) = env.get_object_array_element(&fields, index) else { return null };
        let item = JString::from(item);
        let Ok(value) = env.get_string(&item).map(String::from) else { return null };
        values.push(value);
        let _ = env.delete_local_ref(item);
    }
    let pairs: Vec<(String, String)> = values.chunks_exact(2).map(|p| (p[0].clone(), p[1].clone())).collect();
    env.new_string(link.call(&action, &pairs).to_string()).map_or(null, |s| s.into_raw())
}
