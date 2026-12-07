//! Helpers shared by the container tests.

use std::process::Command;
use std::sync::Mutex;

static CHECKED: Mutex<Vec<String>> = Mutex::new(Vec::new());

/// Pulls `image` once if it is not already present. The launcher itself never pulls
/// (`--pull=never`), so the tests do it for whoever runs them.
pub fn ensure_image(image: &str) {
    let mut checked = CHECKED.lock().unwrap_or_else(|poison| poison.into_inner());
    if checked.iter().any(|done| done == image) {
        return;
    }
    let present = Command::new("podman")
        .args(["image", "exists", image])
        .status()
        .expect("podman must be installed to run the container tests")
        .success();
    if !present {
        let pulled = Command::new("podman")
            .args(["pull", "--quiet", image])
            .status()
            .expect("podman must be installed to run the container tests");
        assert!(pulled.success(), "could not pull {image}");
    }
    checked.push(image.to_string());
}
