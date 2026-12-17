"""Typed ModelGen fitting and native EMX view creation from completed extraction data."""

from __future__ import annotations

import json
import math
from pathlib import Path
import shlex
import shutil
import subprocess
from typing import Any

from .device_reader import require_identifier
from .emx import load_emx_interface
from .emx_catalog import CATALOG_VERSION, get_device_type, validate_device_ports
from ..config import EmxConfig


def modelgen_command(*, home: Path, modelgen_type: str, cell: str, touchstone: Path,
                     output: Path, min_frequency_hz: float, max_frequency_hz: float,
                     iterations: int = 20) -> list[str]:
    require_identifier(cell, 'cell')
    if (not all(math.isfinite(v) for v in (min_frequency_hz, max_frequency_hz))
            or not 0 < min_frequency_hz < max_frequency_hz or iterations < 1):
        raise ValueError('Require finite 0 < min_frequency_hz < max_frequency_hz and positive iterations')
    return [str(home / 'bin/modelgen'), f'--type={modelgen_type}', f'--name={cell}',
            '--max-iterations=' + str(iterations), '--min-frequency=' + str(min_frequency_hz),
            '--max-frequency=' + str(max_frequency_hz),
            '--spectre-file=' + str(output / f'{cell}.scs'),
            '--spice-file=' + str(output / f'{cell}.sp'), str(touchstone)]


def fit_emx_model(*, home: Path, device_type: str, cell: str, touchstone: Path,
                  signal_pins: tuple[str, ...], ground_pins: tuple[str, ...],
                  min_frequency_hz: float, max_frequency_hz: float,
                  run_directory: Path, cadence_cshrc: Path, iterations: int = 20) -> dict:
    """Fit an existing extraction; frequency arguments select fitting data, not a new sweep.

    Input port order must match the extraction. Logs retain ModelGen's reported
    discarded samples and fitting error. Completion alone is not fit qualification.
    """
    home = Path(home).resolve()
    device = get_device_type(device_type)
    validate_device_ports(device=device, signal_pins=signal_pins, ground_pins=ground_pins)
    if device.modelgen_type is None:
        raise ValueError('N-port uses S-parameter data directly; it must not be passed to ModelGen')
    touchstone = Path(touchstone).resolve()
    cadence_cshrc = Path(cadence_cshrc).resolve()
    for path in (touchstone, cadence_cshrc):
        if not path.is_file():
            raise FileNotFoundError(path)
    if touchstone.suffix.lower() != f'.s{device.num_ports}p':
        raise ValueError(f'Expected .s{device.num_ports}p for {device_type}')
    output = Path(run_directory).resolve()
    command = modelgen_command(home=home, modelgen_type=device.modelgen_type, cell=cell,
                               touchstone=touchstone, output=output,
                               min_frequency_hz=min_frequency_hz, max_frequency_hz=max_frequency_hz,
                               iterations=iterations)
    output.mkdir(parents=True, exist_ok=False)
    manifest = {'status': 'running', 'device_type': device_type, 'modelgen_type': device.modelgen_type,
                'device_catalog_version': CATALOG_VERSION, 'source_touchstone': str(touchstone),
                'signal_pins': signal_pins, 'ground_pins': ground_pins,
                'fit_frequency_hz': [min_frequency_hz, max_frequency_hz], 'command': command,
                'limitations': ['Port order and layout provenance must be supplied by the owning extraction.',
                                'Fitting completion does not establish fit accuracy or passivity.']}
    path = output / 'manifest.json'
    path.write_text(json.dumps(manifest, indent=2) + '\n')
    try:
        with (output / 'modelgen.log').open('w') as log:
            result = subprocess.run(['/bin/csh', '-c', 'source ' + shlex.quote(str(cadence_cshrc))
                                     + '; exec ' + shlex.join(command)], cwd=output,
                                    stdout=log, stderr=subprocess.STDOUT)
        manifest['returncode'] = result.returncode
        if result.returncode:
            raise RuntimeError(f'ModelGen failed; see {output / "modelgen.log"}')
        for suffix in ('sp', 'scs'):
            artifact = output / f'{cell}.{suffix}'
            if not artifact.is_file() or not artifact.stat().st_size:
                raise RuntimeError(f'ModelGen did not produce {artifact}')
        manifest.update(status='fitted', model_files=[str(output / f'{cell}.{s}') for s in ('sp', 'scs')])
    except Exception as error:
        manifest.update(status='failed', error=str(error))
        raise
    finally:
        path.write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest


def native_views_skill(*, library: str, cell: str, layout_view: str, device_type: str,
                       signal_pins: tuple[str, ...], ground_pins: tuple[str, ...],
                       schematic_view: str, symbol_view: str, work_directory: Path) -> str:
    from virtuoso_bridge.virtuoso.ops import q

    for value in (library, cell, layout_view, schematic_view, symbol_view):
        require_identifier(value, 'OA identity')
    return f'''let((cv form oldSch oldSym oldForce oldMsgs)
  when(ddGetObj({q(library)} {q(cell)} {q(schematic_view)}) error("schematic target exists"))
  when(ddGetObj({q(library)} {q(cell)} {q(symbol_view)}) error("symbol target exists"))
  cv=dbOpenCellViewByType({q(library)} {q(cell)} {q(layout_view)} "maskLayout" "r")
  unless(cv error("source layout missing"))
  when(cv~>modified error("source layout has unsaved changes"))
  form=create_EMX_gui(nil nil cv)
  dbClose(cv)
  form->Type->value={q(device_type)}
  form->Signals->value={q(' '.join(signal_pins))}
  form->Grounds->value={q(' '.join(ground_pins))}
  form->advanced_gui->Work_dir->value={q(str(work_directory))}
  oldSch=EMX_schematic_name oldSym=EMX_symbol_name
  oldForce=if(boundp('EMX_force_overwrite) EMX_force_overwrite nil)
  oldMsgs=if(boundp('EMX_dialog_msgs) EMX_dialog_msgs 2)
  unwindProtect(
    progn(
      EMX_schematic_name={q(schematic_view)} EMX_symbol_name={q(symbol_view)}
      EMX_force_overwrite=nil EMX_dialog_msgs=2
      EMX_with_testing_bgui(form EMX_model_view())
      EMX_symbol_view_aux(form nil nil nil nil))
    progn(EMX_schematic_name=oldSch EMX_symbol_name=oldSym
      EMX_force_overwrite=oldForce EMX_dialog_msgs=oldMsgs))
  list(if(ddGetObj({q(library)} {q(cell)} {q(schematic_view)}) "created" "missing")
       if(ddGetObj({q(library)} {q(cell)} {q(symbol_view)}) "created" "missing")))'''


def generate_emx_model_views(*, client: Any, emx: EmxConfig, library: str, cell: str,
                             layout_view: str, device_type: str, touchstone: Path,
                             signal_pins: tuple[str, ...], ground_pins: tuple[str, ...],
                             min_frequency_hz: float, max_frequency_hz: float,
                             schematic_view: str = 'schematic_sim', symbol_view: str = 'symbol', run_directory: Path,
                             cadence_cshrc: Path, iterations: int = 20) -> dict:
    """Fit completed EMX data and create named OA views in the source cell.

    Caller supplies a project-verified Bridge client. No OA export or EMX solve
    occurs here; use the extraction runner first. Destination views must be new.
    """
    from virtuoso_bridge.virtuoso.ops import q
    from virtuoso_bridge.virtuoso.skill_output import parse_sexpr
    from .render import read_named_schematic_view

    def evaluate(expression: str):
        result = client.execute_skill(expression, timeout=120)
        if result.errors:
            raise RuntimeError(str(result.errors))
        return parse_sexpr(result.output)

    for value in (library, cell, layout_view, schematic_view, symbol_view):
        require_identifier(value, 'OA identity')
    if schematic_view != 'schematic_sim':
        raise ValueError('Simulation model view must be schematic_sim; retain layout version identity in the run manifest')
    if schematic_view == symbol_view or layout_view in (schematic_view, symbol_view):
        raise ValueError('Source, schematic, and symbol views must be distinct')
    device = get_device_type(device_type)
    validate_device_ports(device=device, signal_pins=signal_pins, ground_pins=ground_pins)
    if device.modelgen_type is None:
        raise ValueError('N-port native generation is a separate path; fitting is not applicable')
    for pin in signal_pins + ground_pins:
        if any(c.isspace() for c in pin):
            raise ValueError('Native EMX pin names must not contain whitespace')
    # Resolve identities before any fitting job or OA mutation.
    source = evaluate(f'''let((cv)
      when(ddGetObj({q(library)} {q(cell)} {q(schematic_view)}) error("schematic target exists"))
      when(ddGetObj({q(library)} {q(cell)} {q(symbol_view)}) error("symbol target exists"))
      cv=dbOpenCellViewByType({q(library)} {q(cell)} {q(layout_view)} "maskLayout" "r")
      unless(cv error("source layout missing"))
      when(cv~>modified error("source layout has unsaved changes"))
      prog1(cv~>terminals~>name dbClose(cv)))''')
    if set(source or []) != set(signal_pins + ground_pins):
        raise ValueError('Source layout terminals differ from requested ports')
    output = Path(run_directory).resolve()
    fitted = fit_emx_model(home=emx.home, device_type=device_type, cell=cell, touchstone=touchstone,
                           signal_pins=signal_pins, ground_pins=ground_pins,
                           min_frequency_hz=min_frequency_hz, max_frequency_hz=max_frequency_hz,
                           run_directory=output, cadence_cshrc=cadence_cshrc, iterations=iterations)
    manifest = dict(fitted, status='creating_views', oa_source=[library, cell, layout_view],
                    schematic_view=schematic_view, symbol_view=symbol_view,
                    source_terminals=source)
    path = output / 'manifest.json'
    try:
        load_emx_interface(client, emx)
        work = output / 'native'
        # EMX uses LIB_CELL_VIEW.work for the default, non-case form.
        native = work / f'{library}_{cell}_{layout_view}.work'
        native.mkdir(parents=True)
        for suffix in ('sp', 'scs'):
            shutil.copy2(output / f'{cell}.{suffix}', native / f'{cell}.{suffix}')
        shutil.copy2(touchstone, native / f'{cell}.s{device.num_ports}p')
        expression = native_views_skill(library=library, cell=cell, layout_view=layout_view,
                                        device_type=device_type, signal_pins=signal_pins, ground_pins=ground_pins,
                                        schematic_view=schematic_view, symbol_view=symbol_view,
                                        work_directory=work)
        # Native EMX macros use SKILL++ lexical functions; evaluate from .ils.
        script = output / 'create_views.ils'
        script.write_text('(define (codify_emx_create_views)\n' + expression + '\n)\n')
        evaluate(f'load({q(str(script))})')
        created = evaluate('codify_emx_create_views()')
        if created != ['created', 'created']:
            raise RuntimeError(f'Native view generation incomplete: {created}')
        schematic = read_named_schematic_view(client, library, cell, schematic_view)
        symbol = client.symbol.read_ports(library, cell, view=symbol_view)
        (output / 'schematic_readback.json').write_text(json.dumps(schematic, indent=2) + '\n')
        (output / 'symbol_readback.json').write_text(json.dumps(symbol, indent=2) + '\n')
        if {term['name'] for term in symbol['terms']} != set(signal_pins + ground_pins):
            raise RuntimeError('Generated symbol terminals differ from requested ports')
        manifest.update(status='views_created', schematic_readback=str(output / 'schematic_readback.json'),
                        symbol_readback=str(output / 'symbol_readback.json'))
        manifest['limitations'].append('OA readback retained; fitted-file/OA value comparison and Spectre fit verification remain required.')
    except Exception as error:
        manifest.update(status='failed', error=str(error))
        raise
    finally:
        path.write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest
