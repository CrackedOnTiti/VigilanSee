//! Settings of the `vigilansee-core` binary, read from environment variables.
//!
//! Every variable is required: the binary has no default for any of them. `VIGILANSEE_DATA_DIR`
//! and `VIGILANSEE_REFERENCE` are read only for the local stages.

use std::fmt;
use std::path::PathBuf;
use std::time::Duration;

use crate::scheduler::Config;

pub const STAGES: &str = "VIGILANSEE_STAGES";
pub const INCOMING: &str = "VIGILANSEE_INCOMING";
pub const SCAN_INTERVAL_SECS: &str = "VIGILANSEE_SCAN_INTERVAL_SECS";
pub const MEMORY_PER_JOB_MIB: &str = "VIGILANSEE_MEMORY_PER_JOB_MIB";
pub const CPUS_PER_JOB: &str = "VIGILANSEE_CPUS_PER_JOB";
pub const PARSE_TIMEOUT_SECS: &str = "VIGILANSEE_PARSE_TIMEOUT_SECS";
pub const SANDBOX_TIMEOUT_SECS: &str = "VIGILANSEE_SANDBOX_TIMEOUT_SECS";
/// Local stages only: the data folder (quarantine, rejected, store).
pub const DATA_DIR: &str = "VIGILANSEE_DATA_DIR";
/// Local stages only: the scoring reference file.
pub const REFERENCE: &str = "VIGILANSEE_REFERENCE";

/// Which stages the binary runs with.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Stages {
    /// Stand-ins: nothing is read, moved, parsed, stored or scored.
    DryRun,
    /// The local stages of `crate::local`, with their data folder and scoring reference.
    Local {
        data_dir: PathBuf,
        reference: PathBuf,
    },
}

#[derive(Debug, Clone)]
pub struct Settings {
    pub stages: Stages,
    pub config: Config,
}

/// A variable that is missing or cannot be read.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SettingsError {
    Missing(&'static str),
    Invalid {
        name: &'static str,
        expected: &'static str,
    },
}

impl fmt::Display for SettingsError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            SettingsError::Missing(name) => write!(f, "{name} is not set"),
            SettingsError::Invalid { name, expected } => {
                write!(f, "{name} must be {expected}")
            }
        }
    }
}

impl std::error::Error for SettingsError {}

impl Settings {
    /// Reads the settings from the process environment.
    pub fn from_env() -> Result<Self, SettingsError> {
        Self::from_vars(|name| std::env::var(name).ok())
    }

    /// Reads the settings through `var`, which returns a variable's value if it is set.
    pub fn from_vars(var: impl Fn(&str) -> Option<String>) -> Result<Self, SettingsError> {
        let get = |name: &'static str| var(name).ok_or(SettingsError::Missing(name));
        let number = |name: &'static str| {
            get(name)?
                .trim()
                .parse::<u64>()
                .map_err(|_| SettingsError::Invalid {
                    name,
                    expected: "a whole number",
                })
        };

        let path = |name: &'static str| {
            let value = get(name)?;
            if value.trim().is_empty() {
                return Err(SettingsError::Invalid {
                    name,
                    expected: "a path",
                });
            }
            Ok(PathBuf::from(value))
        };
        let stages = match get(STAGES)?.trim() {
            "dry-run" => Stages::DryRun,
            "local" => Stages::Local {
                data_dir: path(DATA_DIR)?,
                reference: path(REFERENCE)?,
            },
            _ => {
                return Err(SettingsError::Invalid {
                    name: STAGES,
                    expected: "dry-run or local",
                });
            }
        };
        let incoming = get(INCOMING)?;
        if incoming.trim().is_empty() {
            return Err(SettingsError::Invalid {
                name: INCOMING,
                expected: "a directory path",
            });
        }
        let cpus_per_job =
            usize::try_from(number(CPUS_PER_JOB)?).map_err(|_| SettingsError::Invalid {
                name: CPUS_PER_JOB,
                expected: "a whole number",
            })?;
        let memory_per_job =
            number(MEMORY_PER_JOB_MIB)?
                .checked_mul(1024 * 1024)
                .ok_or(SettingsError::Invalid {
                    name: MEMORY_PER_JOB_MIB,
                    expected: "a number of MiB that fits in 64 bits of bytes",
                })?;

        Ok(Settings {
            stages,
            config: Config {
                incoming: PathBuf::from(incoming),
                scan_interval: Duration::from_secs(number(SCAN_INTERVAL_SECS)?),
                memory_per_job,
                cpus_per_job,
                parse_timeout: Duration::from_secs(number(PARSE_TIMEOUT_SECS)?),
                sandbox_timeout: Duration::from_secs(number(SANDBOX_TIMEOUT_SECS)?),
            },
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    fn vars() -> HashMap<&'static str, String> {
        HashMap::from([
            (STAGES, "dry-run".to_string()),
            (INCOMING, "/srv/incoming".to_string()),
            (SCAN_INTERVAL_SECS, "5".to_string()),
            (MEMORY_PER_JOB_MIB, "2048".to_string()),
            (CPUS_PER_JOB, "2".to_string()),
            (PARSE_TIMEOUT_SECS, "660".to_string()),
            (SANDBOX_TIMEOUT_SECS, "610".to_string()),
        ])
    }

    fn read(vars: &HashMap<&'static str, String>) -> Result<Settings, SettingsError> {
        Settings::from_vars(|name| vars.get(name).cloned())
    }

    #[test]
    fn all_variables_are_read() {
        let settings = read(&vars()).unwrap();
        assert_eq!(settings.stages, Stages::DryRun);
        let config = settings.config;
        assert_eq!(config.incoming, PathBuf::from("/srv/incoming"));
        assert_eq!(config.scan_interval, Duration::from_secs(5));
        assert_eq!(config.memory_per_job, 2048 * 1024 * 1024);
        assert_eq!(config.cpus_per_job, 2);
        assert_eq!(config.parse_timeout, Duration::from_secs(660));
        assert_eq!(config.sandbox_timeout, Duration::from_secs(610));
    }

    #[test]
    fn every_variable_is_required() {
        for name in vars().keys() {
            let mut vars = vars();
            vars.remove(name);
            assert_eq!(read(&vars).unwrap_err(), SettingsError::Missing(name));
        }
    }

    #[test]
    fn local_stages_need_a_data_folder_and_a_reference() {
        let mut vars = vars();
        vars.insert(STAGES, "local".to_string());
        assert_eq!(read(&vars).unwrap_err(), SettingsError::Missing(DATA_DIR));
        vars.insert(DATA_DIR, "/srv/data".to_string());
        assert_eq!(read(&vars).unwrap_err(), SettingsError::Missing(REFERENCE));
        vars.insert(REFERENCE, "/srv/reference.json".to_string());
        assert_eq!(
            read(&vars).unwrap().stages,
            Stages::Local {
                data_dir: PathBuf::from("/srv/data"),
                reference: PathBuf::from("/srv/reference.json"),
            }
        );
    }

    #[test]
    fn unknown_stages_are_refused() {
        let mut vars = vars();
        vars.insert(STAGES, "real".to_string());
        assert!(matches!(
            read(&vars),
            Err(SettingsError::Invalid { name: STAGES, .. })
        ));
    }

    #[test]
    fn numbers_must_be_whole() {
        let mut vars = vars();
        vars.insert(PARSE_TIMEOUT_SECS, "1.5".to_string());
        assert!(matches!(
            read(&vars),
            Err(SettingsError::Invalid {
                name: PARSE_TIMEOUT_SECS,
                ..
            })
        ));
    }
}
