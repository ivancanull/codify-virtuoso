"""Allowed native EMX device choices and their built-in ModelGen mappings.

Captured from EMX 2024.1.0 (9f2bbeb), emxform.ils add_EMX_device_info
registrations. These are software device types, not PDK devices. Selection
requires topology evidence; see scripts/run/EMX_DEVICE_SELECTION.md.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EmxDevice:
    name: str
    num_ports: int
    modelgen_type: str | None
    menu_selection: str


CATALOG_VERSION = 'EMX 2024.1.0 (9f2bbeb)'
# Native GUI name, signal-port count (excluding ground), ModelGen type, menu path.
_DEVICES = (
    EmxDevice('Single-ended inductor', 2, 'inductor', 'inductor_no tap_no shield_single-ended'),
    EmxDevice('Differential inductor', 2, 'inductor', 'inductor_no tap_no shield_differential'),
    EmxDevice('Single-ended shield inductor', 3, 'shield_inductor', 'inductor_no tap_with shield_single-ended'),
    EmxDevice('Differential shield inductor', 3, 'shield_inductor', 'inductor_no tap_with shield_differential'),
    EmxDevice('Tapped inductor (diff mode only)', 3, 'center_tapped_inductor', 'inductor_with tap_no shield_differential mode only'),
    EmxDevice('Tapped inductor (common mode too)', 3, 'center_tapped_inductor_common_mode', 'inductor_with tap_no shield_also fit common mode'),
    EmxDevice('Tapped shield inductor (diff only)', 4, 'center_tapped_well_inductor', 'inductor_with tap_with shield_differential mode only'),
    EmxDevice('Tapped shield inductor (comm too)', 4, 'center_tapped_well_inductor_common_mode', 'inductor_with tap_with shield_also fit common mode'),
    EmxDevice('Single-ended 3-sect ind', 2, 'inductor_3sect', '3-section ind_no tap_no shield_single-ended'),
    EmxDevice('Differential 3-sect ind', 2, 'inductor_3sect', '3-section ind_no tap_no shield_differential'),
    EmxDevice('Single-ended 3-sect shield ind', 3, 'shield_inductor_3sect', '3-section ind_no tap_with shield_single-ended'),
    EmxDevice('Differential 3-sect shield ind', 3, 'shield_inductor_3sect', '3-section ind_no tap_with shield_differential'),
    EmxDevice('Tapped 3-sect ind (diff mode only)', 3, 'center_tapped_inductor_3sect', '3-section ind_with tap_no shield_differential mode only'),
    EmxDevice('Tapped 3-sect ind (common mode too)', 3, 'center_tapped_inductor_3sect_common_mode', '3-section ind_with tap_no shield_also fit common mode'),
    EmxDevice('Tapped 3-sect shield ind (diff only)', 4, 'center_tapped_shield_inductor_3sect', '3-section ind_with tap_with shield_differential mode only'),
    EmxDevice('Tapped 3-sect shield ind (comm too)', 4, 'center_tapped_shield_inductor_3sect_common_mode', '3-section ind_with tap_with shield_also fit common mode'),
    EmxDevice('Single-ended cap (symm)', 2, 'complex_mom_capacitor', 'capacitor_symmetric single-ended'),
    EmxDevice('Differential cap (symm)', 2, 'complex_mom_capacitor', 'capacitor_symmetric differential'),
    EmxDevice('Single-ended cap (asymm)', 2, 'complex_asymmetric_mom_capacitor', 'capacitor_asymmetric single-ended'),
    EmxDevice('Differential cap (asymm)', 2, 'complex_asymmetric_mom_capacitor', 'capacitor_asymmetric differential'),
    EmxDevice('MiM capacitor', 2, 'mim_capacitor', 'capacitor_MiM'),
    EmxDevice('Xformer, no taps (no comm)', 4, 'complex_transformer', 'transformer_no common mode_no taps_non-symmetric'),
    EmxDevice('Xformer, primary tap (no comm)', 5, 'complex_center_tapped_primary_transformer', 'transformer_no common mode_primary tapped_non-symmetric'),
    EmxDevice('Xformer, secondary tap (no comm)', 5, 'complex_center_tapped_secondary_transformer', 'transformer_no common mode_secondary tapped_non-symmetric'),
    EmxDevice('Xformer, dual-tapped (no comm)', 6, 'complex_dual_center_tapped_transformer', 'transformer_no common mode_dual-tapped_non-symmetric'),
    EmxDevice('Xformer, no taps (comm too)', 4, 'complex_transformer_common_mode', 'transformer_also fit common mode_no taps_non-symmetric'),
    EmxDevice('Xformer, primary tap (comm too)', 5, 'complex_center_tapped_primary_transformer_common_mode', 'transformer_also fit common mode_primary tapped_non-symmetric'),
    EmxDevice('Xformer, secondary tap (comm too)', 5, 'complex_center_tapped_secondary_transformer_common_mode', 'transformer_also fit common mode_secondary tapped_non-symmetric'),
    EmxDevice('Xformer, dual-tapped (comm too)', 6, 'complex_dual_center_tapped_transformer_common_mode', 'transformer_also fit common mode_dual-tapped_non-symmetric'),
    EmxDevice('Symm xformer, no taps (no cm)', 4, 'complex_symmetric_transformer', 'transformer_no common mode_no taps_symmetric'),
    EmxDevice('Symm xformer, primary tap (no cm)', 5, 'complex_symmetric_center_tapped_primary_transformer', 'transformer_no common mode_primary tapped_symmetric'),
    EmxDevice('Symm xformer, secondary tap (no cm)', 5, 'complex_symmetric_center_tapped_secondary_transformer', 'transformer_no common mode_secondary tapped_symmetric'),
    EmxDevice('Symm xformer, dual taps (no cm)', 6, 'complex_symmetric_dual_center_tapped_transformer', 'transformer_no common mode_dual-tapped_symmetric'),
    EmxDevice('Symm xformer, no taps (comm)', 4, 'complex_symmetric_transformer_common_mode', 'transformer_also fit common mode_no taps_symmetric'),
    EmxDevice('Symm xformer, primary tap (comm)', 5, 'complex_symmetric_center_tapped_primary_transformer_common_mode', 'transformer_also fit common mode_primary tapped_symmetric'),
    EmxDevice('Symm xformer, secondary tap (comm)', 5, 'complex_symmetric_center_tapped_secondary_transformer_common_mode', 'transformer_also fit common mode_secondary tapped_symmetric'),
    EmxDevice('Symm xformer, dual taps (comm)', 6, 'complex_symmetric_dual_center_tapped_transformer_common_mode', 'transformer_also fit common mode_dual-tapped_symmetric'),
    EmxDevice('Shield xformer, no taps (no cm)', 5, 'shield_complex_xformer', 'transformer_no common mode_no taps_with shield'),
    EmxDevice('Shield xformer, primary tap (no cm)', 6, 'shield_complex_xformer_ptap', 'transformer_no common mode_primary tapped_with shield'),
    EmxDevice('Shield xformer, 2ndary tap (no cm)', 6, 'shield_complex_xformer_stap', 'transformer_no common mode_secondary tapped_with shield'),
    EmxDevice('Shield xformer, dual taps (no cm)', 7, 'shield_complex_xformer_btap', 'transformer_no common mode_dual-tapped_with shield'),
    EmxDevice('Shield xformer, no taps (comm)', 5, 'shield_complex_xformer_common_mode', 'transformer_also fit common mode_no taps_with shield'),
    EmxDevice('Shield xformer, primary tap (comm)', 6, 'shield_complex_xformer_ptap_common_mode', 'transformer_also fit common mode_primary tapped_with shield'),
    EmxDevice('Shield xformer, 2ndary tap (comm)', 6, 'shield_complex_xformer_stap_common_mode', 'transformer_also fit common mode_secondary tapped_with shield'),
    EmxDevice('Shield xformer, dual taps (comm)', 7, 'shield_complex_xformer_btap_common_mode', 'transformer_also fit common mode_dual-tapped_with shield'),
    EmxDevice('Tcoil (simple model)', 3, 'tcoil', 'tcoil_simple model'),
    EmxDevice('Tcoil (complex model)', 3, 'complex_tcoil', 'tcoil_complex model'),
    EmxDevice('Shield tcoil', 4, 'shield_complex_tcoil', 'tcoil_with shield'),
    EmxDevice('Transmission line', 2, 'xline', 'transmission line_single'),
    EmxDevice('Diff transmission line', 4, 'coupled_xline', 'transmission line_coupled (differential)'),
    EmxDevice('Two wires', 4, 'interconnect2', 'interconnect_2 wires'),
    EmxDevice('Three wires', 6, 'interconnect3', 'interconnect_3 wires'),
    EmxDevice('Four wires', 8, 'interconnect4', 'interconnect_4 wires'),
    EmxDevice('N-port', 0, None, 'n-port'),
)
DEVICE_TYPES = tuple(device.name for device in _DEVICES)


def get_device_type(device_type: str) -> EmxDevice:
    """Validate a native name; do not accept a raw ModelGen topology or infer from pin count."""
    for device in _DEVICES:
        if device.name == device_type:
            return device
    raise ValueError(f'Unknown native EMX device {device_type!r}; choose from DEVICE_TYPES using EMX_DEVICE_SELECTION.md')


def validate_device_ports(*, device: EmxDevice, signal_pins: tuple[str, ...],
                          ground_pins: tuple[str, ...]) -> None:
    pins = signal_pins + ground_pins
    if not signal_pins or any(not pin.strip() for pin in pins) or len(set(pins)) != len(pins):
        raise ValueError('Pins must be nonempty, unique, and disjoint; signals must be ordered explicitly')
    if device.modelgen_type is not None:
        if len(signal_pins) != device.num_ports or len(ground_pins) != 1:
            raise ValueError(f'{device.name} requires {device.num_ports} signal ports and one reference ground')
