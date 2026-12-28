use sandbox::scan::{ScanOptions, Scanner, scanner_limits};
use sandbox::{Failure, SandboxError};
use std::path::Path;
use std::process::ExitCode;

fn main() -> ExitCode {
    let mut args = std::env::args().skip(1);
    let options = ScanOptions::default();
    let scanner = Scanner::new(args.next().unwrap(), &options, scanner_limits()).unwrap();
    match args.next() {
        None => println!("{}", options.max_file_size),
        Some(path) => {
            if let Err(error) = scanner.scan(Path::new(&path)) {
                return ExitCode::from(match error {
                    SandboxError::Rejected(Failure::Infected { .. }) => 10,
                    SandboxError::Rejected(Failure::NotScanned) => 11,
                    SandboxError::Rejected(Failure::TimedOut) => 12,
                    SandboxError::Rejected(Failure::Killed) => 13,
                    SandboxError::Rejected(_) => 14,
                    SandboxError::Podman { .. } => 15,
                    SandboxError::Io(_) => 16,
                });
            }
        }
    }
    ExitCode::SUCCESS
}
