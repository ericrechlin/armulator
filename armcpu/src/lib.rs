//! The ARM and Thumb interpreter and the saved-state format shared by the armulator calculators.
//! A calculator supplies the memory and the devices as a `cpu::Bus`.
pub mod cpu;
pub mod state;
