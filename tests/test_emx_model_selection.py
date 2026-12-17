"""Known native selections constrain fitting without scraping a vendor install."""

from pathlib import Path

import pytest

from codify_virtuoso.cadence.emx_catalog import DEVICE_TYPES, get_device_type, validate_device_ports
from codify_virtuoso.cadence.emx_model import fit_emx_model, generate_emx_model_views, modelgen_command, native_views_skill


def test_native_names_preserve_excitation_choices_with_same_cli_model():
    single = get_device_type('Single-ended inductor')
    differential = get_device_type('Differential inductor')
    assert single.name != differential.name
    assert single.num_ports == differential.num_ports == 2
    assert single.modelgen_type == differential.modelgen_type == 'inductor'
    assert len(DEVICE_TYPES) == len(set(DEVICE_TYPES)) == 54


@pytest.mark.parametrize('name', ['inductor', 'sparam2', 'guess', ''])
def test_cli_topologies_and_unknown_types_are_not_native_choices(name):
    with pytest.raises(ValueError, match='Unknown native EMX'):
        get_device_type(name)


def test_shield_requires_explicit_extra_port_not_just_ground_reference():
    device = get_device_type('Single-ended shield inductor')
    with pytest.raises(ValueError, match='3 signal ports'):
        validate_device_ports(device=device, signal_pins=('A', 'B'), ground_pins=('GND',))
    validate_device_ports(device=device, signal_pins=('A', 'B', 'SHIELD'), ground_pins=('GND',))


def test_tap_and_common_mode_are_retained_in_the_mapping():
    diff = get_device_type('Tapped inductor (diff mode only)')
    common = get_device_type('Tapped inductor (common mode too)')
    assert diff.num_ports == common.num_ports == 3
    assert diff.modelgen_type == 'center_tapped_inductor'
    assert common.modelgen_type == 'center_tapped_inductor_common_mode'


def test_signal_reference_overlap_is_rejected():
    with pytest.raises(ValueError, match='disjoint'):
        validate_device_ports(device=get_device_type('Single-ended inductor'),
                              signal_pins=('A', 'GND'), ground_pins=('GND',))


def test_nport_is_rejected_before_external_execution_or_output(tmp_path):
    with pytest.raises(ValueError, match='must not be passed to ModelGen'):
        fit_emx_model(home=tmp_path, device_type='N-port', cell='coil', touchstone=tmp_path / 'a.s2p',
                      signal_pins=('A', 'B'), ground_pins=('GND',), min_frequency_hz=1e9,
                      max_frequency_hz=100e9, run_directory=tmp_path / 'run', cadence_cshrc=tmp_path / 'env.csh')
    assert not (tmp_path / 'run').exists()


def test_fitting_band_is_explicit_and_not_an_extraction_sweep():
    cmd = modelgen_command(home=Path('/tools'), modelgen_type='inductor', cell='coil',
                           touchstone=Path('/data/input.s2p'), output=Path('/runs/fit'),
                           min_frequency_hz=1e9, max_frequency_hz=200e9)
    assert '--min-frequency=1000000000.0' in cmd
    assert '--max-frequency=200000000000.0' in cmd
    assert '--sweep' not in cmd


def test_native_creation_guards_optional_session_variable_and_preserves_targets():
    script = native_views_skill(library='lib', cell='coil', layout_view='layout_s1_l1',
                                 device_type='Single-ended inductor', signal_pins=('A', 'B'),
                                 ground_pins=('GND',), schematic_view='schematic_model',
                                 symbol_view='symbol_model', work_directory=Path('/runs/native'))
    assert "boundp('EMX_force_overwrite)" in script
    assert 'error("schematic target exists")' in script
    assert 'error("symbol target exists")' in script
    assert 'EMX_force_overwrite=nil' in script


def test_generation_requires_fixed_simulation_view_before_any_external_operation(tmp_path):
    with pytest.raises(ValueError, match='must be schematic_sim'):
        generate_emx_model_views(client=None, emx=None, library='lib', cell='coil', layout_view='layout',
                                 device_type='Single-ended inductor', touchstone=tmp_path / 'a.s2p',
                                 signal_pins=('A', 'B'), ground_pins=('GND',), min_frequency_hz=1e9,
                                 max_frequency_hz=100e9, schematic_view='schematic_emx_s1_l6',
                                 run_directory=tmp_path / 'run', cadence_cshrc=tmp_path / 'env.csh')
    assert not (tmp_path / 'run').exists()
