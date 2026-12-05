#![forbid(unsafe_code)]
use metaviewer_core::serve::{self, Config, Result, Server};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use tokio::net::UnixListener;

async fn prepare() -> Result<(UnixListener, Server, u32)> {
    let config: Config = serde_json::from_slice(&std::fs::read(
        std::env::var_os("MV_CORE_CONFIG").ok_or("MV_CORE_CONFIG required")?,
    )?)?;
    // [TARGET, unit decision] Pin this process to its compiled package version;
    // refuse a foreign registration before creating sockets or session state.
    if config.core.hello.component_version != env!("CARGO_PKG_VERSION") {
        return Err("core component version pin mismatch".into());
    }
    let uid = serve::effective_uid()?;
    config.validate(uid)?;
    let path =
        PathBuf::from(std::env::var_os("XDG_RUNTIME_DIR").ok_or("XDG_RUNTIME_DIR required")?)
            .join("metaviewer/core.sock");
    let listener = serve::bind(&path, uid).await?;
    let server = Server::open(config, &serve::state_dir()?, uid)?;
    Ok((listener, server, uid))
}

fn main() {
    let runtime = match tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
    {
        Ok(runtime) => runtime,
        Err(error) => {
            eprintln!("metaviewer-core: {error}");
            std::process::exit(2);
        }
    };
    let result = match runtime.block_on(prepare()) {
        Ok((listener, server, uid)) => {
            let server = Arc::new(Mutex::new(server));
            let result = runtime.block_on(serve::serve(listener, server.clone(), uid));
            // Stop the connection tasks before the owner can seal the stream.
            drop(runtime);
            drop(server);
            result
        }
        Err(error) => Err(error),
    };
    if let Err(error) = result {
        eprintln!("metaviewer-core: {error}");
        std::process::exit(2);
    }
}
