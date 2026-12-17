from __future__ import annotations

from pathlib import Path

import pytest

from codify_virtuoso.cadence.maestro_multi_analysis import _wait_for_nonempty_deck, analysis_options, apply_setup, declared_simulator_options, export_readback_test_netlist, extend_setup, selected_test, sync_saved_analysis_options, sync_saved_variables, validate_manifest, validate_test_deck
from codify_virtuoso.cadence.maestro_common import skill_atom


def _manifest() -> dict[str, object]:
    return {
        "schema_version": "0.3",
        "kind": "maestro_multi_analysis_manifest",
        "oa": {"library": "fixture_lib", "cell": "fixture_tb", "view": "schematic"},
        "maestro": {"library": "fixture_lib", "cell": "fixture_tb", "view": "maestro", "corner": "Nominal", "simulator": "spectre"},
        "variables": {"VBE": "0.70", "VCE": "1.10"},
        "tests": [
            {"name": "dc_op", "analysis": {"name": "dc", "options": {}}, "variables": {}, "outputs": [{"name": "/B_RF", "output_type": "net", "signal_name": "/B_RF"}]},
            {"name": "ac_small_signal", "analysis": {"name": "ac", "options": {}}, "variables": {}, "outputs": [{"name": "/C_RF", "output_type": "net", "signal_name": "/C_RF"}]},
            {"name": "hb_1tone", "analysis": {"name": "hb", "options": {"tones": "Frequencies", "fundfreqs": ["(FIN)"], "funds": None, "harmonics": None, "maxharms": ["5"]}}, "variables": {"VIN": "1m"}, "parametric_sweep": {"variable": "VIN", "values": ["1m", "2m", "3m"]}, "outputs": [{"name": "/VCE/PLUS", "output_type": "terminal", "signal_name": "/VCE/PLUS"}]},
        ],
        "provenance": {},
    }


def test_selects_only_declared_test() -> None:
    assert selected_test(_manifest(), "dc_op")["analysis"]["name"] == "dc"
    with pytest.raises(ValueError, match="not declared"):
        selected_test(_manifest(), "tran")


def test_accepts_one_complete_dc_test() -> None:
    manifest = _manifest()
    manifest["tests"] = [manifest["tests"][0]]
    validate_manifest(manifest)
    assert selected_test(manifest, "dc_op")["analysis"]["name"] == "dc"


def test_accepts_manifest_named_tests_without_sequence_contract() -> None:
    manifest = _manifest()
    manifest["tests"] = [
        {"name": "bias_seed", "analysis": {"name": "dc", "options": {}}, "variables": {}, "outputs": [{"name": "/B_RF", "output_type": "net", "signal_name": "/B_RF"}]},
        {"name": "embedded_transfer", "analysis": {"name": "ac", "options": {}}, "variables": {}, "outputs": [{"name": "/C_RF", "output_type": "net", "signal_name": "/C_RF"}]},
    ]
    validate_manifest(manifest)
    assert selected_test(manifest, "embedded_transfer")["analysis"]["name"] == "ac"


def test_temperature_stays_a_simulator_option() -> None:
    source = Path(__file__).parents[1] / "src" / "codify_virtuoso" / "cadence" / "maestro_multi_analysis.py"
    assert 'if name != "TEMP"' in source.read_text(encoding="utf-8")


def test_preserves_declared_simulator_options_with_temperature() -> None:
    manifest = _manifest()
    manifest["variables"]["TEMP"] = "27"
    manifest["tests"][0]["simulator_options"] = {"reltol": "1e-3", "noiseOffType": [None, None]}
    assert declared_simulator_options(manifest, manifest["tests"][0]) == {
        "reltol": "1e-3",
        "noiseOffType": [None, None],
        "temp": "27",
    }


def test_rejects_conflicting_declared_simulator_temperature() -> None:
    manifest = _manifest()
    manifest["variables"]["TEMP"] = "27"
    manifest["tests"][0]["simulator_options"] = {"temp": "25"}
    with pytest.raises(ValueError, match="conflicts with common TEMP"):
        validate_manifest(manifest)


def test_audits_temperature_as_a_simulator_option(tmp_path: Path) -> None:
    manifest = _manifest()
    manifest["variables"]["TEMP"] = "25"
    deck = tmp_path / "input.scs"
    deck.write_text(
        "// Design cell name: fixture_tb\nparameters VBE=0.70 VCE=1.10\n"
        "XDUT (C_RF B_RF 0 0) fixture_device\nVCE (VCE_BIAS 0) vsource dc=VCE\n"
        "simulatorOptions options temp=25\ndcOp dc\n",
        encoding="utf-8",
    )
    checked = validate_test_deck(deck, manifest, "dc_op")
    assert "simulator_temperature" in checked["required_facts"]


def test_audits_declared_dc_analysis_direct_dut_and_raw_net(tmp_path: Path) -> None:
    deck = tmp_path / "input.scs"
    deck.write_text(
        "// Design cell name: fixture_tb\nparameters VBE=0.70 VCE=1.10\n"
        "XDUT (C_RF B_RF 0 0) fixture_device\nVCE (VCE_BIAS 0) vsource dc=VCE\n"
        "dcOp dc\n",
        encoding="utf-8",
    )
    checked = validate_test_deck(deck, _manifest(), "dc_op")
    assert checked["analysis"] == "dc"
    assert checked["raw_outputs"] == ["/B_RF"]


def test_audits_design_cell_wrapped_onto_a_second_comment_line(tmp_path: Path) -> None:
    manifest = _manifest()
    manifest["oa"]["cell"] = "fixture_tb_with_a_long_generated_name"
    manifest["maestro"]["cell"] = "fixture_tb_with_a_long_generated_name"
    deck = tmp_path / "input.scs"
    deck.write_text(
        "// Design cell name:\n// fixture_tb_with_a_long_generated_name\n"
        "parameters VBE=0.70 VCE=1.10\n"
        "XDUT (C_RF B_RF 0 0) fixture_device\nVCE (VCE_BIAS 0) vsource dc=VCE\n"
        "dcOp dc\n",
        encoding="utf-8",
    )

    checked = validate_test_deck(deck, manifest, "dc_op")

    assert "design_cell" in checked["required_facts"]


def test_audits_top_level_expanded_fixture_without_xdut(tmp_path: Path) -> None:
    deck = tmp_path / "input.scs"
    deck.write_text(
        "// Design cell name: fixture_tb\nparameters VBE=0.70 VCE=1.10\n"
        "Q0 (C_RF B_RF 0 0) fixture_bjt\nVCE (C_RF 0) vsource dc=VCE\ndcOp dc\n",
        encoding="utf-8",
    )
    checked = validate_test_deck(deck, _manifest(), "dc_op")
    assert "design_implementation" in checked["required_facts"]


def test_rejects_deck_missing_declared_terminal(tmp_path: Path) -> None:
    deck = tmp_path / "input.scs"
    deck.write_text(
        "// Design cell name: fixture_tb\nparameters VBE=0.70 VCE=1.10 VIN=1m\n"
        "XDUT (C_RF B_RF 0 0) fixture_device\nhb1 hb funds=[FIN] maxharms=[5]\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="terminal_VCE"):
        validate_test_deck(deck, _manifest(), "hb_1tone")


def test_hb_requires_explicit_frequency_fundamentals() -> None:
    manifest = _manifest()
    manifest["tests"][2]["analysis"]["options"].pop("fundfreqs")
    with pytest.raises(ValueError, match="fundamental fields"):
        validate_manifest(manifest)


def test_hb_frequency_vectors_encode_as_skill_lists() -> None:
    assert analysis_options({"fundfreqs": ["(FIN)"], "funds": None, "maxharms": ["5"]}) == '(("fundfreqs" ("(FIN)")) ("funds" nil) ("maxharms" ("5")))'


def test_shared_skill_atom_encodes_scalars_lists_and_nil() -> None:
    assert skill_atom(True) == "t"
    assert skill_atom(None) == "nil"
    assert skill_atom(["(FIN)", "(LO)"]) == '("(FIN)" "(LO)")'
    assert skill_atom([None, "noise"]) == '(nil "noise")'


def test_accepts_dc_plus_two_independent_ac_excitations() -> None:
    manifest = _manifest()
    manifest["tests"] = [
        manifest["tests"][0],
        {"name": "y_base", "analysis": {"name": "ac", "options": {}}, "variables": {"AC_B": "1", "AC_C": "0"}, "outputs": [{"name": "/VBE/PLUS", "output_type": "terminal", "signal_name": "/VBE/PLUS"}]},
        {"name": "y_collector", "analysis": {"name": "ac", "options": {}}, "variables": {"AC_B": "0", "AC_C": "1"}, "outputs": [{"name": "/VCE/PLUS", "output_type": "terminal", "signal_name": "/VCE/PLUS"}]},
    ]
    validate_manifest(manifest)
    assert selected_test(manifest, "y_collector")["analysis"]["name"] == "ac"


def test_audits_direct_fixture_device_with_a_different_reference_plane(tmp_path: Path) -> None:
    manifest = _manifest()
    manifest["oa"]["cell"] = "direct_two_port"
    manifest["maestro"]["cell"] = "direct_two_port"
    deck = tmp_path / "input.scs"
    deck.write_text(
        "// Design cell name: direct_two_port\nparameters VBE=0.70 VCE=1.10\n"
        "XDUT (C B_RF 0 0) fixture_device\nVCE (C 0) vsource dc=VCE\ndcOp dc\n",
        encoding="utf-8",
    )
    assert validate_test_deck(deck, manifest, "dc_op")["analysis"] == "dc"


def test_readback_export_uses_a_named_background_session(tmp_path: Path) -> None:
    class Maestro:
        def __init__(self) -> None:
            self.calls: list[tuple[str, tuple[object, ...], dict[str, object]]] = []

        def open_session(self, *args: object, **kwargs: object) -> str:
            self.calls.append(("open_session", args, kwargs))
            return "background_session"

        def create_netlist_for_corner(self, test: str, corner: str, output: str, **kwargs: object) -> None:
            self.calls.append(("create_netlist_for_corner", (test, corner, output), kwargs))
            deck = Path(output) / "netlist" / "input.scs"
            deck.parent.mkdir(parents=True)
            deck.write_text(
                "// Design cell name: fixture_tb\nparameters VBE=0.70 VCE=1.10\n"
                "Q0 (C_DUT B_DUT 0 0) fixture_bjt\ndcOp dc\n",
                encoding="utf-8",
            )

        def close_session(self, *args: object, **kwargs: object) -> None:
            self.calls.append(("close_session", args, kwargs))

    class Client:
        def __init__(self) -> None:
            self.maestro = Maestro()

    contract = {
        "kind": "maestro_saved_setup_export_contract",
        "oa": {"library": "fixture_lib", "cell": "fixture_tb"},
        "maestro": {"library": "fixture_lib", "cell": "fixture_tb", "corner": "Nominal", "simulator": "spectre"},
        "variables": {"VBE": "0.70", "VCE": "1.10"},
        "tests": [{"name": "dc_op", "analysis": {"name": "dc", "options": {}}, "variables": {}, "outputs": [{"name": "VB_DUT", "output_type": "net", "signal_name": "/B_DUT"}]}],
    }
    client = Client()

    export_readback_test_netlist(client, contract, "dc_op", tmp_path)

    assert client.maestro.calls == [
        ("open_session", ("fixture_lib", "fixture_tb"), {"view": "maestro"}),
        ("create_netlist_for_corner", ("dc_op", "Nominal", str(tmp_path)), {"session": "background_session"}),
        ("close_session", ("background_session",), {}),
    ]


def test_waits_for_asynchronous_maestro_netlist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deck = tmp_path / "netlist" / "input.scs"
    sleep_calls: list[float] = []

    def materialize_after_first_poll(delay: float) -> None:
        sleep_calls.append(delay)
        deck.parent.mkdir(parents=True, exist_ok=True)
        deck.write_text("// completed deck\n", encoding="utf-8")

    monkeypatch.setattr("codify_virtuoso.cadence.maestro_multi_analysis.time.sleep", materialize_after_first_poll)

    _wait_for_nonempty_deck(deck, timeout=1.0)

    assert sleep_calls == [0.25]


def test_rejects_analysis_option_that_only_looks_like_a_maestro_job_sweep() -> None:
    manifest = _manifest()
    manifest["tests"][2]["analysis"]["options"]["designVar"] = "VIN"
    with pytest.raises(ValueError, match="use parametric_sweep"):
        validate_manifest(manifest)


def test_accepts_ac_frequency_range_with_a_maestro_parametric_sweep() -> None:
    manifest = _manifest()
    manifest["tests"][1] = {
        "name": "ac_small_signal",
        "analysis": {
            "name": "ac",
            "options": {
                "start": "100M",
                "stop": "200G",
                "incrType": "Linear",
                "stepTypeLin": "Step Size",
                "step": "999.5M",
            },
        },
        "variables": {},
        "parametric_sweep": {"variable": "VBE", "values": ["0.65", "0.70"]},
        "outputs": [{"name": "/C_RF", "output_type": "net", "signal_name": "/C_RF"}],
    }

    validate_manifest(manifest)


def test_hb_deck_requires_concrete_fundfreqs_and_maxharms(tmp_path: Path) -> None:
    deck = tmp_path / "input.scs"
    deck.write_text(
        "// Design cell name: fixture_tb\nparameters VBE=0.70 VCE=1.10 VIN=1m\n"
        "XDUT (C_RF B_RF 0 0) fixture_device\nVCE (VCE_BIAS 0) vsource dc=VCE\nhb1 hb fundfreqs=[(FIN)] maxharms=[5]\n",
        encoding="utf-8",
    )
    checked = validate_test_deck(deck, _manifest(), "hb_1tone")
    assert "hb_fundfreqs" in checked["required_facts"]


def test_hb_deck_accepts_continued_maxharms_option(tmp_path: Path) -> None:
    deck = tmp_path / "input.scs"
    deck.write_text(
        "// Design cell name: fixture_tb\nparameters VBE=0.70 VCE=1.10 VIN=1m\n"
        "XDUT (C_RF B_RF 0 0) fixture_device\nVCE (VCE_BIAS 0) vsource dc=VCE\n"
        "sweephb sweep param=VIN start=1m stop=1 {\n"
        "  hb1 hb fundfreqs=[(FIN)]\n+ maxharms=[5]\n}\n",
        encoding="utf-8",
    )
    checked = validate_test_deck(deck, _manifest(), "hb_1tone")
    assert {"hb_fundfreqs", "hb_maxharms"} <= set(checked["required_facts"])


def test_accepts_point_output_and_excludes_it_from_deck_raw_audit(tmp_path: Path) -> None:
    manifest = _manifest()
    manifest["tests"][2]["outputs"].append({"name": "Gain_HB_dB", "output_type": "point", "expression": "difference(Pout_dBm Pin_dBm)"})
    validate_manifest(manifest)
    deck = tmp_path / "input.scs"
    deck.write_text(
        "// Design cell name: fixture_tb\nparameters VBE=0.70 VCE=1.10 VIN=1m\n"
        "XDUT (C_RF B_RF 0 0) fixture_device\nVCE (VCE_BIAS 0) vsource dc=VCE\nhb1 hb fundfreqs=[(FIN)] maxharms=[5]\n",
        encoding="utf-8",
    )
    assert validate_test_deck(deck, manifest, "hb_1tone")["raw_outputs"] == ["/VCE/PLUS"]


def test_writer_uses_expression_argument_for_point_output(monkeypatch: pytest.MonkeyPatch) -> None:
    class Maestro:
        def __init__(self) -> None:
            self.calls: list[tuple[str, tuple[object, ...], dict[str, object]]] = []
        def __getattr__(self, name: str):
            def call(*args: object, **kwargs: object):
                self.calls.append((name, args, kwargs))
                return "session" if name == "open_session" else None
            return call
    class Client:
        def __init__(self) -> None:
            self.maestro = Maestro()
        def execute_skill(self, *_args: object, **_kwargs: object):
            from types import SimpleNamespace
            return SimpleNamespace(output="()", errors=[])
    manifest = _manifest()
    manifest["tests"][0]["outputs"].append({"name": "PDC", "output_type": "point", "expression": "0"})
    client = Client()
    monkeypatch.setattr("codify_virtuoso.cadence.maestro_multi_analysis.maestro_view_exists", lambda *_args, **_kwargs: False)
    apply_setup(client, manifest)
    point_calls = [kwargs for name, _args, kwargs in client.maestro.calls if name == "add_output" and kwargs["output_type"] == "point"]
    assert point_calls == [{"output_type": "point", "session": "session", "expr": "0"}]


def test_extend_setup_creates_only_missing_declared_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    class Maestro:
        def __init__(self) -> None: self.calls = []
        def __getattr__(self, name: str):
            def call(*args, **kwargs): self.calls.append((name, args, kwargs)); return "session" if name == "open_session" else None
            return call
    class Client:
        def __init__(self) -> None: self.maestro = Maestro()
        def execute_skill(self, text, **_kwargs):
            from types import SimpleNamespace
            if text.startswith("maeGetSetup"): output = '("dc_op" "ac_small_signal")'
            else: output = '()'
            return SimpleNamespace(output=output, errors=[])
    client = Client()
    monkeypatch.setattr("codify_virtuoso.cadence.maestro_multi_analysis.maestro_view_exists", lambda *_args, **_kwargs: True)
    extend_setup(client, _manifest())
    assert [args[0] for name, args, _kwargs in client.maestro.calls if name == "create_test"] == ["hb_1tone"]


def test_sync_saved_analysis_options_changes_only_explicit_test(monkeypatch: pytest.MonkeyPatch) -> None:
    class Maestro:
        def __init__(self) -> None: self.calls = []
        def __getattr__(self, name: str):
            def call(*args, **kwargs): self.calls.append((name, args, kwargs)); return "session" if name == "open_session" else None
            return call
    class Client:
        def __init__(self) -> None: self.maestro = Maestro()
    client = Client()
    applied = sync_saved_analysis_options(client, _manifest(), ["hb_1tone"])
    calls = [args for name, args, _kwargs in client.maestro.calls if name == "set_analysis"]
    assert [call[:2] for call in calls] == [("hb_1tone", "hb")]
    assert applied["hb_1tone"]["options"]["maxharms"] == ["5"]


def test_sync_saved_variables_updates_only_manifest_variables() -> None:
    class Maestro:
        def __init__(self) -> None: self.calls = []
        def __getattr__(self, name: str):
            def call(*args, **kwargs): self.calls.append((name, args, kwargs)); return "session" if name == "open_session" else None
            return call
    class Client:
        def __init__(self) -> None: self.maestro = Maestro()
    manifest = _manifest()
    manifest["variables"]["TEMP"] = "25"
    client = Client()
    applied = sync_saved_variables(client, manifest)
    calls = [(args[:2], kwargs) for name, args, kwargs in client.maestro.calls if name == "set_var"]
    assert len(calls) == 7
    assert {args for args, _kwargs in calls} == {("VBE", "0.70"), ("VCE", "1.10"), ("VIN", "1m")}
    assert all(kwargs["type_name"] == "test" for _args, kwargs in calls)
    assert applied == {
        "dc_op": {"VBE": "0.70", "VCE": "1.10"},
        "ac_small_signal": {"VBE": "0.70", "VCE": "1.10"},
        "hb_1tone": {"VBE": "0.70", "VCE": "1.10", "VIN": "1m"},
    }


def test_accepts_named_non_default_design_and_maestro_views() -> None:
    manifest = _manifest()
    manifest["oa"]["view"] = "schematic_alt"
    manifest["maestro"]["view"] = "maestro_alt"
    validate_manifest(manifest)


def test_rejects_an_unsafe_design_view_name() -> None:
    manifest = _manifest()
    manifest["oa"]["view"] = 'schematic" "x'
    with pytest.raises(ValueError):
        validate_manifest(manifest)
