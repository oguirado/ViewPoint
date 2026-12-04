//! Stdin driver for contract decoder regression tests.

use metaviewer_core::{decode_envelope, valid};
use serde_json::Value;
use std::io::{self, BufRead};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mode = std::env::args().nth(1);
    let classify = mode.as_deref() == Some("classify");
    let schema = mode.as_deref() == Some("schema");
    for line in io::stdin().lock().lines() {
        let line = line?;
        if let Some(raw) = line.strip_prefix("CLASSIFY:").filter(|_| classify) {
            match decode_envelope(raw) {
                Ok(_) => println!("CLASSIFY:OK"),
                Err(error) => println!("CLASSIFY:{error:?}"),
            }
        } else if let Some(raw) = line.strip_prefix("SCHEMA_VALID:").filter(|_| schema) {
            let (value, schema): (Value, Value) = serde_json::from_str(raw)?;
            println!("{}", valid(&value, &schema, &schema));
        } else {
            println!("{}", decode_envelope(&line).is_ok());
        }
    }
    Ok(())
}
