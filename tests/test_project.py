from __future__ import annotations

import ast
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

import poe2_companion
from poe2_companion import secret_storage, storage
from poe2_companion.hotkeys import PRICE_CHECK_KEY_OPTIONS
from poe2_companion.log_watcher import (
    filter_unallocated_passives,
    parse_log_line,
    scan_log_for_passive_allocations,
    scan_recent_history,
)
from poe2_companion.models import SkillGroup
from poe2_companion.ui_text_utils import decode_skill_line, encode_skill_group

ROOT = Path(__file__).resolve().parents[1]


def _read_main_ui_sources() -> str:
    pkg = ROOT / "poe2_companion"
    parts = [
        (pkg / name).read_text(encoding="utf-8")
        for name in (
            "ui_main.py",
            "ui_dashboard_tab.py",
            "ui_market_tab.py",
            "ui_builds_tab.py",
            "ui_settings_tab.py",
        )
    ]
    return "\n".join(parts)


class VersionAndDocsTests(unittest.TestCase):
    def test_package_version_matches_windows_metadata(self) -> None:
        version_info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
        match = re.search(r"filevers=\((\d+),\s*(\d+),\s*(\d+),", version_info)
        self.assertIsNotNone(match)
        expected = ".".join(match.groups())
        self.assertEqual(poe2_companion.__version__, expected)

    def test_requirements_include_runtime_dependencies(self) -> None:
        requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        self.assertIn("pyside6", requirements)
        self.assertIn("pywebview", requirements)
        self.assertIn("psutil", requirements)
        self.assertNotIn("networkx", requirements)

    def test_readme_hotkeys_are_accurate(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("`F10`", readme)
        self.assertNotIn("`F6`, `F10` o `Ctrl+D`", readme)

    def test_price_hotkey_options_do_not_include_f10(self) -> None:
        options = set(PRICE_CHECK_KEY_OPTIONS)
        self.assertTrue({"F9", "F6", "Ctrl+D"}.issubset(options))
        self.assertNotIn("F10", options)


class SecretStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._data_dir = storage.DATA_DIR
        self._settings_file = storage.SETTINGS_FILE
        storage.DATA_DIR = self.tmp
        storage.SETTINGS_FILE = self.tmp / "settings.json"

    def tearDown(self) -> None:
        storage.DATA_DIR = self._data_dir
        storage.SETTINGS_FILE = self._settings_file
        self._tmp.cleanup()

    def _require_dpapi(self) -> None:
        if not secret_storage.protect_secret("probe"):
            self.skipTest("DPAPI de Windows no disponible en este entorno")

    def test_protect_and_unprotect_round_trip(self) -> None:
        self._require_dpapi()
        token = "abc123-session-token"
        blob = secret_storage.protect_secret(token)
        self.assertTrue(secret_storage.is_protected_blob(blob))
        self.assertNotIn(token, blob)
        self.assertEqual(secret_storage.unprotect_secret(blob), token)

    def test_legacy_plaintext_session_is_migrated(self) -> None:
        self._require_dpapi()
        token = "legacy-plaintext-token"
        storage.SETTINGS_FILE.write_text(
            json.dumps(
                {
                    "client_txt_path": "C:\\Logs\\Client.txt",
                    "poesessid": token,
                    "overlay_visible": False,
                }
            ),
            encoding="utf-8",
        )

        loaded = storage.load_settings()
        self.assertEqual(loaded["poesessid"], token)

        raw = storage.SETTINGS_FILE.read_text(encoding="utf-8")
        self.assertNotIn(token, raw)
        self.assertNotIn('"poesessid"', raw)
        self.assertIn("poesessid_protected", raw)

        storage.save_settings(loaded)
        self.assertNotIn(token, storage.SETTINGS_FILE.read_text(encoding="utf-8"))

    def test_clearing_session_removes_protected_blob(self) -> None:
        self._require_dpapi()
        token = "token-to-remove"
        settings = {"client_txt_path": "C:\\Logs\\Client.txt", "poesessid": token}
        storage.save_settings(settings)
        self.assertIn("poesessid_protected", storage.SETTINGS_FILE.read_text(encoding="utf-8"))

        settings["poesessid"] = ""
        storage.save_settings(settings)
        raw = storage.SETTINGS_FILE.read_text(encoding="utf-8")
        self.assertNotIn(token, raw)
        self.assertNotIn("poesessid", raw)


class RefactorSmokeTests(unittest.TestCase):
    def test_extracted_metric_card_alias_is_imported(self) -> None:
        source = _read_main_ui_sources()
        tree = ast.parse(source)
        imported_aliases = {
            alias.asname or alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module == "ui_common_widgets"
            for alias in node.names
        }
        self.assertIn("_make_metric_card", imported_aliases)
        self.assertIn("_make_metric_card(", source)


class DataLossRegressionTests(unittest.TestCase):
    def test_skill_notes_survive_editor_round_trip(self) -> None:
        original = SkillGroup(
            main_skill="Maul",
            supports=["Brutality", "Martial Tempo"],
            notes="Genera Rage en forma de oso",
        )
        line = encode_skill_group(original)
        self.assertIn(" // NOTAS: Genera Rage en forma de oso", line)
        self.assertEqual(decode_skill_line(line), original)

    def test_editor_is_flushed_before_view_refresh(self) -> None:
        source = _read_main_ui_sources()
        self.assertIn("def _flush_build_editor_to_memory", source)
        self.assertIn("_flush_build_editor_to_memory()", source.split("def _refresh_all_views")[1])
        self.assertIn("_editor_loaded_build_id", source)

    def test_campaign_counters_are_dynamic(self) -> None:
        ui = _read_main_ui_sources()
        dialog = (ROOT / "poe2_companion" / "ui_common_widgets.py").read_text(encoding="utf-8")
        self.assertNotIn("0/17", ui)
        self.assertNotIn("24 Puntos", ui)
        self.assertNotIn("24 Puntos", dialog)
        self.assertIn("len(CAMPAIGN_ZONE_TIPS)", ui)
        self.assertIn("len(CAMPAIGN_ZONE_TIPS)", dialog)

    def test_import_overwrite_requires_confirmation(self) -> None:
        source = _read_main_ui_sources()
        self.assertIn("Build existente detectada", source)
        self.assertIn("Reemplazar etapas", source)
        self.assertIn("Fusionar sin borrar", source)
        self.assertIn("def _apply_imported_build", source)


class CaptureDiagnosticsTests(unittest.TestCase):
    def test_capture_payload_has_status_reason_and_log(self) -> None:
        source = (ROOT / "poe2_companion" / "webview_capture.py").read_text(encoding="utf-8")
        for token in (
            '"status": self.status',
            '"reason": self.reason',
            '"page_state": self.page_state',
            '"log_file": str(self.log_path)',
            "def on_window_closing",
            "window.events.closing += on_closing",
            "def report_state",
            "INJECT_WITH_RETRY_JS",
        ):
            self.assertIn(token, source)

    def test_ui_reports_capture_failures_and_timeouts(self) -> None:
        source = _read_main_ui_sources()
        for token in (
            "readyReadStandardError",
            "def _on_capture_timeout",
            "def _archive_failed_capture",
            "def _describe_capture",
            "Captura de Mobalytics no completada",
        ):
            self.assertIn(token, source)
        self.assertNotIn("int(exit_status)", source)
        self.assertIn('getattr(exit_status, "value", exit_status)', source)

    def test_capture_api_writes_partial_draft_on_close(self) -> None:
        from poe2_companion.webview_capture import _CaptureApi

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            output = tmp_path / "capture.json"
            log = tmp_path / "capture.log"
            api = _CaptureApi(output, str(log))
            api.report_state("challenge")
            api.add_stage({"title": "Build", "stage": {"name": "Acto 1"}})
            api.on_window_closing()

            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "partial")
            self.assertIn("cerró sin pulsar", payload["reason"])
            self.assertEqual(payload["page_state"], "challenge")
            self.assertEqual(len(payload["captured_stages"]), 1)
            self.assertIn("log_file", payload["diagnostics"])
            self.assertTrue(log.is_file())

    def test_capture_subprocess_receives_log_path(self) -> None:
        main_source = (ROOT / "poe2_companion" / "main.py").read_text(encoding="utf-8")
        ui_source = _read_main_ui_sources()
        self.assertIn("sys.argv[4]", main_source)
        self.assertIn("str(self._capture_log_path)", ui_source)


class ExtractionQualityTests(unittest.TestCase):
    def test_js_uses_real_mobalytics_selectors(self) -> None:
        source = (ROOT / "poe2_companion" / "webview_capture.py").read_text(encoding='utf-8')
        for token in (
            "[data-socket-skill-slug]",
            "[data-socket-gem-slug]",
            'a[data-testid="static-data-widget"][href*="/poe-2/database/"]',
            "tree_summary",
            "evidence: entityEvidence.slice(0, 80),",
            "quality: {",
            "allTabLabels.has(s.toLowerCase())",
            ".slice(0, 12);",
        ):
            self.assertIn(token, source)
        self.assertNotIn('a[href*="/poe-2/"], [data-tooltip], svg text, img[alt]', source)

    def test_quality_summary_separates_data_from_evidence(self) -> None:
        from poe2_companion.mobalytics_importer import summarize_capture_quality

        payload = {
            "captured_stages": [
                {
                    "skills": [{"main_skill": "Viper Strike"}],
                    "gear_notes": ["Daggers: Glass Shank @ level 1"],
                    "passives": [],
                    "evidence": [{"kind": "gem", "label": "Viper Strike"}],
                    "quality": {"warnings": ["sin notas de equipo"]},
                },
                {
                    "skills": [{"main_skill": "Ethereal Knives"}],
                    "gear_notes": [],
                    "evidence": [
                        {"kind": "gem", "label": "Ethereal Knives"},
                        {"kind": "item", "label": "Rawhide Belt"},
                    ],
                },
            ]
        }
        q = summarize_capture_quality(payload)
        self.assertEqual(q["stages"], 2)
        self.assertEqual(q["skills"], 2)
        self.assertEqual(q["gear"], 1)
        self.assertEqual(q["evidence"], 3)
        self.assertTrue(q["complete"])
        self.assertIn("1 etapa(s) sin notas de equipo", q["warnings"])
        self.assertNotIn("sin notas de equipo", q["warnings"])

    def test_incomplete_capture_is_flagged(self) -> None:
        from poe2_companion.mobalytics_importer import summarize_capture_quality

        payload = {
            "captured_stages": [
                {
                    "skills": [],
                    "gear_notes": [],
                    "raw_items": [f"etiqueta {i}" for i in range(372)],
                    "passives": ["5. Passive Tree"],
                }
            ]
        }
        q = summarize_capture_quality(payload)
        self.assertFalse(q["complete"])
        self.assertEqual(q["evidence"], 372)
        self.assertIn("sin grupos de gemas", q["warnings"])
        self.assertIn("sin notas de equipo", q["warnings"])

    def test_partial_stage_warnings_are_contextual(self) -> None:
        from poe2_companion.mobalytics_importer import summarize_capture_quality

        payload = {
            "captured_stages": [
                {
                    "skills": [{"main_skill": f"Skill {i}"}],
                    "gear_notes": [f"Daggers: item {i}"] if i in (1, 3, 7) else [],
                    "evidence": [{"kind": "gem", "label": f"Skill {i}"}],
                    "quality": {
                        "warnings": [] if i in (1, 3, 7) else ["sin notas de equipo"]
                    },
                }
                for i in range(1, 11)
            ]
        }
        q = summarize_capture_quality(payload)
        self.assertEqual(q["stages"], 10)
        self.assertEqual(q["skills"], 10)
        self.assertEqual(q["gear"], 3)
        self.assertTrue(q["complete"])
        self.assertIn("7 etapa(s) sin notas de equipo", q["warnings"])
        self.assertNotIn("sin notas de equipo", q["warnings"])

    def test_tree_summary_is_reported_as_info_not_passives(self) -> None:
        from poe2_companion.mobalytics_importer import summarize_capture_quality

        q = summarize_capture_quality(
            {
                "captured_stages": [
                    {
                        "skills": [{"main_skill": "Viper Strike"}],
                        "gear_notes": ["Daggers: Glass Shank"],
                        "passives": [],
                        "tree_summary": ["[Passive Tree] main: 106 123"],
                    }
                ]
            }
        )
        self.assertEqual(q["passives"], 0)
        self.assertEqual(q["tree_summary"], 1)
        self.assertIn("no se pudieron extraer nodos del árbol", q["info"])

    def test_importer_keeps_tree_summary_and_evidence(self) -> None:
        from poe2_companion.mobalytics_importer import build_from_webview_capture

        guide = build_from_webview_capture(
            {
                "title": "Shadow Daggers",
                "url": "https://mobalytics.gg/poe-2/builds/shadow-daggers",
                "captured_stages": [
                    {
                        "variant_name": "Level 1-13 (Act 1)",
                        "min_level": 1,
                        "max_level": 13,
                        "skills": [
                            {
                                "main_skill": "Viper Strike",
                                "supports": ["Escalating Poison"],
                            }
                        ],
                        "tree_summary": ["[Passive Tree] main: 106 123"],
                        "evidence": [{"kind": "item", "label": "Glass Shank"}],
                        "gameplay_notes": "[The Beach] Dual wielding.",
                    }
                ],
            },
            known_uniques=set(),
        )
        stage = guide.stages[0]
        self.assertIn("Resumen del árbol", stage.gameplay_notes)
        self.assertEqual(stage.skills[0].main_skill, "Viper Strike")
        self.assertEqual(stage.skills[0].supports, ["Escalating Poison"])
        self.assertEqual(stage.name, "Level 1-13 (Act 1)")

    def test_ui_summary_uses_quality_not_raw_equipment_lines(self) -> None:
        source = _read_main_ui_sources()
        self.assertNotIn("líneas de equipo", source)
        self.assertIn("notas de equipo", source)
        self.assertIn("summarize_capture_quality", source)
        self.assertIn("Captura incompleta de Mobalytics", source)
        self.assertIn("resumen(es) de árbol", source)
        self.assertIn('q["info"]', source)


class TreeSyncRegressionTests(unittest.TestCase):
    def test_replace_import_preserves_existing_passives(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage
        from poe2_companion.ui_main import MainWindow

        existing = BuildGuide(
            title="Build anterior",
            stages=[
                BuildStage(
                    name="Level 1-13 (Act 1)",
                    passives=["Resolute Technique", "Iron Reflexes"],
                )
            ],
        )
        captured = BuildGuide(
            title="Mobalytics",
            stages=[BuildStage(name="Level 1-13 (Act 1)", passives=[])],
        )
        MainWindow._apply_imported_build(existing, captured, replace=True)
        self.assertEqual(existing.title, "Mobalytics")
        self.assertEqual(
            existing.stages[0].passives, ["Resolute Technique", "Iron Reflexes"]
        )

    def test_merge_allocated_passives_keeps_character_history(self) -> None:
        from poe2_companion.ui_main import MainWindow

        old = [{"id": "aaa", "name": "A"}, {"id": "bbb", "name": "B"}]
        scanned = [{"id": "bbb", "name": "B"}, {"id": "ccc", "name": "C"}]
        merged = MainWindow._merge_allocated_passives(old, scanned)
        self.assertEqual([e["id"] for e in merged], ["aaa", "bbb", "ccc"])

    def test_capture_summary_does_not_claim_tree_nodes(self) -> None:
        from poe2_companion.ui_main import MainWindow

        payload = {
            "captured_stages": [
                {
                    "skills": [{"main_skill": "Viper Strike"}],
                    "gear_notes": ["Daggers: Glass Shank"],
                    "passives": [],
                    "tree_summary": ["[Passive Tree] main: 106 123"],
                }
            ]
        }
        text = MainWindow._describe_capture(payload, True)
        self.assertIn("sin nodos para el mapa 1:1", text)
        self.assertNotIn("+1 resumen(es) de árbol", text)

    def test_tree_and_overlay_warn_when_stage_has_no_passives(self) -> None:
        tree_src = (ROOT / "poe2_companion" / "ui_tree_viewer.py").read_text(encoding="utf-8")
        overlay_src = (ROOT / "poe2_companion" / "ui_overlay.py").read_text(encoding="utf-8")
        main_src = _read_main_ui_sources()
        self.assertIn("_last_passives_missing", tree_src)
        self.assertIn("no trae nodos de pasiva reconocibles", tree_src)
        self.assertIn("Sin nodos de pasiva en esta etapa", tree_src)
        self.assertNotIn("Sin nodos de pasiva en esta etapa", overlay_src)
        self.assertIn("no trae nodos de pasiva", main_src)
        self.assertIn("_merge_allocated_passives", main_src)

    def test_tree_viewer_has_immediate_next_step_card_and_shortcuts(self) -> None:
        tree_src = (ROOT / "poe2_companion" / "ui_tree_viewer.py").read_text(encoding="utf-8")
        for frag in (
            "self.next_step_card",
            "self.lbl_next_step_title",
            "self.lbl_next_step_detail",
            "self.tree_progress",
            "Objetivos completados",
            "👉 PASO 1 (SIGUIENTE):",
            "QShortcut(QKeySequence(key), self)",
            "self._shortcut_next_step",
            "self._shortcut_toggle_full_build",
            "Atajos: <b>N</b> siguiente · <b>B</b> build completa · <b>F</b> vista completa.",
        ):
            self.assertIn(frag, tree_src)


class ItemEvaluatorRegressionTests(unittest.TestCase):
    def _lightning_build(self):
        from poe2_companion.models import BuildGuide, BuildStage, SkillGroup

        return BuildGuide(
            title="Lightning Arrow Deadeye",
            class_name="Ranger",
            ascendancy="Deadeye",
            stages=[
                BuildStage(
                    name="Act 1-3",
                    skills=[SkillGroup(main_skill="Lightning Arrow", supports=["Lightning Attunement", "Added Lightning Damage"])],
                    gear_notes=["Prioriza daño de rayo y vida."],
                    gameplay_notes="Escala lightning damage, no fire.",
                )
            ],
            key_mechanics=["Daño de rayo / shock"],
        )

    def test_infer_build_damage_types_detects_lightning_not_fire(self) -> None:
        from poe2_companion.item_evaluator import infer_build_damage_types

        types = infer_build_damage_types(self._lightning_build())
        self.assertGreaterEqual(types.get("lightning", 0.0), 0.5)
        self.assertLess(types.get("fire", 0.0), 0.2)

    def test_off_build_fire_damage_is_not_marked_as_upgrade(self) -> None:
        from poe2_companion.item_evaluator import DetailedItem, compare_item_against_equipped, score_item_for_build
        from poe2_companion.models import CharacterState

        build = self._lightning_build()
        char = CharacterState(name="Tester", class_or_ascendancy="Deadeye", level=20)
        equipped = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Anillo viejo", base_type="Iron Ring",
            stats_extracted={"life": 40.0, "lightning_res": 20.0},
        )
        old_score = score_item_for_build(equipped, build, char_level=20).score_float
        from poe2_companion.item_evaluator import equip_item_in_character_slot
        equip_item_in_character_slot(char, equipped, old_score)

        candidate = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Anillo fuego", base_type="Ruby Ring",
            stats_extracted={"life": 40.0, "lightning_res": 20.0, "flat_fire": 2.0},
        )
        new_score = score_item_for_build(candidate, build, char_level=20).score_float
        comp = compare_item_against_equipped(candidate, new_score, char, damage_types=score_item_for_build(candidate, build, 20).damage_types)
        self.assertIsNotNone(comp)
        assert comp is not None
        self.assertFalse(comp.is_upgrade)
        reasons = " ".join(comp.reasons).lower()
        self.assertTrue(
            ("fuego" in reasons) or ("mínimo" in reasons) or ("afinidad" in reasons),
            reasons,
        )

    def test_aligned_lightning_damage_can_be_upgrade_with_baseline(self) -> None:
        from poe2_companion.item_evaluator import (
            DetailedItem, compare_item_against_equipped, equip_item_in_character_slot, score_item_for_build,
        )
        from poe2_companion.models import CharacterState

        build = self._lightning_build()
        char = CharacterState(name="Tester", class_or_ascendancy="Deadeye", level=20)
        equipped = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Anillo viejo", base_type="Iron Ring",
            stats_extracted={"life": 30.0},
        )
        old_score = score_item_for_build(equipped, build, char_level=20).score_float
        equip_item_in_character_slot(char, equipped, old_score)

        candidate = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Anillo rayo", base_type="Topaz Ring",
            stats_extracted={"life": 55.0, "lightning_res": 30.0, "flat_lightning": 12.0},
        )
        fit = score_item_for_build(candidate, build, char_level=20)
        comp = compare_item_against_equipped(candidate, fit.score_float, char, damage_types=fit.damage_types)
        self.assertIsNotNone(comp)
        assert comp is not None
        self.assertTrue(comp.is_upgrade)
        self.assertGreater(comp.pct_improvement, 0)

    def test_no_baseline_never_claims_upgrade(self) -> None:
        from poe2_companion.item_evaluator import DetailedItem, compare_item_against_equipped, score_item_for_build
        from poe2_companion.models import CharacterState

        build = self._lightning_build()
        char = CharacterState(name="Tester", class_or_ascendancy="Deadeye", level=20)
        candidate = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Anillo rayo", base_type="Topaz Ring",
            stats_extracted={"life": 90.0, "lightning_res": 40.0, "flat_lightning": 20.0},
        )
        fit = score_item_for_build(candidate, build, char_level=20)
        comp = compare_item_against_equipped(candidate, fit.score_float, char, damage_types=fit.damage_types)
        self.assertIsNotNone(comp)
        assert comp is not None
        self.assertFalse(comp.is_upgrade)
        self.assertIn("F10", " ".join(comp.reasons))

    def test_ui_mentions_damage_types_and_real_baseline(self) -> None:
        overlay = (ROOT / "poe2_companion" / "ui_overlay.py").read_text(encoding="utf-8")
        main = _read_main_ui_sources()
        self.assertIn("Daño buscado", overlay)
        self.assertIn("Por qué", overlay)
        self.assertIn("format_build_damage_types", main)
        self.assertIn("Daño buscado", main)

    def test_ring_comparison_checks_both_equipped_rings(self) -> None:
        from poe2_companion.item_evaluator import (
            DetailedItem, compare_item_against_equipped, equip_item_in_character_slot, score_item_for_build,
        )
        from poe2_companion.models import CharacterState

        build = self._lightning_build()
        char = CharacterState(name="Tester", class_or_ascendancy="Deadeye", level=20)
        r1 = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Anillo A", base_type="Iron Ring",
            stats_extracted={"life": 60.0, "lightning_res": 20.0},
        )
        r2 = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Anillo B", base_type="Topaz Ring",
            stats_extracted={"life": 90.0, "lightning_res": 40.0},
        )
        equip_item_in_character_slot(char, r1, score_item_for_build(r1, build, 20).score_float)
        equip_item_in_character_slot(char, r2, score_item_for_build(r2, build, 20).score_float)
        candidate = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Anillo nuevo", base_type="Topaz Ring",
            stats_extracted={"life": 45.0},
        )
        fit = score_item_for_build(candidate, build, 20)
        comp = compare_item_against_equipped(candidate, fit.score_float, char, damage_types=fit.damage_types)
        self.assertIsNotNone(comp)
        assert comp is not None
        self.assertIn(comp.slot_key, ("ring1", "ring2"))
        self.assertTrue(any("ambos anillos" in r.lower() for r in comp.reasons))

    def test_off_build_damage_is_explained_without_baseline(self) -> None:
        from poe2_companion.item_evaluator import DetailedItem, compare_item_against_equipped, score_item_for_build
        from poe2_companion.models import CharacterState

        build = self._lightning_build()
        char = CharacterState(name="Tester", class_or_ascendancy="Deadeye", level=20)
        candidate = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Anillo fuego", base_type="Ruby Ring",
            stats_extracted={"flat_fire": 10.0},
        )
        fit = score_item_for_build(candidate, build, 20)
        comp = compare_item_against_equipped(candidate, fit.score_float, char, damage_types=fit.damage_types)
        self.assertIsNotNone(comp)
        assert comp is not None
        reasons = " ".join(comp.reasons).lower()
        self.assertIn("f10", reasons)
        self.assertIn("fuego", reasons)
        self.assertFalse(comp.is_upgrade)

    def test_runtime_checks_include_data_dir_and_report(self) -> None:
        import tempfile
        from pathlib import Path
        from poe2_companion.runtime_checks import check_data_dir, format_runtime_checks_report

        with tempfile.TemporaryDirectory() as td:
            res = check_data_dir(str(Path(td) / "data"))
            self.assertTrue(res.ok)
            report = format_runtime_checks_report([res])
            self.assertIn("[OK]", report)
            self.assertIn("data_dir", report)

    def test_ui_has_diagnostics_copy_reregister_and_damage_override(self) -> None:
        main = _read_main_ui_sources()
        runtime = (ROOT / "poe2_companion" / "runtime_checks.py").read_text(encoding="utf-8")
        for fragment in (
            "Copiar reporte",
            "Re-registrar atajos",
            "build_damage_override",
            "Por qué",
        ):
            self.assertIn(fragment, main)
        self.assertIn("format_runtime_checks_report", runtime)

    def test_inventory_batch_scan_compares_and_persists(self) -> None:
        from poe2_companion.item_evaluator import (
            DetailedItem, compare_item_against_inventory, equip_item_in_character_slot, score_item_for_build,
        )
        from poe2_companion.models import CharacterState
        from poe2_companion.storage import load_characters, save_characters

        build = self._lightning_build()
        char = CharacterState(name="Tester", class_or_ascendancy="Deadeye", level=20)
        # Dos anillos en inventario escaneado (lote)
        weak = DetailedItem(item_class="Rings", trade_category="accessory.ring", rarity="Rare", name="A", base_type="Iron Ring", stats_extracted={"life": 20.0})
        strong = DetailedItem(item_class="Rings", trade_category="accessory.ring", rarity="Rare", name="B", base_type="Topaz Ring", stats_extracted={"life": 80.0, "lightning_res": 30.0, "flat_lightning": 10.0})
        from poe2_companion.item_evaluator import serialize_equipped_item, infer_equipment_slot_family
        for it in (weak, strong):
            e = serialize_equipped_item(it, score_item_for_build(it, build, 20).score_float)
            e["slot_family"] = infer_equipment_slot_family(it)
            char.inventory_items.append(e)

        candidate = DetailedItem(item_class="Rings", trade_category="accessory.ring", rarity="Rare", name="C", base_type="Topaz Ring", stats_extracted={"life": 60.0, "lightning_res": 20.0})
        fit = score_item_for_build(candidate, build, 20)
        comp = compare_item_against_inventory(candidate, fit.score_float, char, damage_types=fit.damage_types)
        self.assertIsNotNone(comp)
        assert comp is not None
        self.assertIn("inventario escaneado", " ".join(comp.reasons).lower())

        # Persistencia
        import tempfile, os
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            from poe2_companion import storage
            old_file = storage.CHARACTERS_FILE
            try:
                storage.CHARACTERS_FILE = Path(td) / "characters.json"
                save_characters({"Tester": char})
                loaded = load_characters()["Tester"]
                self.assertEqual(len(loaded.inventory_items), 2)
            finally:
                storage.CHARACTERS_FILE = old_file

    def test_ui_has_inventory_batch_mode_controls(self) -> None:
        main = _read_main_ui_sources()
        overlay = (ROOT / "poe2_companion" / "ui_overlay.py").read_text(encoding="utf-8")
        for frag in (
            "inventory_scan_mode",
            "Modo lote inventario",
            "Limpiar inventario escaneado",
            "_add_item_to_scanned_inventory",
            "tbl_inventory_scan",
            "_set_selected_inventory_as_equipped",
            "_delete_selected_inventory_item",
            "set_inventory_scan_mode",
        ):
            self.assertIn(frag, main + overlay)
        self.assertIn("MODO LOTE INVENTARIO ACTIVO", overlay)


class BuildPresentationTests(unittest.TestCase):
    def test_dashboard_has_quick_summary_and_section_tabs(self) -> None:
        main = _read_main_ui_sources()
        for frag in (
            "TU BUILD EN 30 SEGUNDOS",
            "self.lbl_quick_now",
            "self.lbl_quick_combo",
            "self.guide_tabs",
            "🧭 Árbol",
            "💎 Gemas",
            "🛡️ Equipo",
            "🔥 Cómo jugar",
            "🏆 Decisiones",
            "🧠 Mecánicas",
            "self.lbl_quick_now.setText",
        ):
            self.assertIn(frag, main)
        self.assertNotIn("guide_sub_stack", main)
        self.assertNotIn("btn_view_combo_quests", main)

    def test_overlay_prioritizes_attributes_gear_then_skills(self) -> None:
        overlay = (ROOT / "poe2_companion" / "ui_overlay.py").read_text(encoding="utf-8")
        for frag in (
            "👉 AHORA: 1️⃣",
            "self.btn_tab_now",
            "🎯 Prioridades",
            "🧬 Atributos",
            "self.btn_tab_attributes",
            "self.attributes_lay",
            "ATRIBUTOS QUE BUSCA TU BUILD",
            "build_attributes",
            "damage_summary",
            "3️⃣ HABILIDADES SIGUIENTES",
            "target_tab = 1",
        ):
            self.assertIn(frag, overlay)
        self.assertNotIn("btn_tab_tree", overlay)
        self.assertNotIn("tree_steps_lay", overlay)
        self.assertNotIn("next_tree_steps", overlay)

    def test_main_feeds_build_attributes_to_overlay_without_tree_steps(self) -> None:
        main = _read_main_ui_sources()
        self.assertIn("build_attributes = self._market_preferred_attributes()", main)
        self.assertIn("build_attributes=build_attributes", main)
        self.assertIn("damage_summary=damage_summary", main)
        self.assertNotIn("next_tree_steps=next_tree_steps", main)


class MarketAttributeSearchTests(unittest.TestCase):
    def test_attribute_query_parser_maps_aliases(self) -> None:
        from poe2_companion.trade_api import Poe2TradeClient

        client = Poe2TradeClient()
        parsed, unknown = client.parse_attribute_query("spirit>=20 spell_gems>=2 all_attr>=10 int>=30")
        self.assertEqual(unknown, [])
        self.assertEqual(parsed, [("spell_gems", 2), ("spirit", 20), ("all_attr", 10), ("intelligence", 30)])

    def test_search_by_attributes_never_filters_by_name_or_base(self) -> None:
        from unittest.mock import patch
        from poe2_companion.trade_api import Poe2TradeClient, TradeSearchResult

        client = Poe2TradeClient()
        client.stat_ids = {
            "spirit": "explicit.spirit",
            "spell_gems": "explicit.spell_gems",
            "all_attr": "explicit.all_attr",
        }
        captured: dict[str, object] = {}

        def fake_fetch(**kwargs):
            captured.update(kwargs)
            return TradeSearchResult(
                item_query="x", league="x", query_id="id", total_found=3,
                trade_url="url", min_price_label="", median_price_label="",
            )

        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            client.search_by_attributes("spirit>=20 spell_gems>=2", league="Standard")
        payload = captured["payload"]
        query = payload["query"]  # type: ignore[index]
        self.assertNotIn("name", query)
        self.assertNotIn("term", query)
        self.assertNotIn("type", query)
        self.assertNotIn("type_filters", query.get("filters", {}))
        self.assertEqual(len(query["stats"][0]["filters"]), 2)
        self.assertIn("Atributos buscados", captured["filters_summary"])

    def test_attribute_search_can_be_restricted_to_slot_family(self) -> None:
        from unittest.mock import patch
        from poe2_companion.trade_api import Poe2TradeClient, TradeSearchResult

        client = Poe2TradeClient()
        client.stat_ids = {"spirit": "explicit.spirit", "spell_gems": "explicit.spell_gems"}
        captured: dict[str, object] = {}

        def fake_fetch(**kwargs):
            captured.update(kwargs)
            return TradeSearchResult(
                item_query="x", league="x", query_id="id", total_found=2,
                trade_url="url", min_price_label="", median_price_label="",
            )

        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            client.search_by_attributes("spirit>=20 spell_gems>=2", slot_family="amulet")
        query = captured["payload"]["query"]  # type: ignore[index]
        self.assertEqual(
            query["filters"]["type_filters"]["filters"]["category"]["option"], "accessory.amulet"
        )
        self.assertNotIn("name", query)

    def test_rare_search_payload_has_no_item_name_or_type(self) -> None:
        from unittest.mock import patch
        from poe2_companion.item_evaluator import DetailedItem
        from poe2_companion.trade_api import Poe2TradeClient, TradeSearchResult

        client = Poe2TradeClient()
        client.stat_ids = {
            "spell_gems": "explicit.spell_gems",
            "spirit": "explicit.spirit",
            "mana": "explicit.mana",
            "intelligence": "explicit.int",
            "total_life": "pseudo.life",
            "total_ele_res": "pseudo.res",
        }
        captured: dict[str, object] = {}

        def fake_fetch(**kwargs):
            captured.update(kwargs)
            return TradeSearchResult(
                item_query="x", league="x", query_id="id", total_found=5,
                trade_url="url", min_price_label="", median_price_label="",
            )

        item = DetailedItem(
            item_class="Amulets", trade_category="accessory.amulet", rarity="Rare",
            name="Collar", base_type="Solar Amulet",
            stats_extracted={"spell_gem_levels": 2.0, "spirit": 30.0, "mana": 60.0,
                             "intelligence": 25.0, "life": 70.0, "total_ele_res": 45.0},
        )
        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            client.search_rare_item_market(item, league="Standard", slot_family="ring")
        query = captured["payload"]["query"]  # type: ignore[index]
        self.assertNotIn("name", query)
        self.assertNotIn("term", query)
        self.assertNotIn("type", query)
        self.assertEqual(
            query["filters"]["type_filters"]["filters"]["category"]["option"], "accessory.ring"
        )
        self.assertIn("Ranura: ring", captured["filters_summary"])
        stat_ids = [f["id"] for f in query["stats"][0]["filters"]]
        self.assertIn("explicit.spell_gems", stat_ids)
        self.assertIn("explicit.spirit", stat_ids)
        self.assertEqual(stat_ids.index("explicit.spell_gems"), 0)
        self.assertLess(stat_ids.index("explicit.spirit"), stat_ids.index("pseudo.life"))

    def test_serialized_items_store_slot_family(self) -> None:
        from poe2_companion.item_evaluator import DetailedItem, serialize_equipped_item

        ring = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="A", base_type="Iron Ring", stats_extracted={"life": 20.0},
        )
        self.assertEqual(serialize_equipped_item(ring, 50.0)["slot_family"], "ring")

    def test_ui_market_is_attribute_based(self) -> None:
        main = _read_main_ui_sources()
        self.assertIn("Buscar por Atributos", main)
        self.assertIn("Atributos priorizados por la build", main)
        self.assertNotIn("Escribe un único en inglés", main)
        # Los únicos usos permitidos de search_unique_market( son live+fallback para entradas 'unique:' en Watchlist batch.
        self.assertEqual(main.count("search_unique_market("), 2)
        self.assertIn('startswith("unique:")', main)

    def test_visible_strings_have_no_mojibake(self) -> None:
        # Un '?' entre letras es el patrón típico de mojibake (PESTA?A, expl?citos...).
        pattern = re.compile(r"[A-Za-zÁÉÍÓÚáéíóúñÑ]\?[A-Za-zÁÉÍÓÚáéíóúñÑ]")
        for path in sorted((ROOT / "poe2_companion").glob("*.py")):
            src = path.read_text(encoding="utf-8")
            for i, line in enumerate(src.splitlines(), 1):
                self.assertIsNone(
                    pattern.search(line),
                    f"Mojibake en {path.name}:{i}: {line.strip()[:100]}",
                )
        main = _read_main_ui_sources()
        for bad in ("?? Datos locales", "bytes ? modificado", "? Build activa", "{'s?'"):
            self.assertNotIn(bad, main)
        self.assertIn("📁 Datos locales (ruta)", main)
        self.assertIn("🧩 Build activa", main)
        self.assertIn("Árbol", main)

    def test_market_inventory_panel_starts_collapsed(self) -> None:
        main = _read_main_ui_sources()
        self.assertIn("self.inv_panel.setVisible(False)", main)
        self.assertIn("evalúa el objeto bajo el cursor, sin Ctrl+C manual", main)


class MobalyticsPassiveTreeImportTests(unittest.TestCase):
    """Regresiones para el árbol real que Mobalytics expone en __PRELOADED_STATE__."""

    def test_collect_passive_tree_extracts_real_node_ids_and_names(self) -> None:
        from poe2_companion.mobalytics_importer import _collect_passive_tree

        pt = {
            "mainTree": {
                "selectedSlugs": ["node-50084", "node-28446", "node-50084"],
                "priorityList": [
                    {"slug": "node-18505", "name": "Crushing Verdict", "description": "passive-slow-attacks10"}
                ],
            },
            "ascendancyTree": {"selectedSlugs": ["node-12345"]},
            "set1Tree": {"selectedSlugs": ["node-23456"]},
        }
        out: list[str] = []
        _collect_passive_tree(pt, out)
        self.assertEqual(len(out), 2)
        self.assertIn("50084", out[0])
        self.assertIn("28446", out[0])
        self.assertIn("12345", out[0])
        self.assertIn("23456", out[0])
        self.assertEqual(out[0].count("50084"), 1)
        self.assertIn("Crushing Verdict", out[1])

    def test_extract_preloaded_state_passives_from_html(self) -> None:
        from poe2_companion.mobalytics_importer import _extract_preloaded_state_passives

        state = {
            "buildVariants": {
                "values": [
                    {
                        "passiveTree": {
                            "mainTree": {
                                "selectedSlugs": ["node-50084", "node-28446"],
                                "priorityList": [{"name": "Battle Trance"}],
                            }
                        }
                    }
                ]
            }
        }
        html = (
            "<html><script>window.__PRELOADED_STATE__="
            + json.dumps(state)
            + ";</script></html>"
        )
        out = _extract_preloaded_state_passives(html)
        self.assertEqual(len(out), 2)
        self.assertIn("50084", out[0])
        self.assertIn("Battle Trance", out[1])

    def test_capture_quality_and_build_keep_tree_ids(self) -> None:
        from poe2_companion.mobalytics_importer import (
            build_from_webview_capture,
            summarize_capture_quality,
        )

        payload = {
            "title": "Bear Druid",
            "captured_stages": [
                {
                    "variant_name": "Act 1",
                    "skills": [{"main_skill": "Furious Slam", "supports": ["Rapid Attacks"]}],
                    "passives": ["Nodos Árbol IDs: 50084, 28446"],
                    "tree_summary": ["[Passive Tree] main: 108 116"],
                }
            ],
        }
        quality = summarize_capture_quality(payload)
        self.assertEqual(quality["passives"], 1)
        self.assertEqual(quality["info"], "")
        guide = build_from_webview_capture(payload)
        self.assertTrue(
            any("Nodos Árbol IDs" in line for line in guide.stages[0].passives)
        )

    def test_tree_data_resolves_mobalytics_ids(self) -> None:
        from poe2_companion.tree_data import PassiveTreeGraph

        graph = PassiveTreeGraph()
        graph.ensure_loaded()
        main_targets, _asc_targets = graph.extract_target_nodes_from_stage(
            ["Nodos Árbol IDs: 50084, 28446"], set(), "Druid"
        )
        self.assertIn(50084, main_targets)
        self.assertIn(28446, main_targets)

    def test_canonical_ascendancy_names_accept_spanish_and_case(self) -> None:
        from poe2_companion.mobalytics_importer import canonical_ascendancy_name

        self.assertEqual(canonical_ascendancy_name("Infiltrador"), "Infiltrator")
        self.assertEqual(canonical_ascendancy_name("infiltrator"), "Infiltrator")
        self.assertEqual(canonical_ascendancy_name(" Asesino "), "Assassin")
        self.assertEqual(canonical_ascendancy_name("Shaman"), "Shaman")

    def test_capture_uses_tree_nodes_to_detect_changed_ascendancy(self) -> None:
        from poe2_companion.mobalytics_importer import build_from_webview_capture

        # Título antiguo Assassin, pero los nodos reales pertenecen a Infiltrator.
        payload = {
            "title": "SiahZ Perma Eclipse Shadow Assassin",
            "captured_stages": [
                {
                    "variant_name": "Endgame",
                    "skills": [{"main_skill": "Ethereal Knives"}],
                    "passives": ["Nodos Árbol IDs: 1226, 45406, 50084"],
                }
            ],
        }
        guide = build_from_webview_capture(payload)
        self.assertEqual(guide.ascendancy, "Infiltrator")
        self.assertEqual(guide.class_name, "Shadow")

        payload["ascendancy"] = "Infiltrador"
        self.assertEqual(build_from_webview_capture(payload).ascendancy, "Infiltrator")

    def test_resync_replaces_stages_and_updates_ascendancy(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage
        from poe2_companion.ui_main import MainWindow

        old = BuildGuide(
            title="Shadow antiguo",
            ascendancy="Assassin",
            stages=[BuildStage(name="Endgame", passives=["Nodos antiguos"])],
        )
        new = BuildGuide(
            title="Shadow nuevo",
            ascendancy="Infiltrador",
            stages=[BuildStage(name="Endgame", passives=["Nodos Árbol IDs: 1226, 45406"])],
        )
        MainWindow._apply_imported_build(old, new, replace=True)
        self.assertEqual(old.ascendancy, "Infiltrator")
        self.assertEqual(old.stages[0].passives, ["Nodos Árbol IDs: 1226, 45406"])

    def test_pob2_roundtrip_preserves_tree_ids_gems_and_notes(self) -> None:
        from poe2_companion.mobalytics_importer import export_pob2_code, looks_like_pob_code, parse_pob2_code
        from poe2_companion.models import BuildGuide, BuildStage, SkillGroup

        guide = BuildGuide(
            title="Mi Build",
            class_name="Shadow",
            ascendancy="Infiltrator",
            source_url="https://example.test/build",
            stages=[
                BuildStage(
                    name="Endgame",
                    min_level=60,
                    max_level=100,
                    passives=["Nodos Árbol IDs: 50084, 28446, 1226", "Resumen extra"],
                    skills=[SkillGroup(main_skill="Ethereal Knives", supports=["Biting Frost", "Fork"])],
                    unique_items=["Headhunter"],
                    gameplay_notes="Nota importante",
                )
            ],
        )
        code = export_pob2_code(guide)
        self.assertTrue(looks_like_pob_code(code))
        out = parse_pob2_code(code)
        self.assertEqual(out.class_name, "Shadow")
        self.assertEqual(out.ascendancy, "Infiltrator")
        self.assertEqual(out.import_source, "pob")
        self.assertTrue(any("50084" in ln and "28446" in ln for ln in out.stages[0].passives))
        self.assertEqual(out.stages[0].skills[0].main_skill, "Ethereal Knives")
        self.assertIn("Biting Frost", out.stages[0].skills[0].supports)
        self.assertTrue(any("Nota importante" in (st.gameplay_notes or "") for st in out.stages))

    def test_progression_advisor_surfaces_level_alerts(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState, SkillGroup
        from poe2_companion.progression_advisor import get_next_level_alerts

        build = BuildGuide(
            stages=[
                BuildStage(
                    name="Campana",
                    min_level=1,
                    max_level=30,
                    skills=[SkillGroup(main_skill="Ethereal Knives", supports=["Biting Frost"])],
                )
            ]
        )
        alerts = get_next_level_alerts(CharacterState(name="X", level=25), build)
        self.assertTrue(any("Ethereal Knives" in a for a in alerts))

    def test_tree_status_counts_real_ids_and_manual_overrides(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState
        from poe2_companion.tree_data import PassiveTreeGraph

        graph = PassiveTreeGraph()
        graph.ensure_loaded()
        build = BuildGuide(
            stages=[BuildStage(passives=["Nodos Árbol IDs: 1226, 45406, 999999"])]
        )
        raw = " ".join(build.stages[0].passives)
        import re

        ids = [int(x) for x in re.findall(r"\b\d{3,6}\b", raw)]
        real = [n for n in ids if n in graph.nodes]
        self.assertEqual(real, [1226, 45406])

        char = CharacterState(
            name="X",
            allocated_passives=[{"name": "Perfect Crime", "id": "1226", "source": "log"}],
            manual_allocated_passive_ids=[45406],
            manual_unallocated_passive_ids=[1226],
        )
        allocated = graph.resolve_allocated_from_client_log(
            char.allocated_passives, class_name="Shadow", ascendancy="Infiltrator"
        )
        allocated = (allocated | set(char.manual_allocated_passive_ids)) - set(char.manual_unallocated_passive_ids)
        self.assertIn(45406, allocated)
        self.assertNotIn(1226, allocated)

    def test_model_new_fields_roundtrip(self) -> None:
        from poe2_companion.models import BuildGuide, CharacterState

        b = BuildGuide(import_source="pob", last_synced_at="2026-01-01", source_fingerprint="abc")
        b2 = BuildGuide.from_dict(b.to_dict())
        self.assertEqual(b2.import_source, "pob")
        self.assertEqual(b2.last_synced_at, "2026-01-01")
        c = CharacterState(name="X", manual_allocated_passive_ids=[1, 2], manual_unallocated_passive_ids=[3], campaign_completed_keys=["act1:clearfell"])
        c2 = CharacterState.from_dict(c.to_dict())
        self.assertEqual(c2.manual_allocated_passive_ids, [1, 2])
        self.assertEqual(c2.manual_unallocated_passive_ids, [3])
        self.assertEqual(c2.campaign_completed_keys, ["act1:clearfell"])

    def test_tree_data_accepts_canonical_and_spanish_ascendancy(self) -> None:
        from poe2_companion.tree_data import PassiveTreeGraph

        graph = PassiveTreeGraph()
        graph.ensure_loaded()
        meta = graph.get_ascendancy_meta("Infiltrador")
        self.assertIsNotNone(meta)
        self.assertEqual(str(meta.get("name", "")), "Infiltrator")
        self.assertIsNotNone(graph.get_ascendancy_start_id("Infiltrador"))

        _main, asc_targets = graph.extract_target_nodes_from_stage(
            ["Nodos Árbol IDs: 1226, 45406"], set(), "Infiltrador"
        )
        self.assertIn(1226, asc_targets)
        self.assertIn(45406, asc_targets)

    def test_webview_js_harvests_preloaded_state_per_variant(self) -> None:
        from poe2_companion.webview_capture import INJECT_TOOLBAR_JS

        self.assertIn("window.__PRELOADED_STATE__", INJECT_TOOLBAR_JS)
        self.assertIn("selectedSlugs", INJECT_TOOLBAR_JS)
        self.assertIn("harvestNextJsEmbeddedData(variantIndex, activeVariantId)", INJECT_TOOLBAR_JS)
        self.assertIn("data-key", INJECT_TOOLBAR_JS)
        self.assertIn(
            "extractCurrentPageStage(tabs[i].label, lo, hi, true, i, vKey)", INJECT_TOOLBAR_JS
        )

    def test_ui_exposes_packages_a_to_e_entrypoints(self) -> None:
        main = _read_main_ui_sources()
        self.assertIn("Exportar PoB2", main)
        self.assertIn("Importar PoB2 archivo", main)
        self.assertIn("Copiar búsqueda", main)
        self.assertIn("Qué Recoger", main)
        self.assertIn("get_next_level_alerts", main)
        self.assertIn("Cambios detectados", main)

        advisor = (ROOT / "poe2_companion" / "progression_advisor.py").read_text(encoding="utf-8")
        self.assertIn("CAMPAIGN_MILESTONES", advisor)


class PassiveLogTests(unittest.TestCase):
    def test_unallocated_line_is_not_parsed_as_allocation(self) -> None:
        ev = parse_log_line(
            "2026/12/17 23:18:28 54993812 f4ab5976 [INFO Client 2916] "
            "Successfully unallocated passive skill id: dagger18, name: Sharpened Storm"
        )
        self.assertIsNotNone(ev)
        self.assertEqual(ev.kind, "passive_unallocated")
        self.assertEqual(ev.data["id"], "dagger18")

    def test_allocated_and_reward_lines_still_parse(self) -> None:
        alloc = parse_log_line(
            "2026/12/19 22:38:48 11670906 f4ab5b1d [INFO Client 14548] "
            "Successfully allocated passive skill id: dexterity41, name: Attribute"
        )
        self.assertIsNotNone(alloc)
        self.assertEqual(alloc.kind, "passive_allocated")
        self.assertEqual(alloc.data["id"], "dexterity41")

        reward = parse_log_line(
            "2026/12/19 20:21:34 3437250 3ef23181 [INFO Client 14548] "
            ": You have received 2 Weapon Set Passive Skill Points."
        )
        self.assertIsNotNone(reward)
        self.assertEqual(reward.kind, "passive_reward")
        self.assertTrue(reward.data["weapon_set"])

    def test_full_scan_applies_unallocations_and_ignores_other_characters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "Client.txt"
            log.write_text(
                "\n".join(
                    [
                        "2026/12/19 22:00:00 [INFO Client 1] Successfully allocated passive skill id: a1, name: Alpha",
                        "2026/12/19 22:00:01 [INFO Client 1] Successfully allocated passive skill id: b2, name: Beta",
                        "2026/12/19 22:00:02 [INFO Client 1] Successfully unallocated passive skill id: a1, name: Alpha",
                        "2026/12/19 22:00:03 [INFO Client 1] Successfully unallocated passive skill id: old9, name: Old",
                        "2026/12/19 22:00:04 [INFO Client 1] : You have received 2 Passive Skill Points.",
                    ]
                ),
                encoding="utf-8",
            )
            entries = scan_log_for_passive_allocations(str(log))
            self.assertEqual([e["id"] for e in entries], ["b2"])

    def test_recent_scan_keeps_final_state_after_unallocate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "Client.txt"
            log.write_text(
                "\n".join(
                    [
                        "2026/12/19 22:00:00 [INFO Client 1] : Exilia (Infiltrador) is now level 10",
                        "2026/12/19 22:00:01 [INFO Client 1] Successfully allocated passive skill id: a1, name: Alpha",
                        "2026/12/19 22:00:02 [INFO Client 1] Successfully unallocated passive skill id: a1, name: Alpha",
                        "2026/12/19 22:00:03 [INFO Client 1] Successfully allocated passive skill id: b2, name: Beta",
                    ]
                ),
                encoding="utf-8",
            )
            chars, last, unallocated = scan_recent_history(str(log))
            self.assertEqual(last, "Exilia")
            self.assertEqual([e["id"] for e in chars["Exilia"].allocated_passives], ["b2"])
            self.assertEqual(unallocated, {"a1"})

    def test_unallocate_with_app_closed_does_not_resurrect_passive(self) -> None:
        # La app cerrada guardó a1 en el historial; el log posterior dice que se quitó.
        saved = [
            {"id": "a1", "name": "Alpha", "time": "2026/12/18 10:00:00"},
            {"id": "b2", "name": "Beta", "time": "2026/12/18 10:01:00"},
        ]
        remaining = filter_unallocated_passives(saved, {"a1"})
        self.assertEqual([e["id"] for e in remaining], ["b2"])
        # Sin bajas explícitas el historial queda intacto.
        self.assertEqual(filter_unallocated_passives(saved, set()), saved)

    def test_startup_merge_applies_log_unallocations(self) -> None:
        main = _read_main_ui_sources()
        self.assertIn("scanned, last_active, unallocated_keys = scan_recent_history(path, ignored_characters=ignored_low)", main)
        self.assertIn("filter_unallocated_passives(", main)


class DistributionHygieneTests(unittest.TestCase):
    FORBIDDEN = (
        "builds.json",
        "builds.json.bak",
        "characters.json",
        "settings.json",
        "crafting_projects.json",
        "session_history.json",
        "filter_config.json",
        "crash_error.log",
        "logs",
    )

    def test_seed_data_is_generic(self) -> None:
        seed = ROOT / "build_seed_data"
        for name in ("poe2_tree_1_0_v3.json", "icon_index.json", "trade_catalog_cache.json", "uniques_db.json"):
            self.assertTrue((seed / name).is_file(), f"Falta {name} en build_seed_data")
        for name in self.FORBIDDEN:
            self.assertFalse((seed / name).exists(), f"{name} no debe estar en build_seed_data")

    def test_local_data_is_restored_but_not_packaged(self) -> None:
        # dist/data puede contener datos personales: el release los restaura a propósito
        # después de empaquetar. Lo que no puede pasar es que entren en el ZIP.
        ps = (ROOT / "scripts" / "build_release.ps1").read_text(encoding="utf-8")
        self.assertIn("DATA_RESTORED", ps)
        data = ROOT / "dist" / "PoE2Companion" / "data"
        if not data.exists():
            return
        with zipfile.ZipFile(ROOT / "dist" / "PoE2Companion-Windows.zip") as archive:
            entries = {name.replace("\\", "/") for name in archive.namelist()}
        for path in data.iterdir():
            if path.is_file() and path.name in self.FORBIDDEN:
                self.assertFalse(
                    any(entry.endswith(f"/data/{path.name}") for entry in entries),
                    f"{path.name} está en dist/data local pero no debe estar en el ZIP",
                )

    def test_runtime_diagnostics_reports_data_dir_and_file_status(self) -> None:
        main = _read_main_ui_sources()
        self.assertIn("Datos locales (ruta)", main)
        self.assertIn("builds.json.bak", main)
        self.assertIn("characters.json", main)
        self.assertIn("settings.json", main)
        self.assertIn("DATA_DIR", main)

    def test_release_script_preserves_local_data(self) -> None:
        ps = (ROOT / "scripts" / "build_release.ps1").read_text(encoding="utf-8")
        self.assertIn("DATA_BACKUP", ps)
        self.assertIn("DATA_RESTORED", ps)
        self.assertIn("Compress-Archive", ps)
        self.assertLess(ps.index("Compress-Archive"), ps.index("DATA_RESTORED"))
        self.assertIn("DATA_BACKUP_REMOVED", ps)
        self.assertLess(ps.index("DATA_RESTORED"), ps.index("DATA_BACKUP_REMOVED"))
        # El respaldo solo se borra cuando la restauración terminó bien.
        self.assertIn("if (-not (Test-Path -LiteralPath $distData))", ps)

    def test_release_script_has_no_mojibake(self) -> None:
        ps = (ROOT / "scripts" / "build_release.ps1").read_text(encoding="utf-8")
        for bad in ("fall?", "c?digo", "despu?s"):
            self.assertNotIn(bad, ps)
        self.assertIn("falló", ps)
        self.assertIn("código", ps)
        self.assertIn("después", ps)

    def test_zip_has_no_personal_files(self) -> None:
        zip_path = ROOT / "dist" / "PoE2Companion-Windows.zip"
        if not zip_path.is_file():
            self.skipTest("ZIP de release no generado en este entorno")
        with zipfile.ZipFile(zip_path) as archive:
            names = {name.replace("\\", "/") for name in archive.namelist()}
        for name in self.FORBIDDEN:
            self.assertFalse(
                any(Path(entry).name == name for entry in names),
                f"{name} no debe estar en el ZIP (ni en /data/ ni en la raíz)",
            )


class TreePhasesAndPartsTests(unittest.TestCase):
    def test_infer_level_range_handles_41_to_maps(self) -> None:
        from poe2_companion.mobalytics_importer import infer_level_range_from_label

        lo, hi, _zones = infer_level_range_from_label("🔰41-Maps", 4, 6)
        self.assertEqual((lo, hi), (41, 65))

    def test_tree_viewer_does_not_mix_mapping_into_leveling_stage(self) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from poe2_companion.icon_manager import IconManager
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState
        from poe2_companion.tree_data import PassiveTreeGraph
        from poe2_companion.ui_tree_viewer import PassiveTreeViewerWidget

        _app = QApplication.instance() or QApplication([])
        graph = PassiveTreeGraph()
        graph.ensure_loaded()
        icons = IconManager(graph)
        viewer = PassiveTreeViewerWidget(graph, icons, on_toggle_stage_passive=lambda _n: None)
        self.assertTrue(viewer._show_step_numbers)

        # Simula el orden real de Mobalytics: Mapping en índice 0 y 1-21 en índice 1
        mapping_stage = BuildStage(
            id="st_map",
            name="⭐Mapping",
            min_level=65,
            max_level=100,
            passives=["Nodos Árbol IDs: 10364, 42857, 7576, 33866, 49220, 36778, 36479, 12925, 61196, 56045"],
        )
        early_stage = BuildStage(
            id="st_early",
            name="🔰1-21",
            min_level=1,
            max_level=21,
            passives=["Nodos Árbol IDs: 10364, 42857"],
        )
        build = BuildGuide(
            title="Test Shadow",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[mapping_stage, early_stage],
        )
        char = CharacterState(name="Tester", level=5, class_or_ascendancy="Shadow")

        # Verificar tanto en 'current' (defecto) como en 'up_to_current'
        for mode in ("current", "up_to_current"):
            viewer._phase_mode = mode
            pos = viewer.cmb_phase_mode.findData(mode)
            if pos >= 0:
                viewer.cmb_phase_mode.setCurrentIndex(pos)
            viewer.refresh_tree_state(char, build, early_stage)
            self.assertNotIn(49220, viewer._last_targets, f"No debe mezclar Mapping en modo {mode}")
            self.assertIn(10364, viewer._last_targets)
            self.assertIn(42857, viewer._last_targets)

        # Verificar orden cronológico de píldoras/entries
        ordered = viewer._ordered_stage_entries(build.stages)
        self.assertEqual(ordered[0][1].id, "st_early")
        self.assertEqual(ordered[1][1].id, "st_map")


class MarketRedesignTests(unittest.TestCase):
    def test_market_tab_has_new_visual_elements_and_preserves_contracts(self) -> None:
        main = _read_main_ui_sources()
        for frag in (
            "MarketHeroCard",
            "AttrChipBtn",
            "ItemInspectorCard",
            "MarketTable",
            "self.inv_panel.setVisible(False)",
            "Buscar por Atributos",
            "evalúa el objeto bajo el cursor, sin Ctrl+C manual",
            "_append_market_attr_chip",
        ):
            self.assertIn(frag, main)


class CraftingEngineTests(unittest.TestCase):
    def test_full_crafting_lifecycle_and_whittling_and_vaal(self) -> None:
        import random

        from poe2_companion.crafting_engine import (
            CraftedMod,
            apply_material,
            get_whittling_target_index,
            new_base_item,
            reforge_three_to_one,
            salvage_item_preview,
            to_clipboard_text,
        )
        from poe2_companion.item_evaluator import parse_detailed_clipboard_item

        rng = random.Random(42)
        it = new_base_item("gothic_dagger", ilvl=80)
        self.assertEqual(it.rarity, "Normal")

        # Normal -> Magic (1 mod)
        r = apply_material(it, "transmutation", rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertEqual(it.rarity, "Magic")
        self.assertEqual(len(it.mods), 1)

        # Magic -> 2 mods
        r = apply_material(it, "augmentation", rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertEqual(len(it.mods), 2)

        # Magic -> Rare (3 mods)
        r = apply_material(it, "regal", rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertEqual(it.rarity, "Rare")
        self.assertEqual(len(it.mods), 3)

        # Exalted -> 4 mods
        r = apply_material(it, "exalted", rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertEqual(len(it.mods), 4)

        # Chaos en PoE 2 reemplaza SOLO 1 mod (mantiene la cantidad)
        before_cnt = len(it.mods)
        r = apply_material(it, "chaos", rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertEqual(len(it.mods), before_cnt)

        # Omen of Whittling debe eliminar el mod de MENOR req_ilvl no fracturado
        it.mods[0] = CraftedMod(
            "m_hi", "prefix", "phys_pct", "{v}% increased Physical Damage", 1, 75, 130, 154, 145, ("physical",)
        )
        it.mods[1] = CraftedMod(
            "m_low", "suffix", "light_radius_w", "{v}% increased Light Radius", 1, 1, 5, 10, 7, ("utility",)
        )
        it.mods[2].req_ilvl = 60
        it.mods[3].req_ilvl = 55
        self.assertEqual(get_whittling_target_index(it), 1)
        r = apply_material(it, "chaos", active_omens={"omen_whittling"}, rng=rng)
        self.assertTrue(r.ok)
        self.assertIn("omen_whittling", r.consumed_omens)
        self.assertFalse(any(m.mod_id == "m_low" for m in r.new_item.mods))
        it = r.new_item

        # Fracturing bloquea 1 mod
        r = apply_material(it, "fracturing", rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertTrue(it.has_fractured())

        # Artificer + Runa + Calidad
        r = apply_material(it, "artificer", rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertEqual(it.sockets, 1)
        r = apply_material(it, "rune_iron", rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertEqual(it.runes, ["rune_iron"])
        r = apply_material(it, "whetstone", rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertEqual(it.quality, 5)

        # Salvage preview antes de corromper
        salv = salvage_item_preview(it)
        self.assertTrue(any("Artificer's Shard" in s for s in salv))
        self.assertTrue(any("Whetstone" in s for s in salv))

        # Texto exportado debe ser parseable por el evaluador real
        clip_txt = to_clipboard_text(it)
        det = parse_detailed_clipboard_item(clip_txt)
        self.assertIsNotNone(det)
        self.assertEqual(det.rarity, "Rare")

        # Vaal Orb corrompe e impide más orbes, pero permite cambiar runas
        r = apply_material(it, "vaal", active_omens={"omen_corruption"}, rng=rng)
        self.assertTrue(r.ok)
        it = r.new_item
        self.assertTrue(it.corrupted)
        r_blocked = apply_material(it, "exalted", rng=rng)
        self.assertFalse(r_blocked.ok)
        r_rune = apply_material(it, "rune_desert", rng=rng)
        self.assertTrue(r_rune.ok)

        # Reforja 3->1: ilvl mínimo y Waystone +1 tier
        ref_rare = reforge_three_to_one("rare_gear", (82, 74, 80), base_id="gothic_dagger", rng=rng)
        self.assertTrue(ref_rare.ok)
        self.assertEqual(ref_rare.output_ilvl, 74)
        self.assertIsNotNone(ref_rare.item_result)
        self.assertEqual(ref_rare.item_result.ilvl, 74)

        ref_ws = reforge_three_to_one("waystones", (70, 70, 70), waystone_tier=7, rng=rng)
        self.assertTrue(ref_ws.ok)
        self.assertIn("Tier 8", ref_ws.title)

    def test_catalysts_instill_build_plans_mod_pool_sim_and_market_query(self) -> None:
        import random

        from poe2_companion.crafting_engine import (
            CraftedMod,
            apply_amulet_instill,
            apply_material,
            build_market_query_from_crafted,
            generate_build_crafting_plan,
            get_available_mods_for_base,
            new_base_item,
            simulate_crafting_trials,
        )
        from poe2_companion.models import BuildGuide, BuildStage, SkillGroup

        # Catalysts solo en joyería y reemplazo de tipo
        dagger = new_base_item("gothic_dagger", ilvl=80)
        self.assertFalse(apply_material(dagger, "catalyst_flesh").ok)
        amu = new_base_item("solar_amulet", ilvl=80)
        r = apply_material(amu, "catalyst_flesh")
        self.assertTrue(r.ok)
        self.assertEqual(r.new_item.quality, 5)
        r = apply_material(r.new_item, "catalyst_flesh")
        self.assertEqual(r.new_item.quality, 10)
        r = apply_material(r.new_item, "catalyst_neural")
        self.assertEqual(r.new_item.quality, 5)
        amu = r.new_item

        # Instill solo en amuletos no corruptos
        self.assertFalse(apply_amulet_instill(dagger, "First Blood").ok)
        r_in = apply_amulet_instill(amu, "Furious Wellspring")
        self.assertTrue(r_in.ok)
        self.assertEqual(r_in.new_item.instilled_notable, "Furious Wellspring")

        # Planes personalizados por arquetipo
        druid = BuildGuide(title="Bear Druid", class_name="Druid", ascendancy="Shaman", stages=[BuildStage(skills=[SkillGroup(main_skill="Maul")])])
        shadow = BuildGuide(title="Perma Eclipse Shadow", class_name="Shadow", ascendancy="Assassin", stages=[BuildStage(skills=[SkillGroup(main_skill="Blade of Night")])])
        caster = BuildGuide(title="Arc Stormweaver", class_name="Sorceress", ascendancy="Stormweaver", stages=[BuildStage(skills=[SkillGroup(main_skill="Spark", supports=["Spell Echo"])])])

        self.assertEqual(generate_build_crafting_plan(druid, "weapon").recommended_base_id, "crumbling_maul")
        self.assertEqual(generate_build_crafting_plan(shadow, "weapon").recommended_base_id, "gothic_dagger")
        self.assertEqual(generate_build_crafting_plan(caster, "weapon").recommended_base_id, "attuned_wand")

        # Pool de mods bloquea tiers altos con ilvl bajo
        low_pool = get_available_mods_for_base("gothic_dagger", ilvl=20)
        hi_pool = get_available_mods_for_base("gothic_dagger", ilvl=82)
        low_phys = next(m for m in low_pool["prefixes"] if m["group"] == "phys_pct")
        hi_phys = next(m for m in hi_pool["prefixes"] if m["group"] == "phys_pct")
        self.assertFalse(next(t for t in low_phys["tiers"] if t["tier"] == 1)["unlocked"])
        self.assertTrue(next(t for t in hi_phys["tiers"] if t["tier"] == 1)["unlocked"])

        # Simulación Monte Carlo + Query de Mercado
        rare_d = new_base_item("gothic_dagger", ilvl=82)
        rare_d.rarity = "Rare"
        rare_d.mods = [
            CraftedMod("a", "prefix", "accuracy", "+{v} to Accuracy Rating", 2, 48, 170, 259, 210),
            CraftedMod("b", "suffix", "attack_speed", "{v}% increased Attack Speed", 1, 72, 22, 27, 25),
            CraftedMod("c", "suffix", "level_melee", "+{v} to Level of all Melee Skills", 2, 58, 3, 3, 3),
        ]
        sim = simulate_crafting_trials(rare_d, "exalted", {"phys_pct", "flat_phys"}, trials=30, rng=random.Random(1))
        self.assertEqual(sim.trials, 30)
        self.assertGreaterEqual(sim.hit_rate_pct, 0.0)
        q = build_market_query_from_crafted(rare_d)
        self.assertIn("attack_speed>=", q)
        self.assertIn("melee_gems>=", q)


class NewModulesTests(unittest.TestCase):
    def test_player_death_and_session_tracker(self) -> None:
        from poe2_companion.log_watcher import parse_log_line
        from poe2_companion.session_tracker import SessionTracker

        ev_en = parse_log_line("2026/12/20 19:00:00 12345 [INFO Client 1] : Shomla has been slain.")
        self.assertIsNotNone(ev_en)
        self.assertEqual(ev_en.kind, "player_death")
        ev_es = parse_log_line("2026/12/20 19:01:00 12346 [INFO Client 1] : Llomla ha sido asesinado.")
        self.assertIsNotNone(ev_es)
        self.assertEqual(ev_es.kind, "player_death")

        st = SessionTracker(start_ts=1000.0)
        st.on_zone_change("Hideout", now_ts=1010.0)
        st.on_zone_change("Steppe", area_level=79, now_ts=1020.0)
        st.on_death("Shomla")
        st.on_trade_whisper({"buyer": "Bob", "item": "Goldrim", "price": "2 divine"}, rates={"divine": 100.0, "chaos": 5.0})
        st.on_zone_change("Hideout", now_ts=1220.0)  # 200s map run
        sm = st.get_summary(now_ts=1300.0)
        self.assertEqual(sm["maps_completed"], 1)
        self.assertEqual(sm["deaths"], 1)
        self.assertEqual(sm["sales_count"], 1)
        self.assertAlmostEqual(sm["sales_total_ex"], 200.0)

    def test_loot_filter_and_portable_build_roundtrip(self) -> None:
        from poe2_companion.loot_filter_gen import (
            decode_portable_build_code,
            encode_portable_build_code,
            generate_poe2_loot_filter,
        )
        from poe2_companion.models import BuildGuide, BuildStage, SkillGroup

        build = BuildGuide(
            title="Test Bear Druid",
            class_name="Druid",
            ascendancy="Shaman",
            assigned_character="PrivateCharName",
            stages=[BuildStage(name="Act 1", skills=[SkillGroup(main_skill="Maul")], unique_items=["Goldrim"])],
            combo_rotation=["Roar -> Rampage"],
        )
        flt = generate_poe2_loot_filter(build, strictness="strict", min_craft_ilvl=78)
        self.assertIn("ItemLevel >= 78", flt)
        self.assertIn("Ruination Maul", flt)
        self.assertIn("Divine Orb", flt)

        code = encode_portable_build_code(build)
        self.assertTrue(code.startswith("POE2B1:"))
        decoded = decode_portable_build_code(code)
        self.assertEqual(decoded.title, build.title)
        self.assertEqual(decoded.assigned_character, "")
        self.assertEqual(decoded.combo_rotation, ["Roar -> Rampage"])

    def test_waystone_greater_perfect_orbs_f10_and_comparator(self) -> None:
        import random

        from poe2_companion.crafting_engine import (
            CraftedMod,
            analyze_waystone_danger,
            apply_material,
            compare_crafted_items,
            from_equipped_entry,
            new_base_item,
        )

        rng = random.Random(9)
        # Orbes Perfect/Greater garantizan tier alto
        dag = new_base_item("gothic_dagger", ilvl=82)
        r = apply_material(dag, "perfect_transmutation", rng=rng)
        self.assertTrue(r.ok)
        self.assertLessEqual(r.new_item.mods[0].tier, 2)
        r2 = apply_material(r.new_item, "greater_augmentation", rng=rng)
        self.assertTrue(r2.ok)
        self.assertLessEqual(r2.new_item.mods[1].tier, 3)

        # Waystone danger analysis
        ws = new_base_item("waystone_t15", ilvl=80)
        ws.rarity = "Rare"
        ws.mods = [
            CraftedMod("w1", "prefix", "ws_drop_pct", "{v}% increased Waystones found in Area", 1, 70, 50, 75, 65),
            CraftedMod("w2", "suffix", "ws_minus_max_res", "Players have -{v}% to all maximum Resistances", 1, 75, 10, 14, 12),
            CraftedMod("w3", "suffix", "ws_less_recovery", "Players have {v}% less Recovery Rate of Life and ES", 1, 72, 40, 55, 50),
        ]
        info = analyze_waystone_danger(ws)
        self.assertEqual(info["danger_level"], "¡PELIGROSO!")
        self.assertEqual(info["drop_pct"], 65)

        # Importar F10 y comparar Antes vs Después
        entry = {
            "name": "Soul Band",
            "base_type": "Ruby Ring",
            "item_class": "Ring",
            "slot_family": "ring",
            "rarity": "Rare",
            "stats": {"life_total": 62, "fire_res": 31, "cold_res": 24},
        }
        before = from_equipped_entry("ring1", entry)
        self.assertEqual(before.name, "Soul Band")
        self.assertEqual(len(before.mods), 3)
        after = apply_material(before, "exalted", rng=rng).new_item
        diff = compare_crafted_items(before, after)
        self.assertEqual(len(diff["added_mods"]), 1)
        self.assertEqual(len(diff["kept_mods"]), 3)


class FinalPolishTests(unittest.TestCase):
    def test_crafted_item_json_round_trip(self) -> None:
        from poe2_companion.crafting_engine import CraftedItem, CraftedMod

        orig = CraftedItem(
            base_id="solar_amulet",
            name="Phoenix Charm",
            base_name="Solar Amulet",
            item_class="Amulet",
            slot_family="amulet",
            ilvl=82,
            rarity="Rare",
            quality=20,
            max_sockets=1,
            sockets=1,
            runes=["rune_iron"],
            implicit="+15 to Spirit",
            corrupted_implicit="+5% to all Elemental Resistances",
            mods=[
                CraftedMod("m1", "prefix", "life", "+{v} to maximum Life", 1, 74, 90, 99, 95, ("life",), fractured=True),
                CraftedMod("m2", "suffix", "fire_res", "+{v}% to Fire Resistance", 2, 60, 36, 40, 38, ("fire", "res")),
            ],
            corrupted=True,
            catalyst_type="Life",
            instilled_notable="Mind Over Matter",
        )
        raw = orig.to_dict()
        restored = CraftedItem.from_dict(raw)
        self.assertEqual(restored.base_id, orig.base_id)
        self.assertEqual(restored.name, orig.name)
        self.assertEqual(restored.ilvl, 82)
        self.assertEqual(restored.quality, 20)
        self.assertEqual(restored.runes, ["rune_iron"])
        self.assertEqual(restored.corrupted, True)
        self.assertEqual(restored.catalyst_type, "Life")
        self.assertEqual(restored.instilled_notable, "Mind Over Matter")
        self.assertEqual(restored.corrupted_implicit, orig.corrupted_implicit)
        self.assertEqual(len(restored.mods), 2)
        self.assertTrue(restored.mods[0].fractured)
        self.assertEqual(restored.mods[0].tags, ("life",))
        self.assertEqual(restored.mods[1].value, 38)

    def test_crafting_projects_storage_round_trip(self) -> None:
        from poe2_companion.crafting_engine import new_base_item

        with tempfile.TemporaryDirectory() as tmp:
            old_dir = storage.DATA_DIR
            old_file = storage.CRAFTING_PROJECTS_FILE
            try:
                storage.DATA_DIR = Path(tmp)
                storage.CRAFTING_PROJECTS_FILE = Path(tmp) / "crafting_projects.json"
                self.assertEqual(storage.load_crafting_projects(), [])
                item = new_base_item("waystone_t15", ilvl=80)
                item.name = "Test Waystone"
                storage.save_crafting_projects([
                    {"id": "p1", "label": "Mi T15", "saved_at": "2026-12-20 19:40", "item": item.to_dict()}
                ])
                loaded = storage.load_crafting_projects()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0]["label"], "Mi T15")
                self.assertEqual(loaded[0]["item"]["base_id"], "waystone_t15")
                self.assertTrue(storage.CRAFTING_PROJECTS_FILE.is_file())
            finally:
                storage.DATA_DIR = old_dir
                storage.CRAFTING_PROJECTS_FILE = old_file

    def test_seed_index_contains_waystone_artwork_without_currency_omens(self) -> None:
        import json

        seed_idx = json.loads((ROOT / "build_seed_data" / "icon_index.json").read_text(encoding="utf-8"))
        bases = seed_idx.get("bases") or {}
        self.assertIn("waystone (tier 15)", bases)
        self.assertIn("EndgameMap15.webp", bases["waystone (tier 15)"])
        self.assertNotIn("omen of chaotic rarity", bases)
        im_src = (ROOT / "poe2_companion" / "icon_manager.py").read_text(encoding="utf-8")
        self.assertIn('"waystone":', im_src)

    def test_watchlist_batch_check_wiring(self) -> None:
        main_src = _read_main_ui_sources()
        bridges_src = (ROOT / "poe2_companion" / "ui_bridges.py").read_text(encoding="utf-8")
        self.assertIn("class WatchlistBatchBridge", bridges_src)
        self.assertIn("btn_check_wl", main_src)
        self.assertIn("def _check_all_watchlist_queries", main_src)
        self.assertIn("WatchlistBatchBridge", main_src)
        self.assertIn("crafting_projects\\.json", (ROOT / "scripts" / "build_release.ps1").read_text(encoding="utf-8"))


class EquipScanAndPaperdollTests(unittest.TestCase):
    def test_equip_hotkey_options_and_price_hotkey_isolation(self) -> None:
        from poe2_companion.hotkeys import EQUIP_KEY_OPTIONS

        self.assertTrue({"F10", "F11", "Ctrl+E", "Alt+E"}.issubset(set(EQUIP_KEY_OPTIONS.keys())))
        self.assertNotIn("F10", PRICE_CHECK_KEY_OPTIONS)

    def test_from_equipped_entry_accepts_evaluator_stat_keys(self) -> None:
        from poe2_companion.crafting_engine import from_equipped_entry

        entry = {
            "name": "Storm Treads",
            "base_type": "Silk Slippers",
            "item_class": "Boots",
            "slot_family": "boots",
            "rarity": "Rare",
            "stats": {
                "life": 72.0,
                "move_speed": 30.0,
                "all_ele_res": 12.0,
                "melee_gem_levels": 2.0,
            },
        }
        it = from_equipped_entry("boots", entry)
        rendered = " | ".join(m.render_text() for m in it.mods)
        self.assertIn("+72 to maximum Life", rendered)
        self.assertIn("30% increased Movement Speed", rendered)
        self.assertIn("+12% to all Elemental Resistances", rendered)
        self.assertIn("+2 to Level of all Melee Skills", rendered)

    def test_main_wires_equip_scan_and_live_paperdoll_refresh(self) -> None:
        main_src = _read_main_ui_sources()
        hub_src = (ROOT / "poe2_companion" / "ui_character_hub.py").read_text(encoding="utf-8")
        self.assertIn("def _on_equip_scan_mode_toggled", main_src)
        self.assertIn("def _equip_item_and_notify", main_src)
        self.assertIn("def _remove_character_equipped_slot", main_src)
        self.assertIn("def _on_equip_hotkey_changed", main_src)
        self.assertIn("self.character_hub.refresh_view(char, build)", main_src)
        self.assertIn("btn_equip_scan", hub_src)
        self.assertIn("all_ele_res", hub_src)
        self.assertIn('_ival("life", "life_total")', hub_src)
        self.assertIn("Pegar aquí", hub_src)


class ExpandedOverlayAndAutoFlowTests(unittest.TestCase):
    def test_phase_progress_computation_and_uniques(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState, SkillGroup
        from poe2_companion.phase_progress import compute_phase_progress, normalize_gem_key

        st = BuildStage(
            name="Acto 2: Progresión",
            min_level=16,
            max_level=30,
            passives=["Nodos Árbol IDs: 101, 102, 103, 104"],
            skills=[SkillGroup(main_skill="Maul (Rage)", supports=["Rapid Attacks", "Brutality"])],
            unique_items=["Goldrim", "Wanderlust"],
        )
        bg = BuildGuide(title="Bear Test", stages=[st])
        ch = CharacterState(
            name="Hero",
            level=24,
            manual_allocated_passive_ids=[101, 102],
            owned_gems=[normalize_gem_key("Maul"), normalize_gem_key("Rapid Attacks")],
            owned_uniques=["Wanderlust"],
            equipped_items={
                "helmet": {
                    "name": "Goldrim", "base_type": "Leather Cap", "score": 80.0,
                    "stats": {"all_ele_res": 30.0},
                },
                "boots": {
                    "name": "Old Boots", "base_type": "Boots", "score": 40.0,
                    "stats": {"fire_res": 10.0},
                },
            },
        )
        prog = compute_phase_progress(ch, bg, st)
        self.assertEqual(prog.passives_done, 2)
        self.assertEqual(prog.passives_total, 4)
        self.assertEqual(prog.passives_pct, 50)
        self.assertEqual(prog.gems_done, 2)
        self.assertEqual(prog.gems_total, 3)
        self.assertEqual(prog.uniques_done, 2)
        self.assertTrue(prog.uniques[0].equipped)
        self.assertTrue(prog.uniques[1].owned)
        self.assertEqual(prog.res_totals["fire_res"], 40)
        self.assertEqual(prog.res_totals["cold_res"], 30)
        self.assertEqual(prog.weakest_slot_label, "BOTAS")
        self.assertGreater(prog.overall_pct, 50)

    def test_character_owned_gems_uniques_and_session_history_round_trip(self) -> None:
        from poe2_companion.models import CharacterState
        from poe2_companion.session_tracker import SessionTracker

        ch = CharacterState(name="X", owned_gems=["maul", "brutality"], owned_uniques=["Goldrim"])
        ch2 = CharacterState.from_dict(ch.to_dict())
        self.assertEqual(ch2.owned_gems, ["maul", "brutality"])
        self.assertEqual(ch2.owned_uniques, ["Goldrim"])

        st = SessionTracker(start_ts=100.0)
        st.on_zone_change("Sandspit", area_level=65, log_timestamp="10:00:00", now_ts=110.0)
        st.on_zone_change("Hideout", log_timestamp="10:02:00", now_ts=130.0)
        st.on_death("X")
        st.on_trade_whisper({"buyer": "Bob", "item": "Goldrim", "price": "5 Exalted"}, log_timestamp="10:03:00")
        with tempfile.TemporaryDirectory() as tmp:
            old_dir = storage.DATA_DIR
            old_f = storage.SESSION_HISTORY_FILE
            try:
                storage.DATA_DIR = Path(tmp)
                storage.SESSION_HISTORY_FILE = Path(tmp) / "session_history.json"
                storage.save_session_history(st.to_dict())
                loaded = storage.load_session_history()
                st2 = SessionTracker()
                st2.load_from_dict(loaded)
                self.assertEqual(len(st2.runs), 1)
                self.assertEqual(st2.runs[0].zone, "Sandspit")
                self.assertEqual(st2.deaths, 1)
                self.assertEqual(len(st2.sales), 1)
                self.assertEqual(st2.sales[0].buyer, "Bob")
            finally:
                storage.DATA_DIR = old_dir
                storage.SESSION_HISTORY_FILE = old_f

    def test_expanded_overlay_and_autosave_wiring(self) -> None:
        overlay_src = (ROOT / "poe2_companion" / "ui_overlay.py").read_text(encoding="utf-8")
        main_src = _read_main_ui_sources()
        ps_src = (ROOT / "scripts" / "build_release.ps1").read_text(encoding="utf-8")
        for tok in ("def set_view_mode", "btn_expand", "btn_quick_scan", "expanded_tabs", "def _copy_quick_whisper_reply"):
            self.assertIn(tok, overlay_src)
        for tok in ("_editor_autosave_timer", "def _autosave_build_editor", "clip_build_banner", "compute_phase_progress", "save_session_history"):
            self.assertIn(tok, main_src)
        self.assertIn("session_history\\.json", ps_src)


class LootFilterStudioTests(unittest.TestCase):
    def test_all_presets_and_themes_generate_valid_poe2_filter_syntax(self) -> None:
        from poe2_companion.loot_filter_gen import (
            FILTER_THEMES,
            FilterConfig,
            generate_poe2_loot_filter,
            validate_poe2_filter_text,
        )
        from poe2_companion.models import BuildGuide, BuildStage

        build = BuildGuide(
            title="Test Shadow",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[BuildStage(name="Endgame", unique_items=["Astramentis", "Headhunter"])],
        )
        for preset in ("campaign", "balanced", "endgame", "uber"):
            for theme_id in FILTER_THEMES.keys():
                cfg = FilterConfig(color_theme=theme_id)
                cfg.apply_preset(preset)
                txt = generate_poe2_loot_filter(build, config=cfg)
                ok, warns, count = validate_poe2_filter_text(txt)
                self.assertTrue(ok, f"preset={preset} theme={theme_id} warns={warns}")
                self.assertGreaterEqual(count, 12)
                for cls_tok in ('"Waystones"', '"Omen"', '"Augment"', '"Uncut Skill Gems"', '"Tablet"', '"Pinnacle Keys"', '"Quest Items"'):
                    self.assertIn(cls_tok, txt)
                self.assertIn("Stellar Amulet", txt)
                self.assertIn("Heavy Belt", txt)

    def test_checklist_toggles_and_custom_bases_are_respected(self) -> None:
        from poe2_companion.loot_filter_gen import (
            FilterConfig,
            generate_poe2_loot_filter,
            get_filter_preview_samples,
            validate_poe2_filter_text,
        )

        cfg = FilterConfig(
            show_gold=False,
            show_omens=False,
            show_salvage_items=False,
            custom_highlight_bases=["Crescent Dagger"],
            custom_hide_bases=["Driftwood Club"],
        )
        txt = generate_poe2_loot_filter(None, config=cfg)
        ok, warns, _cnt = validate_poe2_filter_text(txt)
        self.assertTrue(ok, warns)
        self.assertIn("[13] ORO OCULTO POR CHECKLIST", txt)
        self.assertIn("[3] PRESAGIOS OCULTOS POR CHECKLIST", txt)
        self.assertNotIn("Sockets >= 1", txt)
        self.assertIn('"Crescent Dagger"', txt)
        self.assertIn('"Driftwood Club"', txt)

        samples = {s["category"]: s for s in get_filter_preview_samples(cfg, None)}
        self.assertFalse(samples["Oro"]["visible"])
        self.assertFalse(samples["Presagio Tier S"]["visible"])
        self.assertTrue(samples["Currency Tier S"]["visible"])

    def test_filter_config_storage_round_trip(self) -> None:
        from poe2_companion.loot_filter_gen import FilterConfig

        cfg = FilterConfig(
            strictness="endgame",
            color_theme="colorblind",
            min_waystone_tier=14,
            min_gold_stack=750,
            show_salvage_items=False,
            custom_highlight_bases=["Stellar Amulet"],
        )
        with tempfile.TemporaryDirectory() as tmp:
            old_dir = storage.DATA_DIR
            old_f = storage.FILTER_CONFIG_FILE
            try:
                storage.DATA_DIR = Path(tmp)
                storage.FILTER_CONFIG_FILE = Path(tmp) / "filter_config.json"
                storage.save_filter_config(cfg.to_dict())
                loaded = FilterConfig.from_dict(storage.load_filter_config())
                self.assertEqual(loaded.strictness, "endgame")
                self.assertEqual(loaded.color_theme, "colorblind")
                self.assertEqual(loaded.min_waystone_tier, 14)
                self.assertEqual(loaded.min_gold_stack, 750)
                self.assertFalse(loaded.show_salvage_items)
                self.assertEqual(loaded.custom_highlight_bases, ["Stellar Amulet"])
            finally:
                storage.DATA_DIR = old_dir
                storage.FILTER_CONFIG_FILE = old_f
        self.assertIn("filter_config\\.json", (ROOT / "scripts" / "build_release.ps1").read_text(encoding="utf-8"))


class UniquesDatabaseTests(unittest.TestCase):
    def test_seed_uniques_db_contains_boss_and_global_drops(self) -> None:
        from poe2_companion.uniques_db import format_drop_short, format_drop_tooltip, get_unique_db

        db = get_unique_db()
        self.assertGreaterEqual(db.count(), 400)

        ing = db.lookup("Ingenuity")
        self.assertIsNotNone(ing)
        self.assertEqual(ing.base_type, "Utility Belt")
        self.assertTrue(ing.boss_exclusive)
        self.assertFalse(ing.chanceable)
        self.assertIn("King in the Mists", ing.drop_source)
        self.assertIn("Ritual", ing.drop_location)

        temp = db.lookup("Temporalis")
        self.assertIsNotNone(temp)
        self.assertIn("Zarokh", temp.drop_source)
        self.assertFalse(temp.chanceable)

        howa = db.lookup("Hand of Wisdom and Action")
        self.assertIsNotNone(howa)
        self.assertIn("Xesht", howa.drop_source)

        mor = db.lookup("Morior Invictus")
        self.assertIsNotNone(mor)
        self.assertIn("Arbiter of Ash", mor.drop_source)

        astra = db.lookup("Astramentis")
        self.assertIsNotNone(astra)
        self.assertEqual(astra.base_type, "Stellar Amulet")
        self.assertFalse(astra.boss_exclusive)
        self.assertTrue(astra.chanceable)
        self.assertIn("Chance en Stellar Amulet", format_drop_short(astra))
        self.assertIn("Orb of Chance", format_drop_tooltip(astra))

    def test_phase_progress_and_filter_use_uniques_db(self) -> None:
        from poe2_companion.loot_filter_gen import FilterConfig, _collect_build_bases, generate_poe2_loot_filter
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState
        from poe2_companion.phase_progress import compute_phase_progress

        st = BuildStage(name="Endgame", min_level=55, max_level=100, unique_items=["Ingenuity", "Morior Invictus", "Astramentis"])
        bg = BuildGuide(title="Test", stages=[st])
        ch = CharacterState(name="Hero", level=70)
        prog = compute_phase_progress(ch, bg, st)
        by_name = {u.name: u for u in prog.uniques}
        self.assertTrue(by_name["Ingenuity"].boss_exclusive)
        self.assertIn("King in the Mists", by_name["Ingenuity"].drop_short)
        self.assertTrue(by_name["Astramentis"].chanceable)

        _craft, unique_drop, chance_only = _collect_build_bases(bg)
        # Grand Regalia (Morior Invictus) MUST be highlighted as Unique drop, NEVER as Chance Orb white base!
        self.assertIn("Grand Regalia", unique_drop)
        self.assertNotIn("Grand Regalia", chance_only)
        self.assertIn("Stellar Amulet", chance_only)
        flt = generate_poe2_loot_filter(bg, config=FilterConfig())
        self.assertIn("Grand Regalia", flt)


class BuildPaperdollAndPopupTests(unittest.TestCase):
    def test_stage_recommended_gear_round_trip_and_paperdoll_mapping(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage
        from poe2_companion.ui_build_paperdoll import build_stage_paperdoll_slots

        st = BuildStage(
            name="41-Maps",
            min_level=41,
            max_level=65,
            unique_items=["Astramentis", "Ingenuity", "Goldrim"],
            recommended_gear={
                "weapon": {
                    "slot": "weapon",
                    "name": "Custom Dagger",
                    "base_type": "Crescent Dagger",
                    "rarity": "Rare",
                    "priority": 1,
                    "runes": ["Iron Rune"],
                    "mods": ["+2 to Level of all Melee Skills"],
                }
            },
        )
        restored = BuildStage.from_dict(st.to_dict())
        self.assertEqual(restored.recommended_gear["weapon"]["name"], "Custom Dagger")

        bg = BuildGuide(title="Shadow", class_name="Shadow", ascendancy="Infiltrator", stages=[restored])
        slots = build_stage_paperdoll_slots(bg, restored)
        # All 10 gear slots + 2 flasks + 3 charms populated
        for key in ("weapon", "offhand", "helmet", "chest", "gloves", "boots", "amulet", "ring1", "ring2", "belt", "flask1", "flask2", "charm1", "charm2", "charm3"):
            self.assertIn(key, slots)
        self.assertEqual(slots["weapon"]["name"], "Custom Dagger")
        self.assertEqual(slots["amulet"]["name"], "Astramentis")
        self.assertEqual(slots["belt"]["name"], "Ingenuity")
        self.assertEqual(slots["helmet"]["name"], "Goldrim")
        self.assertTrue(slots["belt"]["boss_exclusive"])

    def test_negative_upgrade_wording_and_two_row_popup_buttons(self) -> None:
        from poe2_companion.item_evaluator import DetailedItem, _compare_item_against_slot
        from poe2_companion.models import CharacterState

        ch = CharacterState(
            name="Hero",
            level=65,
            equipped_items={
                "weapon": {
                    "name": "Corruption Thirst", "base_type": "Bloodletting Dagger", "item_class": "Daggers",
                    "score": 59.7, "total_dps": 171.6, "phys_dps": 157.2, "ele_dps": 14.4, "stats": {},
                }
            },
        )
        cand = DetailedItem(
            item_class="Daggers", trade_category="weapon.dagger", rarity="Rare",
            name="Demon Thirst", base_type="Charged Dirk", total_dps=123.2, phys_dps=102.8, ele_dps=20.4,
        )
        comp = _compare_item_against_slot(cand, 51.9, ch)
        joined = " ".join(comp.reasons)
        self.assertIn("Baja", joined)
        self.assertIn("Empeora", joined)
        self.assertNotIn("Sube solo -", joined)
        self.assertNotIn("Mejora del -", joined)

        ov_src = (ROOT / "poe2_companion" / "ui_overlay.py").read_text(encoding="utf-8")
        self.assertIn("Guardar en Mi Equipo (F10)", ov_src)
        self.assertIn("market_row", ov_src)

    def test_full_app_overlay_defaults_hotkeys_and_wiring(self) -> None:
        from poe2_companion import hotkeys, storage

        for key, expected in (
            ("app_overlay_always_on_top", True),
            ("app_overlay_mode", "floating"),
            ("app_overlay_opacity", 1.0),
            ("full_app_hotkey", "Alt+P"),
            ("start_minimized_to_overlay", False),
        ):
            self.assertIn(key, storage.DEFAULT_SETTINGS)
            self.assertEqual(storage.DEFAULT_SETTINGS[key], expected)

        self.assertTrue({"Alt+P", "F4", "Ctrl+Space"}.issubset(set(hotkeys.FULL_APP_KEY_OPTIONS)))
        self.assertNotIn("F10", hotkeys.PRICE_CHECK_KEY_OPTIONS)
        self.assertEqual(hotkeys.HOTKEY_ID_TOGGLE_FULL_APP, 9105)
        self.assertTrue(callable(hotkeys.focus_poe2_window))
        self.assertTrue(callable(hotkeys.force_window_topmost))

        ov_src = (ROOT / "poe2_companion" / "ui_overlay.py").read_text(encoding="utf-8")
        self.assertIn("btn_fullscreen_app", ov_src)
        self.assertIn("on_open_full_app", ov_src)

        main_src = _read_main_ui_sources()
        for frag in (
            "return_to_game_overlay",
            "set_app_display_mode",
            "toggle_full_app_overlay",
            "show_initial_window",
            "btn_mode_mini",
            "btn_mode_floating",
            "btn_mode_fullscreen",
            "WindowStaysOnTopHint",
            "FramelessWindowHint",
            "_DraggableHeaderBar",
            "chk_app_overlay_topmost",
            "cmb_full_app_hotkey",
        ):
            self.assertIn(frag, main_src)

        craft_src = (ROOT / "poe2_companion" / "ui_crafting_tab.py").read_text(encoding="utf-8")
        self.assertIn("def keyPressEvent(", craft_src)
        self.assertIn("_held_cursor_mat_id is not None", craft_src)

        entry_src = (ROOT / "poe2_companion" / "main.py").read_text(encoding="utf-8")
        self.assertIn("win.show_initial_window()", entry_src)

    def test_f7_toggles_fullscreen_app_and_restores_same_tab(self) -> None:
        from unittest.mock import patch
        from poe2_companion import ui_main

        class _FakeTabs:
            def __init__(self, idx: int = 0, total: int = 7) -> None:
                self._idx = idx
                self._total = total

            def currentIndex(self) -> int:
                return self._idx

            def setCurrentIndex(self, idx: int) -> None:
                self._idx = idx

            def count(self) -> int:
                return self._total

        class _FakeOverlay:
            def __init__(self, visible: bool = False) -> None:
                self._visible = visible

            def isVisible(self) -> bool:
                return self._visible

            def setVisible(self, vis: bool) -> None:
                self._visible = vis

            def hide(self) -> None:
                self._visible = False

            def show(self) -> None:
                self._visible = True

            def raise_(self) -> None:
                pass

        class _FakeMain:
            def __init__(self) -> None:
                self._overlay_app_mode = True
                self._app_display_mode = "fullscreen"
                self._overlay_hidden_for_fullscreen = True
                self._f7_restore_main_window = False
                self._f7_last_tab_index = ui_main.TAB_GUIDE
                self._visible = True
                self.tabs = _FakeTabs(idx=ui_main.TAB_TREE)
                self.overlay = _FakeOverlay(visible=False)
                self.settings = {"overlay_visible": True}
                self.builds = []
                self.applied_modes: list[tuple[str, bool]] = []
                self.sync_calls = 0

            def isVisible(self) -> bool:
                return self._visible

            def isMinimized(self) -> bool:
                return False

            def hide(self) -> None:
                self._visible = False

            def _flush_build_editor_to_memory(self) -> None:
                pass

            def _sync_header_toggle_buttons(self) -> None:
                self.sync_calls += 1

            def _apply_app_overlay_presentation(self, show_now: bool = False) -> None:
                self._visible = True
                self.applied_modes.append((self._app_display_mode, show_now))

        fake = _FakeMain()
        with (
            patch.object(ui_main, "save_settings"),
            patch.object(ui_main.QTimer, "singleShot") as mock_shot,
        ):
            # 1er F7 con App Completa en pantalla completa en Árbol -> oculta todo y recuerda pestaña.
            ui_main.MainWindow.toggle_overlay_visibility(fake)
            self.assertFalse(fake.isVisible())
            self.assertFalse(fake.overlay.isVisible())
            self.assertTrue(fake._f7_restore_main_window)
            self.assertEqual(fake._f7_last_tab_index, ui_main.TAB_TREE)
            self.assertFalse(fake._overlay_hidden_for_fullscreen)
            mock_shot.assert_called()

            # Simular que otra pestaña quedó seleccionada antes de reabrir: F7 debe restaurar TAB_TREE.
            fake.tabs.setCurrentIndex(ui_main.TAB_SETTINGS)
            ui_main.MainWindow.toggle_overlay_visibility(fake)
            self.assertTrue(fake.isVisible())
            self.assertFalse(fake._f7_restore_main_window)
            self.assertEqual(fake.tabs.currentIndex(), ui_main.TAB_TREE)
            self.assertEqual(fake.applied_modes, [("fullscreen", True)])

            # Al usar return_to_game_overlay ('🎮 Juego' / Esc), se limpia _f7_restore_main_window.
            fake._f7_restore_main_window = True
            ui_main.MainWindow.return_to_game_overlay(fake)
            self.assertFalse(fake._f7_restore_main_window)
            self.assertFalse(fake.isVisible())
            self.assertTrue(fake.overlay.isVisible())

            # Si solo está el Mini-HUD, F7 alterna únicamente el Mini-HUD.
            ui_main.MainWindow.toggle_overlay_visibility(fake)
            self.assertFalse(fake.overlay.isVisible())
            self.assertFalse(fake._f7_restore_main_window)
            ui_main.MainWindow.toggle_overlay_visibility(fake)
            self.assertTrue(fake.overlay.isVisible())

    def test_performance_optimizations_and_opacity_migration(self) -> None:
        import json
        from poe2_companion import storage

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            orig_dir, orig_file = storage.DATA_DIR, storage.SETTINGS_FILE
            try:
                storage.DATA_DIR = tmp
                storage.SETTINGS_FILE = tmp / "settings.json"
                # 1) Legacy 0.94 migrates once to 1.0.
                storage.SETTINGS_FILE.write_text(
                    json.dumps({"app_overlay_opacity": 0.94}), encoding="utf-8"
                )
                s1 = storage.load_settings()
                self.assertEqual(s1["app_overlay_opacity"], 1.0)
                self.assertTrue(s1.get("perf_opacity_migrated_v1"))

                # 2) Custom opacity chosen by the user is preserved untouched.
                storage.SETTINGS_FILE.write_text(
                    json.dumps({"app_overlay_opacity": 0.85}), encoding="utf-8"
                )
                s2 = storage.load_settings()
                self.assertEqual(s2["app_overlay_opacity"], 0.85)
            finally:
                storage.DATA_DIR, storage.SETTINGS_FILE = orig_dir, orig_file

        tree_src = (ROOT / "poe2_companion" / "ui_tree_viewer.py").read_text(encoding="utf-8")
        self.assertIn("MinimalViewportUpdate", tree_src)
        self.assertIn("CacheBackground", tree_src)
        self.assertIn("DontAdjustForAntialiasing", tree_src)
        self.assertIn("cell_size", tree_src)
        self.assertNotIn("FullViewportUpdate", tree_src)

        hk_src = (ROOT / "poe2_companion" / "hotkeys.py").read_text(encoding="utf-8")
        self.assertIn("_FG_PROC_CACHE", hk_src)
        self.assertIn("QueryFullProcessImageNameW", hk_src)

        ocr_src = (ROOT / "poe2_companion" / "tooltip_ocr_watcher.py").read_text(encoding="utf-8")
        self.assertIn("should_pause", ocr_src)

        main_src = _read_main_ui_sources()
        for frag in (
            "_dirty_tabs",
            "_flush_dirty_tab",
            "_apply_max_performance_mode",
            "_check_poe2_running_async",
        ):
            self.assertIn(frag, main_src)

    def test_waystone_clipboard_detection_and_build_danger_analysis(self) -> None:
        from poe2_companion.ingame_tools import analyze_clipboard_waystone, is_waystone_clipboard_text
        from poe2_companion.models import BuildGuide, BuildStage, SkillGroup

        safe_ws = (
            "Item Class: Waystones\n"
            "Rarity: Rare\n"
            "Ancient Path\n"
            "Waystone (Tier 15)\n"
            "--------\n"
            "Waystone Tier: 15\n"
            "--------\n"
            "115% increased Waystones found in Area\n"
            "45% increased Rarity of Items found in Area\n"
        )
        danger_ws = (
            "Item Class: Waystones\n"
            "Rarity: Rare\n"
            "Doomed Realm\n"
            "Waystone (Tier 15)\n"
            "--------\n"
            "Waystone Tier: 15\n"
            "--------\n"
            "Players cannot regenerate Life\n"
            "-10% to maximum player Resistances\n"
            "Players are cursed with Elemental Weakness\n"
            "Monsters take 45% reduced Extra Damage from Critical Strikes\n"
            "--------\n"
            "Corrupted\n"
        )
        self.assertTrue(is_waystone_clipboard_text(safe_ws))
        self.assertFalse(is_waystone_clipboard_text("Rarity: Rare\nIron Ring\n"))

        crit_build = BuildGuide(
            title="Assassin Crit Cold",
            ascendancy="Assassin",
            key_mechanics=["100% crit ambush uptime", "life leech recovery"],
            stages=[BuildStage(name="Endgame", skills=[SkillGroup(main_skill="Blade of Night")])],
        )
        rep_safe = analyze_clipboard_waystone(safe_ws, crit_build)
        self.assertIsNotNone(rep_safe)
        self.assertEqual(rep_safe.verdict, "SEGURA")
        self.assertEqual(rep_safe.waystone_drop_pct, 115)

        rep_bad = analyze_clipboard_waystone(danger_ws, crit_build)
        self.assertIsNotNone(rep_bad)
        self.assertEqual(rep_bad.verdict, "PELIGROSA")
        self.assertTrue(rep_bad.corrupted)
        self.assertTrue(any("Crítico" in w for w in rep_bad.build_specific_warnings))
        self.assertTrue(rep_bad.anti_danger_regex)

    def test_regex_builder_generates_valid_waystone_vendor_and_build_regex(self) -> None:
        from poe2_companion.ingame_tools import build_poe2_regex
        from poe2_companion.models import BuildGuide, BuildStage, SkillGroup

        ws_rx = build_poe2_regex(
            mode="waystones",
            avoid_waystone_keys=["no_regen", "max_res"],
            min_tier=15,
            min_drop_pct=100,
            corrupted_mode="clean",
        )
        self.assertIn("!(cannot regen|max.*res)", ws_rx["regex"])
        self.assertIn("tier: 1[5-6]", ws_rx["regex"])
        self.assertIn("!corrupted", ws_rx["regex"])

        vd_rx = build_poe2_regex(mode="vendor", vendor_keys=["ms_25", "life"])
        self.assertIn("maximum life", vd_rx["regex"])
        self.assertLessEqual(vd_rx["length"], 250)

        st = BuildStage(
            name="Maps",
            skills=[SkillGroup(main_skill="Herald of Ice")],
            unique_items=["Goldrim (Cap)"],
        )
        b_rx = build_poe2_regex(mode="build", build=BuildGuide(title="T", stages=[st]), stage=st)
        self.assertIn("herald", b_rx["regex"].lower())
        self.assertIn("goldrim", b_rx["regex"].lower())

    def test_cheatsheet_instill_recipes_and_universal_palette_search(self) -> None:
        from poe2_companion.ingame_tools import search_instill_recipes, search_universal_palette
        from poe2_companion.models import BuildGuide, BuildStage, SkillGroup

        recs = search_instill_recipes("pure power")
        self.assertEqual(len(recs), 1)
        self.assertEqual(len(recs[0]["emotions"]), 3)

        all_recs = search_instill_recipes("")
        self.assertGreaterEqual(len(all_recs), 25)

        b = BuildGuide(
            title="Cold",
            stages=[BuildStage(name="L1", skills=[SkillGroup(main_skill="Biting Frost", supports=["Arcane Tempo"])])],
        )
        self.assertTrue(any(e.kind == "gem" for e in search_universal_palette("biting frost", build=b)))
        self.assertTrue(any(e.kind == "unique" for e in search_universal_palette("astramentis")))
        self.assertTrue(any(e.kind == "zone" for e in search_universal_palette("venom crypt")))
        self.assertTrue(any(e.kind == "command" for e in search_universal_palette("/hideout")))
        self.assertTrue(any(e.kind == "tab" for e in search_universal_palette("regex")))

    def test_ui_wiring_for_all_eight_ingame_improvements(self) -> None:
        from poe2_companion import storage

        self.assertTrue(storage.DEFAULT_SETTINGS.get("show_progression_toasts"))

        main_src = _read_main_ui_sources()
        for frag in (
            "WaystoneAlertPopup",
            "PhaseToastPopup",
            "CommandPaletteDialog",
            "open_command_palette",
            "Ctrl+K",
            "Key_7",
            "_on_tree_trace_mode_toggled",
            "_refresh_farming_strip",
            "_open_trade_queue_in_app",
            "chk_progression_toasts",
        ):
            self.assertIn(frag, main_src)

        ov_src = (ROOT / "poe2_companion" / "ui_overlay.py").read_text(encoding="utf-8")
        for frag in ("strip_bar", "btn_strip_mode", "update_farming_strip", "on_open_trade_queue"):
            self.assertIn(frag, ov_src)

        tree_src = (ROOT / "poe2_companion" / "ui_tree_viewer.py").read_text(encoding="utf-8")
        self.assertIn("btn_trace_mode", tree_src)
        self.assertIn("set_trace_mode_active", tree_src)

        hub_src = (ROOT / "poe2_companion" / "ui_character_hub.py").read_text(encoding="utf-8")
        for frag in ("TradeQueueWidget", "RegexBuilderWidget", "Poe2CheatsheetWidget", "add_trade_whisper"):
            self.assertIn(frag, hub_src)


class EquipmentAndMiscMarketBugfixTests(unittest.TestCase):
    def _shadow_phys_poison_build(self):
        from poe2_companion.models import BuildGuide, BuildStage, SkillGroup

        return BuildGuide(
            id="sh_phys",
            title="Shadow Daggers League Starter",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[
                BuildStage(
                    id="s1",
                    name="Mapping",
                    skills=[
                        SkillGroup(main_skill="Whirling Blades", supports=["Brutality II", "Rapid Attacks II"]),
                        SkillGroup(main_skill="Viper Strike", supports=["Deadly Poison II", "Escalating Poison"]),
                        SkillGroup(main_skill="Blade Vortex", supports=["Deadly Poison II", "Chaos Attunement"]),
                        SkillGroup(main_skill="Shroud", supports=["Impale", "Second Wind III"]),
                        SkillGroup(main_skill="Herald of Blood", supports=["Maim", "Culling Strike II"]),
                    ],
                    gameplay_notes=(
                        "[CHANGELOG] Fixed bleed notes\n"
                        "Check out my other builds: MrRonit's Ice Strike levelling + endgame\n"
                        "Look for high physical damage on your daggers."
                    ),
                )
            ],
        )

    def test_ctrl_alt_c_advanced_ranges_and_brackets_parse_all_stats(self) -> None:
        from poe2_companion.item_evaluator import parse_detailed_clipboard_item

        raw_ring = """Item Class: Rings
Rarity: Rare
Grim Coil
Ruby Ring
--------
Item Level: 74
--------
{ Implicit Modifier "Flaming" }
+25(20-30)% to Fire Resistance (implicit)
--------
{ Prefix Modifier "Vigorous" }
+85(80-89) to maximum Life
{ Prefix Modifier "Whispering" }
Adds 6(5-7) to 12(9-13) Physical Damage to Attacks
{ Prefix Modifier "Resplendent" }
+45(40-50) to maximum [EnergyShield|Energy Shield]
{ Suffix Modifier "of the Prism" }
+22(18-24)% to Fire and Cold Resistances
{ Suffix Modifier "of the Brute" }
+24(20-30) to [Strength|Strength]
"""
        it = parse_detailed_clipboard_item(raw_ring)
        self.assertIsNotNone(it)
        assert it is not None
        st = it.stats_extracted
        self.assertEqual(st.get("life"), 85.0)
        self.assertAlmostEqual(st.get("flat_phys", 0.0), 9.0, places=1)
        self.assertEqual(st.get("es_flat"), 45.0)
        self.assertEqual(st.get("fire_res"), 47.0)  # 25 implicit + 22 dual
        self.assertEqual(st.get("cold_res"), 22.0)
        self.assertEqual(st.get("total_ele_res"), 69.0)
        self.assertEqual(st.get("strength"), 24.0)

        raw_boots = """Item Class: Boots
Rarity: Unique
Wondertrap
Silk Slippers
--------
Energy Shield: 67 (augmented)
--------
Item Level: 68
--------
20(10-20)% increased Movement Speed
+37(30-50) to maximum [EnergyShield|Energy Shield]
+10(10-20) to [Strength|Strength]
+14(10-20) to [Dexterity|Dexterity]
+11(10-20) to [Intelligence|Intelligence]
50% increased Rarity of Items found when on Low Life
"""
        bt = parse_detailed_clipboard_item(raw_boots)
        self.assertIsNotNone(bt)
        assert bt is not None
        self.assertEqual(bt.stats_extracted.get("move_speed"), 20.0)
        self.assertEqual(bt.stats_extracted.get("es_flat"), 37.0)
        self.assertEqual(bt.stats_extracted.get("strength"), 10.0)
        self.assertEqual(bt.stats_extracted.get("dexterity"), 14.0)
        self.assertEqual(bt.stats_extracted.get("intelligence"), 11.0)
        self.assertIsNone(bt.stats_extracted.get("rarity_mf"))
        self.assertEqual(bt.stats_extracted.get("rarity_mf_conditional"), 50.0)

    def test_physical_dagger_beats_elemental_dagger_for_physical_shadow_build(self) -> None:
        from poe2_companion.item_evaluator import (
            compare_item_against_equipped,
            equip_item_in_character_slot,
            infer_build_damage_types,
            parse_detailed_clipboard_item,
            score_item_for_build,
        )
        from poe2_companion.models import CharacterState

        b = self._shadow_phys_poison_build()
        dtypes = infer_build_damage_types(b)
        self.assertGreaterEqual(dtypes.get("physical", 0.0), 0.5)
        self.assertGreaterEqual(dtypes.get("chaos", 0.0), 0.5)
        self.assertNotIn("cold", dtypes)

        phys = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nCorruption Thirst\nBloodletting Dagger\n--------\n"
            "Physical Damage: 65-120\nCritical Hit Chance: 15.0%\nAttacks per Second: 1.70\n--------\n"
            "46% increased Physical Damage\nAdds 18 to 27 Physical Damage\n"
        )
        ele = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nStorm Fang\nCrescent Dagger\n--------\n"
            "Physical Damage: 25-45\nElemental Damage: 65-125\nCritical Hit Chance: 14.0%\n"
            "Attacks per Second: 1.75\n--------\nAdds 45 to 85 Fire Damage\n"
            "10% increased Attack Speed\n+15 to Dexterity\n"
        )
        assert phys is not None and ele is not None
        self.assertGreater(ele.total_dps, phys.total_dps)

        fp = score_item_for_build(phys, b, char_level=71)
        fe = score_item_for_build(ele, b, char_level=71)
        self.assertGreater(fp.score_float, fe.score_float)
        self.assertTrue(any("elemental" in w.lower() for w in fe.warnings))

        ch = CharacterState(name="Shomla", level=71)
        equip_item_in_character_slot(ch, phys, fp.score_float)
        comp = compare_item_against_equipped(ele, fe.score_float, ch, damage_types=fe.damage_types)
        self.assertIsNotNone(comp)
        assert comp is not None
        self.assertFalse(comp.is_upgrade)

    def test_build_damage_override_affects_scoring_and_upgrade(self) -> None:
        from poe2_companion.item_evaluator import (
            compare_item_against_equipped,
            equip_item_in_character_slot,
            evaluate_item_across_builds,
            parse_detailed_clipboard_item,
            score_item_for_build,
        )
        from poe2_companion.models import CharacterState

        b = self._shadow_phys_poison_build()
        phys = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nA\nBloodletting Dagger\n--------\n"
            "Physical Damage: 60-110\nCritical Hit Chance: 14.0%\nAttacks per Second: 1.60\n--------\n"
            "40% increased Physical Damage\n"
        )
        cold_d = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nB\nCrescent Dagger\n--------\n"
            "Physical Damage: 25-40\nCold Damage: 55-110\nCritical Hit Chance: 14.0%\nAttacks per Second: 1.70\n--------\n"
            "Adds 40 to 80 Cold Damage\n30% increased Cold Damage\n"
        )
        assert phys is not None and cold_d is not None
        ov_phys = {"physical": 1.0}
        ov_cold = {"cold": 1.0}
        sc_cold_as_phys = score_item_for_build(cold_d, b, 70, damage_types_override=ov_phys)
        sc_cold_as_cold = score_item_for_build(cold_d, b, 70, damage_types_override=ov_cold)
        self.assertGreater(sc_cold_as_cold.score_float, sc_cold_as_phys.score_float + 20.0)

        ch = CharacterState(name="Tester", level=70)
        sc_phys = score_item_for_build(phys, b, 70, damage_types_override=ov_phys)
        equip_item_in_character_slot(ch, phys, sc_phys.score_float)
        rep = evaluate_item_across_builds(cold_d, b, [b], char_level=70, active_char=ch, damage_types_override=ov_phys)
        assert rep.slot_comparison is not None
        self.assertFalse(rep.slot_comparison.is_upgrade)

    def test_dual_wield_daggers_compare_against_both_weapon_slots(self) -> None:
        from poe2_companion.item_evaluator import (
            compare_item_against_equipped,
            equip_item_in_character_slot,
            parse_detailed_clipboard_item,
            score_item_for_build,
        )
        from poe2_companion.models import CharacterState

        b = self._shadow_phys_poison_build()
        w1 = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nStrong Dagger\nBloodletting Dagger\n--------\n"
            "Physical Damage: 80-140\nAttacks per Second: 1.70\n--------\n40% increased Physical Damage\n"
        )
        w2 = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nWeak Dagger\nSkinning Knife\n--------\n"
            "Physical Damage: 20-40\nAttacks per Second: 1.50\n--------\n10% increased Physical Damage\n"
        )
        cand = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nMid Dagger\nParrying Dagger\n--------\n"
            "Physical Damage: 55-95\nAttacks per Second: 1.65\n--------\n35% increased Physical Damage\n"
        )
        assert w1 is not None and w2 is not None and cand is not None
        ch = CharacterState(name="Shomla", level=70)
        equip_item_in_character_slot(ch, w1, score_item_for_build(w1, b, 70).score_float, preferred_slot_key="weapon")
        equip_item_in_character_slot(ch, w2, score_item_for_build(w2, b, 70).score_float, preferred_slot_key="offhand")
        sc_c = score_item_for_build(cand, b, 70)
        comp = compare_item_against_equipped(cand, sc_c.score_float, ch, damage_types=sc_c.damage_types)
        assert comp is not None
        self.assertEqual(comp.slot_key, "offhand")
        self.assertTrue(comp.is_upgrade)

    def test_parse_and_search_djinn_barya_with_area_level(self) -> None:
        from unittest.mock import patch
        from poe2_companion.trade_api import (
            Poe2TradeClient,
            TradeSearchResult,
            parse_special_or_misc_clipboard_item,
        )

        txt = (
            "Item Class: Trial Coins\n"
            "Rarity: Normal\n"
            "Djinn Barya\n"
            "--------\n"
            "Area Level: 65\n"
            "Number of Trials: 3\n"
            "--------\n"
            "Item Level: 65\n"
        )
        sp = parse_special_or_misc_clipboard_item(txt)
        self.assertIsNotNone(sp)
        assert sp is not None
        self.assertEqual(sp.kind, "area_level_key")
        self.assertEqual(sp.base_type, "Djinn Barya")
        self.assertEqual(sp.area_level, 65)
        self.assertEqual(sp.num_trials, 3)

        client = Poe2TradeClient()
        captured: dict[str, object] = {}

        def fake_fetch(**kwargs):
            captured.update(kwargs)
            return TradeSearchResult(
                item_query=sp.display_label, league="Standard", query_id="q1",
                total_found=12, trade_url="https://example.com",
                min_price_label="1 Exalted", median_price_label="~2 Exalted",
            )

        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            res = client.search_special_item_market(sp, league="Standard")
        self.assertEqual(res.total_found, 12)
        q = captured["payload"]["query"]  # type: ignore[index]
        self.assertEqual(q["type"], "Djinn Barya")
        self.assertEqual(q["filters"]["misc_filters"]["filters"]["area_level"]["min"], 65)

    def test_parse_and_search_ultimatum_uncut_gem_waystone_omen_and_unique(self) -> None:
        from unittest.mock import patch
        from poe2_companion.trade_api import (
            Poe2TradeClient,
            TradeSearchResult,
            parse_special_or_misc_clipboard_item,
        )

        client = Poe2TradeClient()
        calls: list[dict[str, object]] = []

        def fake_fetch(**kwargs):
            calls.append(kwargs)
            return TradeSearchResult(
                item_query="ok", league="Standard", query_id="q",
                total_found=5, trade_url="https://example.com",
                min_price_label="1 Exalted", median_price_label="~1 Exalted",
            )

        samples = [
            "Item Class: Miscellaneous Map Items\nRarity: Normal\nInscribed Ultimatum\n--------\nArea Level: 75\nNumber of Trials: 10\n",
            "Item Class: Uncut Skill Gems\nRarity: Currency\nUncut Skill Gem (Level 19)\n--------\nItem Level: 19\n",
            "Item Class: Waystones\nRarity: Rare\nDeadly Path\nWaystone (Tier 15)\n--------\nWaystone Tier: 15\n",
            "Item Class: Stackable Currency\nRarity: Currency\nOmen of Whittling\n--------\nStack Size: 1/10\n",
            "Item Class: Amulets\nRarity: Unique\nAstramentis\nStellar Amulet\n--------\n+95 to all Attributes\n",
        ]
        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            for s in samples:
                sp = parse_special_or_misc_clipboard_item(s)
                self.assertIsNotNone(sp, s)
                assert sp is not None
                client.search_special_item_market(sp, league="Standard", allow_instant_cache=False)

        self.assertEqual(len(calls), 5)
        self.assertEqual(calls[0]["payload"]["query"]["filters"]["misc_filters"]["filters"]["area_level"]["min"], 75)  # type: ignore[index]
        self.assertEqual(calls[1]["payload"]["query"]["type"], "Uncut Skill Gem")  # type: ignore[index]
        self.assertEqual(calls[1]["payload"]["query"]["filters"]["misc_filters"]["filters"]["gem_level"]["min"], 19)  # type: ignore[index]
        self.assertEqual(calls[2]["payload"]["query"]["filters"]["map_filters"]["filters"]["map_tier"]["min"], 15)  # type: ignore[index]
        self.assertEqual(calls[3]["payload"]["query"]["type"], "Omen of Whittling")  # type: ignore[index]
        self.assertEqual(calls[4]["payload"]["query"]["name"], "Astramentis")  # type: ignore[index]

    def test_rare_physical_dagger_search_uses_equipment_pdps_and_never_crashes(self) -> None:
        from unittest.mock import patch
        from poe2_companion.item_evaluator import parse_detailed_clipboard_item
        from poe2_companion.trade_api import Poe2TradeClient, TradeSearchResult

        dagger = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nCorruption Thirst\nBloodletting Dagger\n--------\n"
            "Physical Damage: 65-120\nCritical Hit Chance: 15.0%\nAttacks per Second: 1.70\n--------\n"
            "16% increased Physical Damage\n"
        )
        assert dagger is not None
        client = Poe2TradeClient()
        client.stat_ids = {"spirit": "explicit.spirit", "total_life": "pseudo.life"}  # sin phys_pct!
        captured: dict[str, object] = {}

        def fake_fetch(**kwargs):
            captured.update(kwargs)
            return TradeSearchResult(
                item_query="d", league="Standard", query_id="q",
                total_found=20, trade_url="https://example.com",
                min_price_label="5 Exalted", median_price_label="~10 Exalted",
            )

        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            res = client.search_rare_item_market(dagger, league="Standard", slot_family="weapon")
        self.assertEqual(res.total_found, 20)
        q = captured["payload"]["query"]  # type: ignore[index]
        self.assertNotIn("name", q)
        self.assertNotIn("type", q)
        self.assertEqual(q["filters"]["type_filters"]["filters"]["category"]["option"], "weapon.dagger")
        self.assertGreaterEqual(q["filters"]["equipment_filters"]["filters"]["pdps"]["min"], 120)

    def test_trade_api_cleans_poe2_dict_mod_entries(self) -> None:
        from poe2_companion.trade_api import _clean_trade_mod_entry

        self.assertEqual(
            _clean_trade_mod_entry({"description": "+24 to [Strength|Strength]", "domain": "explicit"}),
            "+24 to Strength",
        )
        self.assertEqual(_clean_trade_mod_entry("15% increased [Attack] Speed"), "15% increased Attack Speed")

    def test_suggested_market_query_uses_real_stat_keys(self) -> None:
        from poe2_companion.item_evaluator import DetailedItem
        from poe2_companion.ui_main import MainWindow

        fake = type("Fake", (), {"_market_preferred_attributes": lambda self: ["melee_gems", "crit_bonus"]})()
        it = DetailedItem(
            item_class="Amulets", trade_category="accessory.amulet", rarity="Rare",
            name="Collar", base_type="Lunar Amulet",
            stats_extracted={"life": 80.0, "all_attr": 16.0, "melee_gem_levels": 2.0, "crit_bonus": 25.0},
        )
        q = MainWindow._suggested_market_query_for_item(fake, it)  # type: ignore[arg-type]
        self.assertIn("life>=56", q)
        self.assertIn("all_attr>=11", q)
        self.assertIn("melee_gems>=2", q)
        self.assertIn("crit_bonus>=17", q)

    def test_upgrade_popup_colors_off_build_gains_muted(self) -> None:
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QApplication, QLabel
        from poe2_companion.item_evaluator import DetailedItem, SlotUpgradeComparison, StatDiffLine
        from poe2_companion.ui_overlay import UpgradeAlertPopup

        app = QApplication.instance() or QApplication([])
        up = UpgradeAlertPopup(
            on_confirm_equip=lambda *_: None,
            on_ignore_item=lambda *_: None,
        )
        item = DetailedItem(
            item_class="Daggers", trade_category="weapon.dagger", rarity="Rare",
            name="Storm Fang", base_type="Crescent Dagger",
        )
        comp = SlotUpgradeComparison(
            slot_key="weapon",
            slot_label="ARMA PRINCIPAL",
            replaced_name="Corruption Thirst",
            old_score=74.0,
            new_score=31.9,
            pct_improvement=-56.9,
            is_upgrade=False,
            stat_diffs=[
                StatDiffLine(text="+10% Veloc. Ataque  (0% → 10%)", delta=10.0, is_positive=True, is_relevant=True),
                StatDiffLine(text="+166.2 DPS Elemental  (0.0 → 166.2)", delta=166.2, is_positive=True, is_relevant=False),
                StatDiffLine(text="-96.0 DPS Físico  (157.2 → 61.2)", delta=-96.0, is_positive=False, is_relevant=False),
            ],
            build_damage_types={"physical": 1.0},
        )
        up.move(-5000, -5000)
        up.show_comparison(item, comp, anchor_pos=QPoint(-5000, -5000))
        app.processEvents()
        labels = [up.diffs_lay.itemAt(i).widget() for i in range(up.diffs_lay.count())]
        texts_styles = [(w.text(), w.styleSheet()) for w in labels if isinstance(w, QLabel)]
        up.hide()

        self.assertEqual(len(texts_styles), 3)
        self.assertIn("#6ee7b7", texts_styles[0][1])
        self.assertNotIn("(fuera de build)", texts_styles[0][0])
        self.assertIn("(fuera de build)", texts_styles[1][0])
        self.assertIn("#9ca3af", texts_styles[1][1])
        self.assertNotIn("#6ee7b7", texts_styles[1][1])
        self.assertIn("#fca5a5", texts_styles[2][1])


class NavigationAndAppBugfixTests(unittest.TestCase):
    def test_escape_and_alt_p_hide_full_app_without_showing_mini_hud_and_restore_tab(self) -> None:
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtCore import QEvent
        from poe2_companion import ui_main

        class _Tabs:
            def __init__(self, idx: int = 0) -> None:
                self._idx = idx

            def currentIndex(self) -> int:
                return self._idx

            def setCurrentIndex(self, idx: int) -> None:
                self._idx = idx

            def count(self) -> int:
                return 7

        class _Ov:
            def __init__(self) -> None:
                self.visible = False

            def isVisible(self) -> bool:
                return self.visible

            def hide(self) -> None:
                self.visible = False

            def show(self) -> None:
                self.visible = True

        class _Main:
            def __init__(self) -> None:
                self._overlay_app_mode = True
                self._app_display_mode = "fullscreen"
                self._overlay_hidden_for_fullscreen = True
                self._f7_restore_main_window = False
                self._f7_last_tab_index = ui_main.TAB_GUIDE
                self._tree_trace_mode = False
                self._main_click_through = False
                self._visible = True
                self.tabs = _Tabs(ui_main.TAB_TREE)
                self.overlay = _Ov()
                self.settings = {"overlay_visible": True}
                self.builds = []
                self.applied = 0

            def isVisible(self) -> bool:
                return self._visible

            def isMinimized(self) -> bool:
                return False

            def hide(self) -> None:
                self._visible = False

            def focusWidget(self):
                return None

            def _apply_app_overlay_presentation(self, show_now: bool = False) -> None:
                self._visible = True
                self.applied += 1

        fake = _Main()
        with (
            patch.object(ui_main, "save_settings"),
            patch.object(ui_main.QTimer, "singleShot"),
        ):
            # Esc en Árbol Pasivo oculta App Completa SIN abrir la pestaña pequeña Mini-HUD y recuerda TAB_TREE
            ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
            ui_main.MainWindow.keyPressEvent(fake, ev)  # type: ignore[arg-type]
            self.assertFalse(fake.isVisible())
            self.assertFalse(fake.overlay.isVisible())
            self.assertTrue(fake._f7_restore_main_window)
            self.assertEqual(fake._f7_last_tab_index, ui_main.TAB_TREE)

            # Cambiar pestaña internamente y reabrir con Alt+P debe volver a TAB_TREE
            fake.tabs.setCurrentIndex(ui_main.TAB_SETTINGS)
            ui_main.MainWindow.toggle_full_app_overlay(fake)  # type: ignore[arg-type]
            self.assertTrue(fake.isVisible())
            self.assertEqual(fake.tabs.currentIndex(), ui_main.TAB_TREE)
            self.assertFalse(fake._f7_restore_main_window)

            # Alt+P estando abierta también oculta SIN mostrar el Mini-HUD
            ui_main.MainWindow.toggle_full_app_overlay(fake)  # type: ignore[arg-type]
            self.assertFalse(fake.isVisible())
            self.assertFalse(fake.overlay.isVisible())
            self.assertTrue(fake._f7_restore_main_window)
            self.assertEqual(fake._f7_last_tab_index, ui_main.TAB_TREE)

    def test_f8_click_through_targets_main_window_when_visible(self) -> None:
        from unittest.mock import patch
        from poe2_companion import ui_main

        class _Ov:
            def __init__(self) -> None:
                self.visible = False

            def isVisible(self) -> bool:
                return self.visible

            def show(self) -> None:
                self.visible = True

        class _Main:
            def __init__(self) -> None:
                self._overlay_app_mode = True
                self._main_click_through = False
                self._visible = True
                self.overlay = _Ov()
                self.messages: list[str] = []

            def isVisible(self) -> bool:
                return self._visible

            def isMinimized(self) -> bool:
                return False

            def statusBar(self):
                m = self.messages
                return type("SB", (), {"showMessage": lambda _s, msg, *_a: m.append(msg)})()

        fake = _Main()
        ct_calls: list[bool] = []
        with patch.object(
            ui_main.MainWindow,
            "_set_main_click_through",
            side_effect=lambda _s, en: (setattr(fake, "_main_click_through", en), ct_calls.append(en)),
        ):
            ui_main.MainWindow.toggle_overlay_click_through(fake)  # type: ignore[arg-type]
            self.assertTrue(fake._main_click_through)
            self.assertFalse(fake.overlay.isVisible())
            ui_main.MainWindow.toggle_overlay_click_through(fake)  # type: ignore[arg-type]
            self.assertFalse(fake._main_click_through)
        self.assertEqual(ct_calls, [True, False])

    def test_tree_shortcuts_use_widget_context_and_ignore_text_inputs(self) -> None:
        tree_src = (ROOT / "poe2_companion" / "ui_tree_viewer.py").read_text(encoding="utf-8")
        self.assertIn("WidgetWithChildrenShortcut", tree_src)
        self.assertIn("def _can_handle_tree_shortcut", tree_src)
        self.assertIn("QPlainTextEdit", tree_src)
        self.assertIn("QSpinBox", tree_src)

    def test_export_safe_profile_uses_build_title_not_name(self) -> None:
        main_src = _read_main_ui_sources()
        self.assertIn("(build.title or \"build\")", main_src)
        self.assertNotIn("(build.name or \"build\")", main_src)

    def test_session_tracker_resets_stale_previous_day_session(self) -> None:
        from poe2_companion.session_tracker import SessionTracker

        st = SessionTracker()
        now = 1_800_000_000.0
        # Sesión vieja (> 6 horas) -> reinicia el cronómetro a ahora sin perder el historial guardado
        st.load_from_dict(
            {
                "session_start_ts": now - 86400.0,
                "current_zone": "Steppe",
                "deaths": 7,
                "runs": [{"zone": "Steppe", "area_level": 79, "duration_sec": 120, "timestamp": "12:00:00"}],
                "sales": [],
            },
            now_ts=now,
        )
        self.assertEqual(st.session_start_ts, now)
        self.assertEqual(st.deaths, 7)
        self.assertEqual(len(st.runs), 1)

        # Sesión reciente (< 6 horas) -> debe conservarse intacta
        st.load_from_dict(
            {
                "session_start_ts": now - 1800.0,
                "current_zone": "Hideout",
                "deaths": 2,
                "runs": [{"zone": "Crypt", "area_level": 75, "duration_sec": 140, "timestamp": "12:10:00"}],
                "sales": [],
            },
            now_ts=now,
        )
        self.assertEqual(st.deaths, 2)
        self.assertEqual(len(st.runs), 1)
        self.assertEqual(st.session_start_ts, now - 1800.0)

    def test_trade_whisper_parses_spanish_and_comma_prices(self) -> None:
        from poe2_companion.log_watcher import parse_log_line

        en_line = (
            '2026/12/22 10:00:00 123 [INFO Client 1] @From RichBuyer: '
            'Hi, I would like to buy your Astramentis listed for 1,500 exalted in Conquerors of Wraeclast '
            '(stash tab "Sell"; position: left 3, top 4)'
        )
        ev_en = parse_log_line(en_line)
        self.assertIsNotNone(ev_en)
        assert ev_en is not None
        self.assertEqual(ev_en.kind, "trade_whisper")
        self.assertEqual(ev_en.data["price"], "1500 exalted")

        es_line = (
            '2026/12/22 10:05:00 124 [INFO Client 1] @Desde CompradorES: '
            'Hola, me gustaría comprar tu Goldrim listado por 15 exalted en Conquerors of Wraeclast '
            '(pestaña "Venta"; posición: izquierda 2, arriba 5)'
        )
        ev_es = parse_log_line(es_line)
        self.assertIsNotNone(ev_es)
        assert ev_es is not None
        self.assertEqual(ev_es.kind, "trade_whisper")
        self.assertEqual(ev_es.data["buyer"], "CompradorES")
        self.assertEqual(ev_es.data["item"], "Goldrim")
        self.assertEqual(ev_es.data["price"], "15 exalted")
        self.assertEqual(ev_es.data["tab"], "Venta")

    def test_crafting_import_syncs_base_combo_and_uses_damage_override(self) -> None:
        craft_src = (ROOT / "poe2_companion" / "ui_crafting_tab.py").read_text(encoding="utf-8")
        self.assertIn("get_damage_override", craft_src)
        self.assertIn("damage_types_override=dmg_ov", craft_src)
        self.assertIn("pos_b = self.cmb_base.findData(self._item.base_id)", craft_src)


class CharacterFilterAndDeleteTests(unittest.TestCase):
    def test_scan_recent_history_filters_whispers_other_players_town_strangers_and_ignored(self) -> None:
        from poe2_companion.log_watcher import scan_recent_history

        lines = [
            '2026/12/22 10:00:00 1 [INFO Client 1] : You have entered Shrike Island.',
            '2026/12/22 10:01:00 2 [INFO Client 1] : Shomla (Infiltrator) is now level 70',
            '2026/12/22 10:01:05 3 [INFO Client 1] : Successfully allocated passive skill id: 101, name: Honed Blade',
            '2026/12/22 10:02:00 4 [INFO Client 1] @From BuyerGuy: Hi, I would like to buy your Item listed for 5 exalted in League',
            '2026/12/22 10:02:10 5 [INFO Client 1] : BuyerGuy (Deadeye) is now level 85',
            '2026/12/22 10:03:00 6 [INFO Client 1] : catapimbaOfuratripa (Assassin) is now level 61',
            '2026/12/22 10:04:00 7 [INFO Client 1] : You have entered The Ziggurat Refuge.',
            '2026/12/22 10:04:10 8 [INFO Client 1] : Zarsamora (Oracle) is now level 68',
        ]
        with tempfile.TemporaryDirectory() as td:
            log_p = Path(td) / "Client.txt"
            log_p.write_text("\n".join(lines), encoding="utf-8")
            chars, last_active, _ = scan_recent_history(
                str(log_p), ignored_characters={"catapimbaofuratripa"}
            )
        self.assertEqual(list(chars.keys()), ["Shomla"])
        self.assertEqual(last_active, "Shomla")

    def test_delete_character_adds_to_ignored_and_prevents_resurrection(self) -> None:
        from unittest.mock import patch
        from poe2_companion import ui_main
        from poe2_companion.log_watcher import LogEvent
        from poe2_companion.models import CharacterState
        from poe2_companion.session_tracker import SessionTracker

        class _FakeMain:
            def __init__(self) -> None:
                self.characters = {
                    "Shomla": CharacterState(name="Shomla", class_or_ascendancy="Infiltrator", level=71, equipped_items={"weapon": {"name": "D"}}),
                    "Zarsamora": CharacterState(name="Zarsamora", class_or_ascendancy="Oracle", level=68),
                }
                self.settings = {"active_character": "Zarsamora", "ignored_characters": [], "client_txt_path": ""}
                self.builds = []
                self._known_party_members = {"partybro"}
                self.session_tracker = SessionTracker()
                self.messages: list[str] = []

            def _get_active_char(self):
                return self.characters[self.settings["active_character"]]

            def _ignored_characters_low(self):
                return ui_main.MainWindow._ignored_characters_low(self)  # type: ignore[arg-type]

            def statusBar(self):
                m = self.messages
                return type("SB", (), {"showMessage": lambda _s, msg, *_a: m.append(msg)})()

        fake = _FakeMain()
        with (
            patch.object(ui_main, "save_characters"),
            patch.object(ui_main, "save_settings"),
            patch.object(ui_main, "save_session_history"),
            patch.object(ui_main, "scan_recent_history", return_value=(
                {"Zarsamora": CharacterState(name="Zarsamora", level=68), "Shomla": CharacterState(name="Shomla", level=71)},
                "Zarsamora",
                set(),
            )),
        ):
            ok = ui_main.MainWindow._delete_active_character(fake, skip_confirm=True)  # type: ignore[arg-type]
            self.assertTrue(ok)
            self.assertNotIn("Zarsamora", fake.characters)
            self.assertIn("zarsamora", fake.settings["ignored_characters"])
            self.assertEqual(fake.settings["active_character"], "Shomla")

            # Re-escanear Client.txt NO resucita al personaje borrado
            ui_main.MainWindow._merge_client_txt_history(fake)  # type: ignore[arg-type]
            self.assertNotIn("Zarsamora", fake.characters)
            self.assertEqual(fake.settings["active_character"], "Shomla")

            # Eventos en vivo de ignorado o party member NO resucitan ni suman muertes
            ui_main.MainWindow._on_live_log_event(fake, LogEvent("level_up", {"character": "Zarsamora", "ascendancy": "Oracle", "level": 69}))  # type: ignore[arg-type]
            self.assertNotIn("Zarsamora", fake.characters)
            ui_main.MainWindow._on_live_log_event(fake, LogEvent("player_death", {"character": "partybro"}))  # type: ignore[arg-type]
            self.assertEqual(fake.session_tracker.deaths, 0)
            ui_main.MainWindow._on_live_log_event(fake, LogEvent("player_death", {"character": "RandomStranger"}))  # type: ignore[arg-type]
            self.assertEqual(fake.session_tracker.deaths, 0)

    def test_header_has_delete_character_button(self) -> None:
        main_src = _read_main_ui_sources()
        for frag in ("self.btn_del_char", "def _delete_active_character", "def _clear_ignored_characters", "ignored_characters"):
            self.assertIn(frag, main_src)

    def test_f9_price_toast_popup_displays_when_f7_overlay_is_hidden(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion import ui_main
        from poe2_companion.trade_api import TradeListing, TradeSearchResult
        from poe2_companion.ui_overlay import PriceCheckToastPopup

        app = QApplication.instance() or QApplication([])

        class _HiddenOverlay:
            def __init__(self) -> None:
                self.visible = False
                self.toast_calls = 0

            def isVisible(self) -> bool:
                return self.visible

            def show_price_toast(self, *_a, **_k) -> None:
                self.toast_calls += 1

            def show_price_message(self, *_a, **_k) -> None:
                pass

        class _FakeUpgradePopup:
            def __init__(self, visible: bool = False) -> None:
                self.visible = visible
                self.appended: list[TradeSearchResult] = []

            def isVisible(self) -> bool:
                return self.visible

            def append_market_price_line(self, res: TradeSearchResult) -> None:
                self.appended.append(res)

        popup = PriceCheckToastPopup()
        res = TradeSearchResult(
            item_query="Djinn Barya (Nv.Área 65)",
            league="Conquerors of Wraeclast",
            query_id="qb1",
            total_found=48,
            trade_url="https://www.pathofexile.com/trade2/search/poe2/Standard/qb1",
            min_price_label="1 Exalted",
            median_price_label="~3 Exalted",
            applied_filters_summary="Misc: Djinn Barya | Nivel de Área ≥ 65 | Pruebas: 3",
            listings=[
                TradeListing(
                    name="", type_line="Djinn Barya", price_amount=1, price_currency="exalted",
                    price_type="~price", ilvl=65, corrupted=False, unidentified=False,
                    seller_account="SellerA", indexed_ago="hace 2m",
                )
            ],
        )

        class _Main:
            def __init__(self, up_vis: bool = False) -> None:
                self.overlay = _HiddenOverlay()
                self.price_toast_popup = popup
                self.upgrade_popup = _FakeUpgradePopup(visible=up_vis)

            def _overlay_price_panel_visible(self) -> bool:
                return ui_main.MainWindow._overlay_price_panel_visible(self)  # type: ignore[arg-type]

        # 1) F7 oculto + ítem misc (Djinn Barya) -> se abre PriceCheckToastPopup SIN abrir overlay
        m1 = _Main(up_vis=False)
        ui_main.MainWindow._notify_price_result(m1, res, append_eval=False, from_hotkey=True)  # type: ignore[arg-type]
        app.processEvents()
        self.assertTrue(popup.isVisible())
        self.assertFalse(m1.overlay.isVisible())
        self.assertTrue(popup.btn_trade.isEnabled())
        self.assertIn("~3 Exalted", popup.lbl_body.text())
        self.assertIn("Nivel de Área ≥ 65", popup.lbl_body.text())

        # 2) Si UpgradeAlertPopup ya está visible para equipo, actualiza ese popup y oculta el toast duplicado
        m2 = _Main(up_vis=True)
        ui_main.MainWindow._notify_price_result(m2, res, append_eval=True, from_hotkey=True)  # type: ignore[arg-type]
        self.assertEqual(len(m2.upgrade_popup.appended), 1)
        self.assertFalse(popup.isVisible())

    def test_price_toast_popup_shows_errors_and_trade_button(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion.ui_overlay import PriceCheckToastPopup

        app = QApplication.instance() or QApplication([])
        popup = PriceCheckToastPopup()
        popup.show_message("Error HTTP 429 en PoE 2 Trade API")
        app.processEvents()
        self.assertTrue(popup.isVisible())
        self.assertFalse(popup.btn_trade.isEnabled())
        self.assertIn("429", popup.lbl_body.text())
        popup.hide()


class OcrAndLegacyBaselineRegressionTests(unittest.TestCase):
    """Regresiones para errores de OCR en tooltips de PoE 2 y comparaciones contra slots legacy sin stats."""

    def test_ocr_amulet_never_reads_next_line_as_base_energy_shield(self) -> None:
        from poe2_companion.item_evaluator import parse_ocr_tooltip_item

        # Líneas exactas producidas por Windows OCR sobre la captura del usuario
        item = parse_ocr_tooltip_item([
            "SHADE'S LUNAR AMULET OF THE GALAXY",
            "AMULET",
            "REQUIRES: LEVEL 44",
            "+20 Ío MAXIMUKn ENEkGY SHIELD",
            "1096 INCREASED EVASION RATING",
            "+18 TO ALL ATTRIBUTES",
        ])
        self.assertIsNotNone(item)
        assert item is not None
        self.assertEqual(item.energy_shield, 0)
        self.assertEqual(item.armour, 0)
        self.assertEqual(item.evasion, 0)
        self.assertEqual(item.stats_extracted.get("es_flat"), 20.0)
        self.assertEqual(item.stats_extracted.get("evasion_pct"), 10.0)
        self.assertEqual(item.stats_extracted.get("all_attr"), 18.0)

        # Incluso si ENERGY SHIELD está escrito perfecto, jamás debe cruzar salto de línea hacia 1096
        clean_item = parse_ocr_tooltip_item([
            "SHADE'S LUNAR AMULET OF THE GALAXY",
            "AMULET",
            "REQUIRES: LEVEL 44",
            "+20 TO MAXIMUM ENERGY SHIELD",
            "1096 INCREASED EVASION RATING",
            "+18 TO ALL ATTRIBUTES",
        ])
        self.assertIsNotNone(clean_item)
        assert clean_item is not None
        self.assertEqual(clean_item.energy_shield, 0)
        self.assertEqual(clean_item.stats_extracted.get("es_flat"), 20.0)
        self.assertEqual(clean_item.stats_extracted.get("evasion_pct"), 10.0)
        self.assertEqual(clean_item.stats_extracted.get("all_attr"), 18.0)

    def test_ocr_rejoins_split_lines_and_keeps_real_armour_base_es(self) -> None:
        from poe2_companion.item_evaluator import parse_ocr_tooltip_item

        amulet = parse_ocr_tooltip_item([
            "SHADE'S LUNAR AMULET",
            "AMULET",
            "+20 TO MAXIMUM",
            "ENERGY SHIELD",
        ])
        self.assertIsNotNone(amulet)
        assert amulet is not None
        self.assertEqual(amulet.energy_shield, 0)
        self.assertEqual(amulet.stats_extracted.get("es_flat"), 20.0)

        chest = parse_ocr_tooltip_item([
            "Vaal Regalia",
            "Body Armour",
            "Energy Shield: 240",
            "+45 to maximum Life",
        ])
        self.assertIsNotNone(chest)
        assert chest is not None
        self.assertEqual(chest.energy_shield, 240)
        self.assertEqual(chest.stats_extracted.get("life"), 45.0)

    def test_legacy_zero_stat_equipped_slot_does_not_claim_false_upgrade(self) -> None:
        from poe2_companion.item_evaluator import DetailedItem, _compare_item_against_slot
        from poe2_companion.models import CharacterState

        ch = CharacterState(
            name="Tester",
            level=50,
            equipped_items={
                "amulet": {
                    "name": "Skull Choker",
                    "base_type": "Lunar Amulet",
                    "score": 0.0,
                    "stats": {},
                }
            },
        )
        candidate = DetailedItem(
            item_class="Amulets",
            trade_category="accessory.amulet",
            rarity="Magic",
            name="Shade's Lunar Amulet of the Galaxy",
            base_type="Lunar Amulet",
            stats_extracted={"es_flat": 20.0, "all_attr": 18.0},
        )
        comp = _compare_item_against_slot(candidate, 15.0, ch)
        self.assertIsNotNone(comp)
        assert comp is not None
        self.assertFalse(comp.is_upgrade)
        self.assertEqual(comp.pct_improvement, 0.0)
        self.assertIn("re-escanea", " ".join(comp.reasons).lower())


class PoE2V1AuditFixesTests(unittest.TestCase):
    """Regresiones de los 4 arreglos de auditoría: dual-wield/dedup, captura Mobalytics 1.0, bases 1.0 y scoring."""

    def test_equip_item_deduplicates_rings_and_supports_dual_wield_daggers(self) -> None:
        from poe2_companion.item_evaluator import DetailedItem, equip_item_in_character_slot
        from poe2_companion.models import CharacterState

        ch = CharacterState(name="Shomla", level=72)
        r1 = DetailedItem(
            item_class="Rings", trade_category="accessory.ring", rarity="Rare",
            name="Venopuncture", base_type="Iron Ring", stats_extracted={"life": 40.0},
        )
        self.assertEqual(equip_item_in_character_slot(ch, r1, 20.0), "ANILLO 1")
        # Re-equipar el mismo anillo actualiza ANILLO 1, nunca lo duplica en ANILLO 2
        self.assertEqual(equip_item_in_character_slot(ch, r1, 22.0), "ANILLO 1")
        self.assertNotIn("ring2", ch.equipped_items)

        d1 = DetailedItem(
            item_class="Daggers", trade_category="weapon.dagger", rarity="Rare",
            name="Corruption Thirst", base_type="Bloodletting Dagger", phys_dps=157.2, total_dps=171.6,
        )
        d2 = DetailedItem(
            item_class="Daggers", trade_category="weapon.dagger", rarity="Rare",
            name="Nightfang", base_type="Midnight Dirk", phys_dps=190.0, total_dps=190.0,
        )
        self.assertEqual(equip_item_in_character_slot(ch, d1, 60.0), "ARMA PRINCIPAL")
        # Re-equipar la misma daga la actualiza en su ranura sin duplicarla
        self.assertEqual(equip_item_in_character_slot(ch, d1, 64.0), "ARMA PRINCIPAL")
        self.assertNotIn("offhand", ch.equipped_items)
        # Una segunda daga distinta sí llena la mano secundaria
        self.assertEqual(equip_item_in_character_slot(ch, d2, 72.0), "MANO SECUNDARIA")
        self.assertEqual(ch.equipped_items["weapon"]["name"], "Corruption Thirst")
        self.assertEqual(ch.equipped_items["offhand"]["name"], "Nightfang")

    def test_mobalytics_title_cleanup_and_gear_notes_synthesis(self) -> None:
        from poe2_companion.mobalytics_importer import _clean_mobalytics_title, build_from_webview_capture
        from poe2_companion.webview_capture import INJECT_TOOLBAR_JS

        self.assertEqual(
            _clean_mobalytics_title("PoE 2\xa0\n1 SHOT T16 BOSSES! Shadow/Daggers"),
            "1 SHOT T16 BOSSES! Shadow/Daggers",
        )
        payload = {
            "title": "PoE 2\xa0\nShadow Daggers",
            "captured_stages": [
                {
                    "variant_name": "🔰41-Maps",
                    "min_level": 65,
                    "max_level": 100,
                    "skills": [{"main_skill": "Whirling Blades", "supports": []}],
                    "gear_notes": [],
                    "recommended_gear": {
                        "weapon": {"name": "Nightfang", "base_type": "Midnight Dirk", "rarity": "Rare"},
                    },
                }
            ],
        }
        guide = build_from_webview_capture(payload)
        self.assertEqual(guide.title, "Shadow Daggers")
        st = guide.stages[0]
        self.assertEqual((st.min_level, st.max_level), (41, 65))
        self.assertTrue(any("Midnight Dirk" in g for g in st.gear_notes))
        self.assertIn("resolveRef", INJECT_TOOLBAR_JS)
        self.assertIn("[data-slot]", INJECT_TOOLBAR_JS)

    def test_poe2_1_0_dagger_bases_in_filter_forge_and_uniques_db(self) -> None:
        from poe2_companion.crafting_engine import ITEM_BASES
        from poe2_companion.loot_filter_gen import generate_poe2_loot_filter
        from poe2_companion.models import BuildGuide, BuildStage
        from poe2_companion.uniques_db import get_unique_db

        self.assertEqual(ITEM_BASES["gothic_dagger"].name, "Midnight Dirk")
        udb = get_unique_db()
        wb = udb.lookup("Winter's Bite")
        self.assertIsNotNone(wb)
        assert wb is not None
        self.assertEqual(wb.base_type, "Glass Shank")

        shadow = BuildGuide(
            title="Shadow Infiltrator Daggers",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[BuildStage(name="Mapping", unique_items=["Winter's Bite"])],
        )
        flt = generate_poe2_loot_filter(shadow, strictness="balanced")
        for expected in ("Midnight Dirk", "Ritual Dagger", "Crescent Dagger", "Glass Shank"):
            self.assertIn(expected, flt)

    def test_wondertrap_rarity_scoring_ailment_mods_and_reevaluate_cleans_duplicates(self) -> None:
        from poe2_companion.item_evaluator import (
            DetailedItem,
            _extract_semantic_stats,
            reevaluate_character_equipped_items,
            score_item_for_build,
        )
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState

        shadow = BuildGuide(
            title="Shadow Infiltrator Daggers",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[BuildStage(name="Mapping")],
        )
        wondertrap = DetailedItem(
            item_class="Boots",
            trade_category="armour.boots",
            rarity="Unique",
            name="Wondertrap",
            base_type="Silk Slippers",
            energy_shield=67,
            stats_extracted={"lightning_res": 18.0, "total_ele_res": 18.0, "rarity_mf": 50.0},
        )
        fit = score_item_for_build(wondertrap, shadow, char_level=72)
        self.assertGreater(fit.score_float, 15.0)
        self.assertTrue(any("Item Rarity" in p for p in fit.pros))

        parsed_st = _extract_semantic_stats([
            "20% chance to Impale",
            "15% chance to inflict Bleeding",
            "25% chance to Poison",
            "30% increased magnitude of Bleeding",
            "Adds 1 to 4 Physical Damage to Attacks",
        ])
        self.assertEqual(parsed_st.get("impale_chance"), 20.0)
        self.assertEqual(parsed_st.get("bleed_chance"), 15.0)
        self.assertEqual(parsed_st.get("poison_chance"), 25.0)
        self.assertEqual(parsed_st.get("ailment_dmg_pct"), 30.0)
        self.assertEqual(parsed_st.get("flat_phys"), 2.5)

        ch = CharacterState(
            name="Shomla",
            level=72,
            equipped_items={
                "weapon": {
                    "name": "Corruption Thirst", "base_type": "Bloodletting Dagger",
                    "item_class": "Daggers", "slot_family": "weapon",
                    "phys_dps": 157.2, "total_dps": 171.6, "score": 10.0,
                    "fingerprint": "dup-dagger-fp", "stats": {"phys_pct": 16.0},
                },
                "offhand": {
                    "name": "Corruption Thirst", "base_type": "Bloodletting Dagger",
                    "item_class": "Daggers", "slot_family": "weapon",
                    "phys_dps": 157.2, "total_dps": 171.6, "score": 10.0,
                    "fingerprint": "dup-dagger-fp", "stats": {"phys_pct": 16.0},
                },
                "boots": {
                    "name": "Wondertrap", "base_type": "Silk Slippers",
                    "item_class": "Boots", "slot_family": "boots", "rarity": "Unique",
                    "energy_shield": 67, "score": 0.0,
                    "fingerprint": "wt-fp",
                    "stats": {"lightning_res": 18.0, "total_ele_res": 18.0, "rarity_mf": 50.0},
                },
            },
        )
        updated, notes = reevaluate_character_equipped_items(ch, shadow, remove_exact_duplicates=True)
        self.assertNotIn("offhand", ch.equipped_items)
        self.assertEqual(updated, 2)
        self.assertTrue(any("duplicada" in n.lower() for n in notes))
        self.assertGreater(ch.equipped_items["boots"]["score"], 15.0)


class QolAndCustomFilterTests(unittest.TestCase):
    """Pruebas para los 6 QoL nuevos y el creador de filtros super-personalizable."""

    def test_custom_filter_rules_category_overrides_and_drop_simulator(self) -> None:
        from poe2_companion.loot_filter_gen import (
            CustomFilterRule,
            FilterConfig,
            generate_poe2_loot_filter,
            simulate_drop_in_filter,
            validate_poe2_filter_text,
        )
        from poe2_companion.models import BuildGuide, BuildStage

        cfg = FilterConfig()
        cfg.custom_rules = [
            CustomFilterRule(
                name="Dagas Endgame VIP",
                enabled=True,
                action="Show",
                item_class="Daggers",
                base_types=["Midnight Dirk"],
                min_ilvl=74,
                text_hex="#00ffaa",
                border_hex="#00ffaa",
                bg_hex="#0b2220",
                font_size=42,
                beam_color="Purple",
                minimap_icon="Purple Star",
                sound_id=6,
            ),
            CustomFilterRule(
                name="Ocultar arco malo",
                enabled=True,
                action="Hide",
                base_types=["Crude Bow"],
            ),
        ]
        cfg.category_overrides = {
            "tier_s": {"font_size": 45, "beam_color": "Cyan"},
        }
        roundtrip = FilterConfig.from_dict(cfg.to_dict())
        self.assertEqual(len(roundtrip.custom_rules), 2)
        self.assertEqual(roundtrip.category_overrides["tier_s"]["beam_color"], "Cyan")

        build = BuildGuide(title="Shadow Daggers", class_name="Shadow", ascendancy="Infiltrator", stages=[BuildStage(name="Mapping")])
        txt = generate_poe2_loot_filter(build, config=roundtrip)
        ok, warns, count = validate_poe2_filter_text(txt)
        self.assertTrue(ok, f"Warnings: {warns}")
        self.assertGreater(count, 10)

        sim_dagger = simulate_drop_in_filter(
            txt, item_class="Daggers", base_type="Midnight Dirk", rarity="Rare", ilvl=76
        )
        self.assertEqual(sim_dagger["action"], "Show")
        self.assertIn("Dagas Endgame VIP", sim_dagger["rule_comment"])
        self.assertEqual(sim_dagger["beam"], "Purple")
        self.assertTrue(sim_dagger["sound"].startswith("6 "))

        sim_bow = simulate_drop_in_filter(
            txt, item_class="Bows", base_type="Crude Bow", rarity="Normal", ilvl=70
        )
        self.assertEqual(sim_bow["action"], "Hide")

        sim_div = simulate_drop_in_filter(
            txt, item_class="Stackable Currency", base_type="Divine Orb", rarity="Normal", ilvl=80
        )
        self.assertEqual(sim_div["action"], "Show")
        self.assertEqual(sim_div["beam"], "Cyan")
        self.assertEqual(sim_div["font_size"], 45)

    def test_priority_upgrades_and_budgeted_trade_payload(self) -> None:
        from unittest.mock import patch
        from poe2_companion.gear_advisor import compute_priority_upgrades
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState
        from poe2_companion.trade_api import Poe2TradeClient, TradeSearchResult

        build = BuildGuide(title="Shadow Infiltrator Daggers", class_name="Shadow", ascendancy="Infiltrator", stages=[BuildStage(name="Mapping")])
        ch = CharacterState(
            name="Shomla",
            level=74,
            equipped_items={
                "weapon": {"name": "Old Blade", "base_type": "Obsidian Dagger", "score": 30.0, "stats": {}},
                "boots": {"name": "Wondertrap", "base_type": "Silk Slippers", "score": 20.0, "stats": {"lightning_res": 18.0, "total_ele_res": 18.0, "rarity_mf": 50.0}},
            },
        )
        recs = compute_priority_upgrades(ch, build, budget_exalted=15, limit=3)
        self.assertEqual(len(recs), 3)
        self.assertTrue(any("Midnight Dirk" in r.detail for r in recs))
        self.assertTrue(any(r.slot_key == "boots" for r in recs))

        client = Poe2TradeClient()
        client.stat_ids = {"total_ele_res": "pseudo.res", "total_life": "pseudo.life"}
        captured: dict[str, object] = {}

        def fake_fetch(**kwargs):
            captured.update(kwargs)
            return TradeSearchResult(
                item_query="x", league="x", query_id="q", total_found=3,
                trade_url="u", min_price_label="", median_price_label="",
            )

        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            client.search_by_attributes(
                "ele_res>=30 life>=50",
                league="Standard",
                slot_family="ring",
                max_price_amount=15,
                max_price_currency="exalted",
            )
        tf = captured["payload"]["query"]["filters"]["trade_filters"]["filters"]["price"]  # type: ignore[index]
        self.assertEqual(tf, {"option": "exalted", "max": 15.0})

    def test_f9_verdict_quick_price_tag_and_floating_trade_whisper_popup(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion.trade_api import TradeSearchResult
        from poe2_companion.ui_overlay import (
            PriceCheckToastPopup,
            TradeWhisperPopup,
            classify_f9_verdict,
            format_quick_price_tag,
        )

        app = QApplication.instance() or QApplication([])
        r_div = TradeSearchResult(
            item_query="Headhunter", league="Standard", query_id="q1", total_found=5,
            trade_url="https://example.test/1", min_price_label="1.5 Divine", median_price_label="~2 Divine",
        )
        r_ex = TradeSearchResult(
            item_query="Rare Ring", league="Standard", query_id="q2", total_found=9,
            trade_url="https://example.test/2", min_price_label="10 Exalted", median_price_label="~15 Exalted",
        )
        self.assertEqual(format_quick_price_tag(r_div), "~price 2 divine")
        self.assertEqual(format_quick_price_tag(r_ex), "~price 15 exalted")
        self.assertIn("VENDER", classify_f9_verdict(r_div)[0])

        toast = PriceCheckToastPopup()
        toast.show_trade_result(r_div)
        toast.show_trade_result(r_ex)
        app.processEvents()
        self.assertTrue(toast.lbl_verdict.isVisible())
        self.assertTrue(toast.btn_copy_price.isEnabled())
        self.assertEqual(toast.lbl_hist_pos.text(), "2/2")
        toast._step_history(-1)
        self.assertEqual(toast.lbl_hist_pos.text(), "1/2")
        toast.hide()

        tw = TradeWhisperPopup()
        tw.add_whisper({"buyer": "ExileOne", "item": "Midnight Dirk", "price": "15 exalted", "tab": "Sale"})
        tw.add_whisper({"buyer": "ExileTwo", "item": "Omen", "price": "1 divine"})
        app.processEvents()
        self.assertTrue(tw.isVisible())
        self.assertIn("2/2", tw.lbl_hdr.text())
        tw._copy_tpl("/invite {b}")
        self.assertEqual(app.clipboard().text(), "/invite ExileTwo")
        tw._dismiss_current()
        self.assertEqual(len(tw._queue), 1)
        tw._dismiss_current()
        self.assertFalse(tw.isVisible())

    def test_level_up_milestone_toast_app_health_and_personal_backup_zip(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState
        from poe2_companion.progression_advisor import compute_app_health_items, get_level_up_milestone_toast
        from poe2_companion.storage import export_personal_backup_zip, import_personal_backup_zip
        import zipfile

        build = BuildGuide(title="Shadow Infiltrator Daggers", class_name="Shadow", ascendancy="Infiltrator", stages=[BuildStage(id="s1", name="Mapping", min_level=65, max_level=100)])
        ch = CharacterState(name="Shomla", level=74, equipped_items={"amulet": {"score": 0.0, "stats": {}}})
        ms = get_level_up_milestone_toast(ch, build, prev_stage_id="s1")
        self.assertIsNotNone(ms)
        assert ms is not None
        self.assertIn("Midnight Dirk", ms[0] + " " + ms[1])

        health = compute_app_health_items(ch, build, {"client_txt_path": ""})
        ids = {h["id"] for h in health}
        self.assertIn("client_txt", ids)
        self.assertIn("unscanned_gear", ids)

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            dst = Path(tmp) / "dst"
            src.mkdir()
            dst.mkdir()
            (src / "builds.json").write_text("[]", encoding="utf-8")
            (src / "settings.json").write_text(
                json.dumps({"selected_league": "Test", "poesessid": "SECRET", "poesessid_protected": "ENC_SRC"}),
                encoding="utf-8",
            )
            zpath = Path(tmp) / "backup.zip"
            exported = export_personal_backup_zip(zpath, data_dir=src)
            self.assertIn("builds.json", exported)
            self.assertIn("settings.json", exported)
            with zipfile.ZipFile(zpath, "r") as zf:
                s_in_zip = json.loads(zf.read("settings.json").decode("utf-8"))
                self.assertNotIn("poesessid", s_in_zip)
                self.assertNotIn("poesessid_protected", s_in_zip)
                zf.close()
            # Añadir entrada maliciosa para comprobar que se rechaza path traversal
            with zipfile.ZipFile(zpath, "a") as zf:
                zf.writestr("../evil.txt", "boom")

            (dst / "settings.json").write_text(
                json.dumps({"poesessid_protected": "LOCAL_ENC"}), encoding="utf-8"
            )
            restored = import_personal_backup_zip(zpath, data_dir=dst)
            self.assertIn("builds.json", restored)
            self.assertNotIn("../evil.txt", restored)
            self.assertFalse((Path(tmp) / "evil.txt").exists())
            dst_s = json.loads((dst / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(dst_s.get("poesessid_protected"), "LOCAL_ENC")
            self.assertEqual(dst_s.get("selected_league"), "Test")

    def test_equip_scan_mode_rescanning_full_gear_stays_active_until_10_session_slots(self) -> None:
        from unittest.mock import patch
        from poe2_companion import ui_main
        from poe2_companion.item_evaluator import DetailedItem, EQUIPMENT_SLOT_LABELS
        from poe2_companion.models import CharacterState

        ch = CharacterState(
            name="Shomla",
            level=72,
            equipped_items={
                sk: {"name": f"Old {sk}", "base_type": "Base", "score": 10.0, "stats": {}}
                for sk in EQUIPMENT_SLOT_LABELS
            },
        )

        class _FakeStatus:
            def showMessage(self, *_a, **_kw) -> None:
                pass

        class _FakeOverlay:
            def __init__(self) -> None:
                self.scan_calls: list[tuple[bool, int]] = []
            def show_price_message(self, _m: str) -> None:
                pass
            def set_equip_scan_mode(self, active: bool, count: int, _chk: str) -> None:
                self.scan_calls.append((active, count))

        class _FakePopup:
            def __init__(self) -> None:
                self.shown = False
            def hide(self) -> None:
                pass
            def show_comparison(self, *_a, **_kw) -> None:
                self.shown = True

        class _FakeToast:
            def __init__(self) -> None:
                self.toasts: list[str] = []
            def show_toast(self, title: str, *_a, **_kw) -> None:
                self.toasts.append(title)

        class _FakeMain:
            def __init__(self) -> None:
                self._equip_scan_mode = False
                self._equip_scan_session_slots: set[str] = set()
                self._equip_scan_idle_ticks = 0
                self._last_auto_clip_fp = ""
                self.settings = {"inventory_scan_mode": False}
                self.characters = {"Shomla": ch}
                self.builds = []
                self.overlay = _FakeOverlay()
                self.upgrade_popup = _FakePopup()
                self.price_toast_popup = _FakePopup()
                self.phase_toast = _FakeToast()
            def statusBar(self) -> _FakeStatus:
                return _FakeStatus()
            def _get_active_char(self) -> CharacterState:
                return ch
            def _get_active_build(self):
                return None
            def _damage_types_for_current_build(self, _b):
                return None
            def _refresh_equipped_gear_summary_bar(self, _c) -> None:
                pass
            def _format_equip_scan_checklist(self, _c) -> str:
                return ""
            def _on_equip_scan_mode_toggled(self, active: bool) -> None:
                ui_main.MainWindow._on_equip_scan_mode_toggled(self, active)  # type: ignore[arg-type]

        m = _FakeMain()
        with patch.object(ui_main, "save_characters"), patch.object(ui_main, "save_settings"):
            ui_main.MainWindow._on_equip_scan_mode_toggled(m, True)  # type: ignore[arg-type]
            boots = DetailedItem(item_class="Boots", trade_category="armour.boots", rarity="Rare", name="Woe Sole", base_type="Bulwark Greaves", armour=401)
            amulet = DetailedItem(item_class="Amulets", trade_category="accessory.amulet", rarity="Rare", name="New Neck", base_type="Lunar Amulet")
            ui_main.MainWindow._equip_item_and_notify(m, boots, preferred_slot_key="boots")  # type: ignore[arg-type]
            ui_main.MainWindow._equip_item_and_notify(m, amulet, preferred_slot_key="amulet")  # type: ignore[arg-type]

            self.assertTrue(m._equip_scan_mode)
            self.assertEqual(len(m._equip_scan_session_slots), 2)
            self.assertEqual(ch.equipped_items["boots"]["name"], "Woe Sole")
            self.assertFalse(m.upgrade_popup.shown)

            for sk in ("weapon", "offhand", "helmet", "chest", "gloves", "ring1", "ring2", "belt"):
                it = DetailedItem(item_class="Rings", trade_category="accessory.ring", rarity="Rare", name=f"New {sk}", base_type="Iron Ring")
                ui_main.MainWindow._equip_item_and_notify(m, it, preferred_slot_key=sk)  # type: ignore[arg-type]
            self.assertFalse(m._equip_scan_mode)
            self.assertTrue(any("10/10" in t for t in m.phase_toast.toasts))

    def test_passive_ocr_suppressed_during_equip_and_inventory_scan_modes(self) -> None:
        from poe2_companion import ui_main

        class _FakeMain:
            def __init__(self, eq_mode: bool, inv_mode: bool) -> None:
                self._shutting_down = False
                self._hover_capture_busy = False
                self._equip_scan_mode = eq_mode
                self.settings = {"inventory_scan_mode": inv_mode}
                self._ignored_item_fps: set[str] = set()
                self._last_auto_clip_fp = ""
                self.evaluated = False
            def _evaluate_passive_detected_item(self, *_a, **_kw) -> None:
                self.evaluated = True

        lines = ["Woe Sole", "Bulwark Greaves", "Boots", "Armour: 401", "+18% to Lightning Resistance"]
        m_eq = _FakeMain(eq_mode=True, inv_mode=False)
        ui_main.MainWindow._on_passive_ocr_tooltip_lines(m_eq, lines)  # type: ignore[arg-type]
        self.assertFalse(m_eq.evaluated)

        m_inv = _FakeMain(eq_mode=False, inv_mode=True)
        ui_main.MainWindow._on_passive_ocr_tooltip_lines(m_inv, lines)  # type: ignore[arg-type]
        self.assertFalse(m_inv.evaluated)


class ProHudAndWindowMemoryTests(unittest.TestCase):
    """Pruebas del rediseño profesional de cabeceras, Mini-HUD y memoria unificada de pestañas."""

    def test_snap_rect_to_screen_edges_and_corner_presets(self) -> None:
        from PySide6.QtCore import QRect
        from poe2_companion.ui_overlay import snap_rect_to_screen_edges

        avail = QRect(0, 0, 1920, 1040)
        # Cerca de borde izquierdo/superior -> se imanta a (0, 0)
        p_tl = snap_rect_to_screen_edges(QRect(10, 12, 320, 200), avail, threshold=16)
        self.assertEqual((p_tl.x(), p_tl.y()), (0, 0))
        # Cerca de borde derecho/inferior -> se imanta exacto a (1600, 840)
        p_br = snap_rect_to_screen_edges(QRect(1590, 830, 320, 200), avail, threshold=16)
        self.assertEqual((p_br.x(), p_br.y()), (1600, 840))
        # Fuera de pantalla -> se recorta dentro de avail
        p_cl = snap_rect_to_screen_edges(QRect(-50, 9999, 320, 200), avail, threshold=16)
        self.assertEqual((p_cl.x(), p_cl.y()), (0, 840))

    def test_overlay_lock_hover_fade_and_minimal_toolbar(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion.ui_overlay import InGameOverlayWindow

        _app = QApplication.instance() or QApplication([])
        locked_events: list[bool] = []
        fade_events: list[bool] = []
        moved: list[tuple[int, int]] = []
        ov = InGameOverlayWindow(
            on_step_stage=lambda _d: None,
            on_auto_stage=lambda: None,
            on_mark_bonus_done=lambda _k: None,
            on_position_changed=lambda x, y: moved.append((x, y)),
            on_hide_overlay=lambda: None,
            on_quit_app=lambda: None,
            on_open_main_window=lambda _i: None,
            on_lock_changed=lambda b: locked_events.append(b),
            on_hover_fade_changed=lambda b: fade_events.append(b),
        )
        self.assertIsNotNone(ov.btn_mini_more.menu())
        self.assertEqual(ov.lbl_drag_grip.text(), "⠿")
        ov.set_position_locked(True)
        self.assertEqual(locked_events[-1], True)
        self.assertEqual(ov.lbl_drag_grip.text(), "🔒")
        ov.set_hover_fade_enabled(False)
        self.assertEqual(fade_events[-1], False)
        ov._apply_hover_fade(False)
        self.assertEqual(ov.btn_expand.styleSheet(), "")
        ov.snap_to_corner("tr")
        self.assertTrue(len(moved) >= 1)
        ov.close()

    def test_close_event_and_esc_preserve_exact_tab_and_subtab(self) -> None:
        from poe2_companion import ui_main

        class _FakeTabs:
            def __init__(self, idx: int, n: int = 7) -> None:
                self._idx = idx
                self._n = n
            def currentIndex(self) -> int:
                return self._idx
            def setCurrentIndex(self, idx: int) -> None:
                self._idx = idx
            def count(self) -> int:
                return self._n

        class _FakeHub:
            def __init__(self, sub_idx: int) -> None:
                self.sub_tabs = _FakeTabs(sub_idx, n=6)

        class _FakeMain:
            def __init__(self) -> None:
                self.tabs = _FakeTabs(ui_main.TAB_CHARACTER, n=7)
                self.guide_tabs = _FakeTabs(3, n=7)
                self.character_hub = _FakeHub(2)  # Sub-pestaña Filtro
                self._f7_last_tab_index = 0
                self._f7_last_sub_tabs: dict[int, int] = {}
                self._f7_restore_main_window = False

        m = _FakeMain()
        ui_main.MainWindow._remember_current_view_state(m)  # type: ignore[arg-type]
        self.assertTrue(m._f7_restore_main_window)
        self.assertEqual(m._f7_last_tab_index, ui_main.TAB_CHARACTER)
        self.assertEqual(m._f7_last_sub_tabs[ui_main.TAB_CHARACTER], 2)
        self.assertEqual(m._f7_last_sub_tabs[ui_main.TAB_GUIDE], 3)

        # Cambiar a otras pestañas y restaurar -> vuelve exacto a Personaje & Sesión -> Filtro
        m.tabs.setCurrentIndex(0)
        m.guide_tabs.setCurrentIndex(0)
        m.character_hub.sub_tabs.setCurrentIndex(0)
        ui_main.MainWindow._restore_remembered_view_state(m)  # type: ignore[arg-type]
        self.assertEqual(m.tabs.currentIndex(), ui_main.TAB_CHARACTER)
        self.assertEqual(m.character_hub.sub_tabs.currentIndex(), 2)
        self.assertEqual(m.guide_tabs.currentIndex(), 3)

    def test_pin_toggle_and_floating_rect_defaults(self) -> None:
        from poe2_companion.storage import DEFAULT_SETTINGS

        for key in ("app_floating_rect", "overlay_width", "overlay_height", "overlay_locked", "overlay_hover_fade"):
            self.assertIn(key, DEFAULT_SETTINGS)
        src = _read_main_ui_sources()
        self.assertIn("btn_pin_topmost", src)
        self.assertIn("btn_header_more", src)
        self.assertIn("_build_pro_status_bar", src)
        self.assertIn("MainWindow._remember_current_view_state(self)", src)


class ProPolishDetailsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_new_defaults_and_hotkey_conflict_helper(self) -> None:
        from poe2_companion.hotkeys import PALETTE_KEY_OPTIONS, format_hotkey_conflict_status
        from poe2_companion.storage import DEFAULT_SETTINGS

        self.assertEqual(DEFAULT_SETTINGS["app_normal_rect"], [])
        self.assertEqual(DEFAULT_SETTINGS["palette_hotkey"], "Ctrl+K")
        self.assertIs(DEFAULT_SETTINGS["overlay_auto_hide_on_blur"], False)
        self.assertIn("Ctrl+K", PALETTE_KEY_OPTIONS)
        self.assertIn("Desactivado", PALETTE_KEY_OPTIONS)

        has_c, txt_ok = format_hotkey_conflict_status(["F7", "F8", "F9"], [], palette_key="Ctrl+K")
        self.assertFalse(has_c)
        self.assertIn("sin conflictos", txt_ok)
        self.assertIn("Ctrl+K", txt_ok)

        has_c2, txt_bad = format_hotkey_conflict_status(["F7"], ["F9 (ocupado)"], palette_key="Alt+K")
        self.assertTrue(has_c2)
        self.assertIn("F9 (ocupado)", txt_bad)

    def test_auto_hide_on_blur_preserves_overlay_visible(self) -> None:
        from poe2_companion import ui_main

        class _FakeOv:
            def __init__(self) -> None:
                self._vis = True

            def isVisible(self) -> bool:
                return self._vis

            def hide(self) -> None:
                self._vis = False

            def show(self) -> None:
                self._vis = True

        class _FakeWin:
            def __init__(self) -> None:
                self.settings = {"overlay_auto_hide_on_blur": True, "overlay_visible": True}
                self._overlay_hidden_by_blur = False
                self._overlay_hidden_for_fullscreen = False
                self.overlay = _FakeOv()

            def isVisible(self) -> bool:
                return False

            def isMinimized(self) -> bool:
                return False

        w = _FakeWin()
        ui_main.MainWindow._apply_overlay_blur_auto_hide(w, False)  # type: ignore[arg-type]
        self.assertFalse(w.overlay.isVisible())
        self.assertTrue(w._overlay_hidden_by_blur)
        self.assertTrue(w.settings["overlay_visible"])

        ui_main.MainWindow._apply_overlay_blur_auto_hide(w, True)  # type: ignore[arg-type]
        self.assertTrue(w.overlay.isVisible())
        self.assertFalse(w._overlay_hidden_by_blur)

        # Si el usuario lo ocultó manualmente con F7 (overlay_visible=False), no debe reabrirse
        w.overlay.hide()
        w.settings["overlay_visible"] = False
        w._overlay_hidden_by_blur = True
        ui_main.MainWindow._apply_overlay_blur_auto_hide(w, True)  # type: ignore[arg-type]
        self.assertFalse(w.overlay.isVisible())

    def test_reset_all_window_geometries_updates_both_profiles(self) -> None:
        from unittest.mock import patch
        from PySide6.QtCore import QRect
        from poe2_companion import ui_main

        class _FakeScreen:
            def availableGeometry(self) -> QRect:
                return QRect(0, 0, 1920, 1080)

        class _FakeOv:
            def __init__(self) -> None:
                self.pos = (500, 500)
                self.locked = True
                self.shown = False

            def set_position_locked(self, locked: bool) -> None:
                self.locked = locked

            def move(self, x: int, y: int) -> None:
                self.pos = (x, y)

            def show(self) -> None:
                self.shown = True

        class _FakeWin:
            def __init__(self) -> None:
                self.settings = {
                    "app_floating_rect": [100, 100, 1100, 700],
                    "app_normal_rect": [2000, 100, 1100, 700],
                    "overlay_locked": True,
                    "overlay_width": 600,
                    "overlay_height": 500,
                    "overlay_x": 1500,
                    "overlay_y": 900,
                }
                self._floating_geometry = None
                self._normal_geometry = None
                self._app_display_mode = "floating"
                self._overlay_hidden_by_blur = True
                self.overlay = _FakeOv()
                self.geom = None
                self.snacks: list[str] = []

            def isMaximized(self) -> bool:
                return False

            def isVisible(self) -> bool:
                return False

            def isMinimized(self) -> bool:
                return False

            def setGeometry(self, r: QRect) -> None:
                self.geom = r

            def _on_overlay_moved(self, x: int, y: int) -> None:
                self.settings["overlay_x"] = x
                self.settings["overlay_y"] = y

            def _sync_header_toggle_buttons(self) -> None:
                pass

            def show_snackbar(self, message: str, kind: str = "success", duration_ms: int = 3200) -> None:
                self.snacks.append(message)

        w = _FakeWin()
        with patch.object(ui_main.QGuiApplication, "primaryScreen", return_value=_FakeScreen()), \
             patch.object(ui_main, "save_settings", lambda _s: None):
            ui_main.MainWindow._reset_all_window_geometries(w)  # type: ignore[arg-type]

        self.assertEqual(w.overlay.pos, (30, 80))
        self.assertFalse(w.overlay.locked)
        self.assertTrue(w.overlay.shown)
        self.assertEqual(w.settings["overlay_x"], 30)
        self.assertEqual(w.settings["overlay_y"], 80)
        self.assertEqual(w.settings["overlay_width"], 0)
        self.assertEqual(w.settings["overlay_height"], 0)
        self.assertEqual(w.settings["app_floating_rect"], w.settings["app_normal_rect"])
        self.assertFalse(w._overlay_hidden_by_blur)
        self.assertTrue(len(w.snacks) == 1)

    def test_snackbar_and_clickable_status_bar_client_wiring(self) -> None:
        from PySide6.QtWidgets import QWidget
        from poe2_companion.ui_ingame_widgets import InAppSnackbar

        host = QWidget()
        host.resize(1000, 700)
        sb = InAppSnackbar(host)
        sb.show_message("Guardado correctamente", kind="success", duration_ms=2500)
        self.assertFalse(sb.isHidden())
        self.assertEqual(sb.lbl_msg.text(), "Guardado correctamente")
        self.assertLessEqual(sb.x() + sb.width(), host.width())
        self.assertLessEqual(sb.y() + sb.height(), host.height())

        src = _read_main_ui_sources()
        self.assertIn("self.btn_sb_client = QPushButton", src)
        self.assertIn("self.btn_sb_client.clicked.connect(self._show_runtime_diagnostics)", src)
        self.assertIn("self.lbl_sb_client = self.btn_sb_client", src)
        self.assertIn("self.snackbar = InAppSnackbar(self)", src)
        self.assertIn("self.cmb_palette_hotkey = QComboBox()", src)
        self.assertIn("self.lbl_hotkey_conflicts = QLabel", src)


class IntensiveBugHuntRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_webview_capture_and_ui_main_static_fixes(self) -> None:
        wv = (ROOT / "poe2_companion" / "webview_capture.py").read_text(encoding="utf-8")
        self.assertIn("let title = (h1 ? h1.innerText : document.title || '').trim();", wv)
        self.assertIn("document.getElementById('poe2-btn-auto-all')", wv)
        self.assertIn("log_arg = sys.argv[3] if len(sys.argv) > 3 else None", wv)

        main_src = _read_main_ui_sources()
        self.assertIn("\nimport time\n", main_src)
        self.assertNotIn("TAB_DASHBOARD", main_src)
        self.assertNotIn("txt_market_query", main_src)

        pa_src = (ROOT / "poe2_companion" / "progression_advisor.py").read_text(encoding="utf-8")
        self.assertEqual(pa_src.count("def get_level_up_milestone_toast("), 1)
        self.assertEqual(pa_src.count("def compute_app_health_items("), 1)

    def test_quick_setup_wizard_and_session_tracker_spanish(self) -> None:
        from poe2_companion.session_tracker import SessionTracker, _estimate_price_exalted, is_town_or_hideout
        from poe2_companion.ui_ingame_widgets import QuickSetupWizardDialog

        dlg = QuickSetupWizardDialog(
            client_txt_path="C:/fake/Client.txt",
            league="Standard",
            has_build=True,
            equipped_count=5,
        )
        dlg.close()

        st = SessionTracker.from_dict({"deaths": 3, "runs": [], "sales": []})
        self.assertEqual(st.deaths, 3)
        self.assertTrue(is_town_or_hideout("Refugio del Ziggurat"))
        self.assertTrue(is_town_or_hideout("Campamento de Clearfell"))
        self.assertGreater(_estimate_price_exalted("2 orbe divino"), 100.0)
        self.assertGreater(_estimate_price_exalted("5 orbe del caos"), 10.0)

    def test_storage_poesessid_delete_and_empty_builds_not_resurrected(self) -> None:
        import tempfile
        from unittest.mock import patch
        from poe2_companion import storage

        with tempfile.TemporaryDirectory() as td:
            tp = Path(td)
            s_file = tp / "settings.json"
            b_file = tp / "builds.json"
            b_bak = tp / "builds.json.bak"
            with patch.object(storage, "DATA_DIR", tp), \
                 patch.object(storage, "SETTINGS_FILE", s_file), \
                 patch.object(storage, "BUILDS_FILE", b_file):
                s = {"selected_league": "Standard", "poesessid": "TOKEN_ABC"}
                storage.save_settings(s)
                if storage.protect_secret("TOKEN_ABC"):
                    self.assertIn("poesessid_protected", s)
                s["poesessid"] = ""
                storage.save_settings(s)
                self.assertNotIn("poesessid_protected", s)
                raw_s = s_file.read_text(encoding="utf-8")
                self.assertNotIn("poesessid_protected", raw_s)

                b_bak.write_text('[{"id":"b1","title":"Old"}]', encoding="utf-8")
                b_file.write_text("[]", encoding="utf-8")
                self.assertEqual(storage.load_builds(), [])

    def test_pob_xml_level_ranges_and_tree_node_ids(self) -> None:
        from poe2_companion.mobalytics_importer import infer_level_range_from_label, parse_pob2_code
        from poe2_companion.tree_data import PassiveTreeGraph

        xml_raw = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<PathOfBuilding2><Build className="Shadow" ascendClassName="Infiltrator" level="70"/>'
            '<Tree activeSpec="1"><Spec title="Maps" nodes="30,52"/></Tree>'
            '<Skills/><Items/></PathOfBuilding2>'
        )
        bld = parse_pob2_code(xml_raw)
        self.assertEqual(bld.ascendancy, "Infiltrator")

        self.assertEqual(infer_level_range_from_label("PoE 2 Endgame")[:2], (65, 100))
        self.assertEqual(infer_level_range_from_label("T15 Maps")[:2], (65, 100))

        tg = PassiveTreeGraph()
        tg.ensure_loaded()
        main_ids, asc_ids = tg.extract_target_nodes_from_stage([
            "Árbol 'Endgame': 110 nodos pasivos planificados en PoB 2.",
            "Nodos Árbol IDs: 30, 52",
        ], set())
        all_ids = set(main_ids) | set(asc_ids)
        self.assertIn(52, all_ids)
        self.assertIn(30, all_ids)
        self.assertNotIn(110, all_ids)

    def test_item_evaluator_trade_and_gear_advisor_fixes(self) -> None:
        from poe2_companion.gear_advisor import compute_priority_upgrades
        from poe2_companion.item_evaluator import (
            _infer_item_class_from_title,
            compare_item_against_equipped,
            parse_detailed_clipboard_item,
            score_item_for_build,
        )
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState, SkillGroup
        from poe2_companion.trade_api import SLOT_FAMILY_TO_TRADE_CATEGORY

        self.assertEqual(_infer_item_class_from_title("Dualstring Bow"), "bows")
        self.assertEqual(_infer_item_class_from_title("Searing Wand"), "wands")
        self.assertEqual(_infer_item_class_from_title("Ringmail Gauntlets"), "gloves")

        # all_attr no duplica strength/dexterity/intelligence
        amu = parse_detailed_clipboard_item(
            "Rarity: Rare\nTest Amulet\nSolar Amulet\n--------\nItem Level: 80\n--------\n+22 to all Attributes"
        )
        self.assertEqual(amu.stats_extracted.get("all_attr"), 22.0)
        self.assertEqual(amu.stats_extracted.get("strength", 0.0), 0.0)

        # Sceptre de caster/minion con Spirit + Cast Speed puntúa > 0
        minion_build = BuildGuide(
            title="Infernalist Minion Witch",
            class_name="Witch",
            ascendancy="Infernalist",
            stages=[BuildStage(name="Maps", skills=[SkillGroup(main_skill="Skeletal Arsonist")])],
        )
        sceptre = parse_detailed_clipboard_item(
            "Item Class: Sceptres\nRarity: Rare\nSoul Wand\nOmen Sceptre\n--------\n"
            "Item Level: 80\n--------\n+120 to Spirit\n22% increased Cast Speed\n+2 to Level of all Minion Skills"
        )
        sc = score_item_for_build(sceptre, minion_build, char_level=75)
        self.assertGreater(sc.score, 40)

        # 2H no se compara contra offhand dual-wield
        ch = CharacterState(
            name="Test",
            level=75,
            equipped_items={
                "weapon": {"name": "D1", "base_type": "Midnight Dirk", "item_class": "Daggers", "slot_family": "weapon", "score": 60.0, "stats": {}},
                "offhand": {"name": "D2", "base_type": "Honed Dagger", "item_class": "Daggers", "slot_family": "weapon", "score": 55.0, "stats": {}},
            },
        )
        bow = parse_detailed_clipboard_item(
            "Item Class: Bows\nRarity: Rare\nTest Bow\nGemini Bow\n--------\n"
            "Physical Damage: 80-120\nAttacks per Second: 1.40\nItem Level: 80"
        )
        comp = compare_item_against_equipped(bow, 70.0, ch)
        self.assertIsNotNone(comp)
        self.assertEqual(comp.slot_key, "weapon")

        self.assertEqual(SLOT_FAMILY_TO_TRADE_CATEGORY.get("weapon"), "weapon")

        # Gear advisor aplica penalización de resistencias y query de arma para Ranger
        ranger_build = BuildGuide(
            title="Deadeye Lightning Arrow Bow",
            class_name="Ranger",
            ascendancy="Deadeye",
            stages=[BuildStage(name="Maps")],
        )
        ch_r = CharacterState(
            name="R",
            level=70,
            equipped_items={
                "boots": {"name": "B", "base_type": "Silk Slippers", "score": 40.0, "stats": {"fire_res": 75, "cold_res": 75, "lightning_res": 75, "move_speed": 30}},
            },
        )
        recs = compute_priority_upgrades(ch_r, ranger_build, budget_exalted=20, limit=3)
        self.assertTrue(any("proj_gems" in r.attribute_query for r in recs))
        self.assertTrue(any("resistencias" in r.headline.lower() for r in recs))

    def test_crafting_filter_and_uniques_db_fixes(self) -> None:
        from poe2_companion.crafting_engine import (
            CraftedMod,
            from_detailed_item,
            new_base_item,
            simulate_crafting_trials,
            to_clipboard_text,
        )
        from poe2_companion.item_evaluator import parse_detailed_clipboard_item
        from poe2_companion.loot_filter_gen import CustomFilterRule, FilterConfig, generate_poe2_loot_filter
        from poe2_companion.models import BuildGuide, BuildStage

        # CustomFilterRule.from_dict tolera sound_id vacío
        rule = CustomFilterRule.from_dict({"name": "Test", "sound_id": "", "min_ilvl": ""})
        self.assertEqual(rule.sound_id, 1)

        # from_detailed_item lee mod_lines reales
        det = parse_detailed_clipboard_item(
            "Item Class: Rings\nRarity: Rare\nTest Loop\nRuby Ring\n--------\n"
            "Item Level: 75\n--------\n+70 to maximum Life\n+30% to Fire Resistance"
        )
        crafted = from_detailed_item(det)
        self.assertEqual(len(crafted.mods), 2)

        # to_clipboard_text emite daño elemental
        wep = new_base_item("gothic_dagger", ilvl=80)
        wep.rarity = "Rare"
        wep.mods.append(CraftedMod("m1", "prefix", "flat_cold_w", "Adds {v} to Cold Damage (promedio)", 1, 74, 38, 52, 45))
        txt = to_clipboard_text(wep)
        self.assertIn("Elemental Damage:", txt)

        # simulate_crafting_trials no cobra omens no consumidos (omen_whittling con greater_exalted)
        import random
        sim_plain = simulate_crafting_trials(wep, "greater_exalted", {"flat_phys"}, active_omens=set(), trials=10, rng=random.Random(7))
        sim_omen = simulate_crafting_trials(wep, "greater_exalted", {"flat_phys"}, active_omens={"omen_whittling"}, trials=10, rng=random.Random(7))
        self.assertEqual(sim_omen.est_cost_ex, sim_plain.est_cost_ex)

        # Filtro generado no incluye bases obsoletas "Expert " y muestra oro con min_gold_stack=0
        b = BuildGuide(title="Shadow Daggers", class_name="Shadow", stages=[BuildStage(name="Maps")])
        cfg = FilterConfig(show_gold=True, min_gold_stack=0, show_low_currency=False)
        flt = generate_poe2_loot_filter(b, config=cfg)
        self.assertNotIn("Expert ", flt)
        self.assertIn("TODO EL ORO VISIBLE", flt)

        # fetch_single_unique elimina apóstrofos en el slug
        db_src = (ROOT / "poe2_companion" / "uniques_db.py").read_text(encoding="utf-8")
        self.assertIn('clean.replace("\'", "")', db_src)

    def test_overlay_compact_expanded_normal_view_modes_geometry(self) -> None:
        from poe2_companion.ui_overlay import InGameOverlayWindow

        ov = InGameOverlayWindow(
            on_step_stage=lambda _d: None,
            on_auto_stage=lambda: None,
            on_mark_bonus_done=lambda _z: None,
            on_position_changed=lambda _x, _y: None,
        )
        ov.set_view_mode("expanded")
        self.assertGreaterEqual(ov.width(), 760)
        self.assertGreaterEqual(ov.maximumWidth(), 800)

        ov.set_view_mode("compact")
        self.assertLessEqual(ov.height(), 140)
        self.assertTrue(ov.body_widget.isHidden())
        self.assertTrue(ov.size_grip.isHidden())
        self.assertEqual(ov.btn_collapse.text(), "+")

        ov.set_view_mode("normal")
        self.assertFalse(ov.body_widget.isHidden())
        self.assertFalse(ov.size_grip.isHidden())
        self.assertEqual(ov.btn_collapse.text(), "−")
        self.assertGreaterEqual(ov.width(), 455)
        self.assertLessEqual(ov.width(), 510)
        ov.close()

    def test_rare_jewel_pricing_with_explicit_stat_map(self) -> None:
        from unittest.mock import patch
        from poe2_companion.item_evaluator import (
            _infer_item_class_from_title,
            infer_equipment_slot_family,
            parse_detailed_clipboard_item,
        )
        from poe2_companion.trade_api import (
            SLOT_FAMILY_TO_TRADE_CATEGORY,
            Poe2TradeClient,
            TradeSearchResult,
            match_explicit_mod_line,
        )

        self.assertEqual(SLOT_FAMILY_TO_TRADE_CATEGORY.get("jewel"), "jewel")
        self.assertEqual(_infer_item_class_from_title("Time-Lost Ruby"), "jewels")

        explicit_map = {
            "#% increased fire damage": "explicit.stat_3962278098",
            "#% increased presence area of effect": "explicit.stat_101878827",
            "banner skills have #% increased duration": "explicit.stat_2720982137",
        }
        self.assertEqual(
            match_explicit_mod_line("10% increased Fire Damage", explicit_map)[0],  # type: ignore[index]
            "explicit.stat_3962278098",
        )
        self.assertEqual(
            match_explicit_mod_line("20% increased Presence Area of Effect", explicit_map)[0],  # type: ignore[index]
            "explicit.stat_101878827",
        )
        self.assertEqual(
            match_explicit_mod_line("Banner Skills have 21% increased Duration (fractured)", explicit_map)[0],  # type: ignore[index]
            "explicit.stat_2720982137",
        )
        self.assertIsNone(match_explicit_mod_line("10% increased Fire Damage (implicit)", explicit_map))

        sample = (
            "Item Class: Jewels\n"
            "Rarity: Rare\n"
            "Pandemonium Sliver\n"
            "Ruby\n"
            "--------\n"
            "Item Level: 75\n"
            "--------\n"
            "10% increased Fire Damage\n"
            "20% increased Presence Area of Effect\n"
            "Banner Skills have 21% increased Duration\n"
            "--------\n"
            "Place into an allocated Jewel Socket on the Passive Skill Tree. Right click to remove from the Socket."
        )
        det = parse_detailed_clipboard_item(sample)
        self.assertIsNotNone(det)
        assert det is not None
        self.assertEqual(det.trade_category, "jewel")

        client = Poe2TradeClient()
        client.stat_ids = {"total_life": "pseudo.life"}
        client.explicit_stat_map = explicit_map

        calls: list[dict] = []

        def fake_fetch(**kwargs):
            calls.append(kwargs)
            total = 0 if len(calls) == 1 else 12
            return TradeSearchResult(
                item_query=kwargs["label"],
                league=kwargs["league"],
                query_id="qid",
                total_found=total,
                trade_url="https://example.com",
                min_price_label="1 exalted" if total else "Sin resultados",
                median_price_label="2 exalted" if total else "Sin resultados",
                applied_filters_summary=kwargs["filters_summary"],
            )

        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            res = client.search_rare_item_market(
                det, league="Standard", slot_family=infer_equipment_slot_family(det)
            )
        self.assertEqual(res.total_found, 12)
        self.assertEqual(len(calls), 2)
        q1 = calls[0]["payload"]["query"]
        q2 = calls[1]["payload"]["query"]
        self.assertEqual(q1["filters"]["type_filters"]["filters"]["category"]["option"], "jewel")
        self.assertEqual(len(q1["stats"][0]["filters"]), 3)
        self.assertEqual(len(q2["stats"][0]["filters"]), 2)
        self.assertIn("Ranura: jewel", calls[0]["filters_summary"])

        # Time-Lost Jewel incluye filter "type" y joya normal sin mods no lanza ValueError
        tl_det = parse_detailed_clipboard_item(
            "Item Class: Jewels\nRarity: Normal\nTime-Lost Ruby\n--------\nItem Level: 70\n--------\n"
            "Radius: Medium\nPlace into an allocated Jewel Socket on the Passive Skill Tree."
        )
        assert tl_det is not None
        calls.clear()
        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            client.search_rare_item_market(tl_det, league="Standard", slot_family="")
        self.assertEqual(calls[0]["payload"]["query"]["type"], "Time-Lost Ruby")

    def test_conditional_low_life_rarity_and_highlighted_compared_piece(self) -> None:
        from poe2_companion.item_evaluator import (
            DetailedItem,
            SlotUpgradeComparison,
            _extract_semantic_stats,
        )
        from poe2_companion.ui_overlay import UpgradeAlertPopup

        st = _extract_semantic_stats([
            "50% increased Rarity of Items found when on Low Life",
            "22% increased Rarity of Items found",
        ])
        self.assertEqual(st.get("rarity_mf"), 22.0)
        self.assertEqual(st.get("rarity_mf_conditional"), 50.0)

        popup = UpgradeAlertPopup(
            on_confirm_equip=lambda _it, _sc, _sk: None,
            on_ignore_item=lambda _it: None,
        )
        item = DetailedItem(
            item_class="Boots",
            trade_category="armour.boots",
            rarity="Rare",
            name="Vortex Sole",
            base_type="Bound Sandals",
        )
        comp = SlotUpgradeComparison(
            slot_key="boots",
            slot_label="BOTAS",
            replaced_name="Wondertrap (Silk Slippers)",
            old_score=18.6,
            new_score=75.3,
            pct_improvement=304.8,
            is_upgrade=True,
        )
        popup.show_comparison(item, comp)
        txt = popup.lbl_replaces.text()
        self.assertIn("Comparando contra tu equipo guardado", txt)
        self.assertIn("Wondertrap (Silk Slippers)", txt)
        self.assertIn("F10", txt)
        popup.close()

    def test_sound_fx_wav_generation_and_volume_scaling(self) -> None:
        import struct
        from poe2_companion.sound_fx import generate_chime_wav

        def _peak_pcm(wav_bytes: bytes) -> int:
            # Saltar cabecera WAV estándar de 44 bytes (PCM 16-bit mono)
            pcm = wav_bytes[44:]
            samples = struct.unpack(f"<{len(pcm) // 2}h", pcm)
            return max(abs(s) for s in samples) if samples else 0

        self.assertEqual(generate_chime_wav(0.0), b"")
        self.assertEqual(generate_chime_wav(-0.5), b"")

        wav_low = generate_chime_wav(0.2, sound_id=1, kind="filter")
        wav_mid = generate_chime_wav(0.6, sound_id=1, kind="filter")
        wav_hi = generate_chime_wav(1.0, sound_id=1, kind="filter")
        for w in (wav_low, wav_mid, wav_hi):
            self.assertEqual(w[:4], b"RIFF")
            self.assertEqual(w[8:12], b"WAVE")

        p_low, p_mid, p_hi = _peak_pcm(wav_low), _peak_pcm(wav_mid), _peak_pcm(wav_hi)
        self.assertLess(p_low, p_mid)
        self.assertLess(p_mid, p_hi)

        # Diferentes kinds y sound_ids generan WAV válidos
        w_whisper = generate_chime_wav(0.7, kind="whisper")
        w_equip = generate_chime_wav(0.7, kind="equip")
        w_tier_s = generate_chime_wav(0.8, sound_id=6, kind="filter")
        self.assertEqual(w_whisper[:4], b"RIFF")
        self.assertEqual(w_equip[:4], b"RIFF")
        self.assertEqual(w_tier_s[:4], b"RIFF")
        self.assertNotEqual(len(w_whisper), len(w_equip))

        main_src = _read_main_ui_sources()
        hub_src = (ROOT / "poe2_companion" / "ui_character_hub.py").read_text(encoding="utf-8")
        for frag in ("sld_app_sound_vol", "lbl_app_sound_vol", "btn_test_app_sound", "play_sample_sound"):
            self.assertIn(frag, main_src)
        for frag in ("lbl_filter_vol", "btn_test_filter_sound", "_schedule_filter_sound_preview", "play_sample_sound"):
            self.assertIn(frag, hub_src)

    def test_loot_filter_no_distilled_and_legacy_validation(self) -> None:
        from poe2_companion.loot_filter_gen import (
            FILTER_ITEM_CLASSES,
            FilterConfig,
            generate_poe2_loot_filter,
            sanitize_legacy_poe2_filter_text,
            validate_poe2_filter_text,
        )

        cfg = FilterConfig()
        cfg.apply_preset("balanced")
        txt = generate_poe2_loot_filter(None, config=cfg)
        self.assertNotIn('"Distilled"', txt)
        self.assertIn('"Liquid "', txt)
        ok, warns, _cnt = validate_poe2_filter_text(txt)
        self.assertTrue(ok, f"Filtro generado con avisos: {warns}")

        self.assertNotIn("Shields", FILTER_ITEM_CLASSES)
        self.assertIn("Tower Shields", FILTER_ITEM_CLASSES)
        self.assertIn("Bucklers", FILTER_ITEM_CLASSES)

        bad_txt = (
            "Show\n"
            '    Class == "Shields"\n'
            '    BaseType "Distilled" "Expert Gothic Dagger"\n'
        )
        ok_bad, warns_bad, _cnt = validate_poe2_filter_text(bad_txt)
        self.assertFalse(ok_bad)
        joined = " ".join(warns_bad)
        self.assertIn("Shields", joined)
        self.assertIn("Distilled", joined)
        self.assertIn("Expert", joined)

        cleaned, notes = sanitize_legacy_poe2_filter_text(
            'Show\n    Class == "Stackable Currency"\n    BaseType "Essence" "Distilled"\n'
        )
        self.assertNotIn('"Distilled"', cleaned)
        self.assertIn('"Liquid "', cleaned)
        self.assertTrue(notes)

    def test_item_parser_no_overcalculation_negatives_minions_and_ocr_bounds(self) -> None:
        from poe2_companion.item_evaluator import (
            compare_item_against_equipped,
            parse_detailed_clipboard_item,
            parse_ocr_tooltip_item,
            score_item_for_build,
        )
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState, SkillGroup

        ring = parse_detailed_clipboard_item(
            "Item Class: Rings\nRarity: Rare\nPandemonium Hold\nRuby Ring\n--------\n"
            "Item Level: 78\n--------\n"
            "{ Implicit Modifier }\n+25(20-30)% to Fire Resistance (implicit)\n--------\n"
            "+15%(12-16%) to all Elemental Resistances\n"
            "-18% to Cold Resistance\n"
            "+18 to all Attributes\n"
            "+15 to Strength and Dexterity\n"
        )
        assert ring is not None
        self.assertEqual(ring.stats_extracted.get("all_ele_res"), 15.0)
        self.assertEqual(ring.stats_extracted.get("fire_res"), 25.0)
        self.assertEqual(ring.stats_extracted.get("cold_res"), -18.0)
        self.assertEqual(ring.stats_extracted.get("total_ele_res"), 52.0)  # 25 + 45 - 18

        chest = parse_detailed_clipboard_item(
            "Item Class: Body Armours\nRarity: Rare\nGoliath Shell\nUtzaal Cuirass\n--------\n"
            "Armour: 1,245 (augmented)\nEnergy Shield: 107 (augmented)\n--------\n"
            "+23 to maximum Energy Shield\n+110 to maximum Life\n"
        )
        assert chest is not None
        self.assertEqual(chest.armour, 1245)
        self.assertEqual(chest.energy_shield, 107)

        sceptre = parse_detailed_clipboard_item(
            "Item Class: Sceptres\nRarity: Rare\nBlight Baton\nRattling Sceptre\n--------\n"
            "Spirit: 135 (augmented)\n--------\n"
            "Minions have +30% to all Elemental Resistances\n"
            "Minions deal 45% increased Physical Damage\n"
            "Allies in your Presence deal 20% increased Fire Damage\n"
            "Adds 15 to 30 Fire Damage to Spells\n"
        )
        assert sceptre is not None
        self.assertEqual(sceptre.stats_extracted.get("spirit"), 135.0)
        self.assertNotIn("all_ele_res", sceptre.stats_extracted)
        self.assertNotIn("total_ele_res", sceptre.stats_extracted)
        self.assertNotIn("phys_pct", sceptre.stats_extracted)
        self.assertNotIn("fire_pct", sceptre.stats_extracted)
        self.assertNotIn("flat_fire", sceptre.stats_extracted)
        self.assertEqual(sceptre.stats_extracted.get("flat_spell_fire"), 22.5)

        # Comparación de armadura NO duplica es_flat; comparación de anillo separa atributos exactos
        ch = CharacterState(name="Shomla", level=75)
        chest_comp = compare_item_against_equipped(chest, 50.0, ch, damage_types={"physical": 1.0})
        assert chest_comp is not None
        self.assertFalse(any(d.stat_key == "es_flat" for d in chest_comp.stat_diffs))

        ring_comp = compare_item_against_equipped(ring, 55.0, ch, damage_types={"physical": 1.0})
        assert ring_comp is not None
        diff_labels = " | ".join(d.text for d in ring_comp.stat_diffs)
        self.assertIn("Todos los Atributos", diff_labels)
        self.assertIn("Fuerza", diff_labels)
        self.assertIn("Destreza", diff_labels)
        self.assertFalse(any(d.stat_key == "attributes" for d in ring_comp.stat_diffs))
        self.assertNotIn("+30 Atributos", diff_labels)

        # Comparación de arma NO duplica mods locales ya incluidos en DPS/APS/Crit
        wep = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nChimeric Barb\nCinquedea\n--------\n"
            "Physical Damage: 75-130 (augmented)\nCritical Hit Chance: 18.60% (augmented)\n"
            "Attacks per Second: 1.75 (augmented)\n--------\n"
            "48% increased Physical Damage\nAdds 18 to 36 Physical Damage\n"
            "24% increased Critical Hit Chance\n15% increased Attack Speed\n"
        )
        assert wep is not None
        b = BuildGuide(
            id="t_d",
            title="Shadow Daggers",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[BuildStage(name="Maps", skills=[SkillGroup(main_skill="Viper Strike")])],
        )
        wep_score = score_item_for_build(wep, b, char_level=75)
        wep_comp = compare_item_against_equipped(wep, wep_score.score_float, ch, damage_types=wep_score.damage_types)
        assert wep_comp is not None
        wep_diff_keys = {d.stat_key for d in wep_comp.stat_diffs}
        for local_k in ("flat_phys", "phys_pct", "attack_speed", "crit_chance"):
            self.assertNotIn(local_k, wep_diff_keys)

        # OCR ignora ruido numérico inicial y descarta lecturas imposibles (+1096 ES)
        ocr_ok = parse_ocr_tooltip_item([
            "30",
            "Sapphire Ring",
            "Ring",
            "+10% to all Elemental Resistances",
            "+31% to Lightning Resistance",
        ])
        self.assertIsNotNone(ocr_ok)
        assert ocr_ok is not None
        self.assertNotEqual(ocr_ok.name, "30")
        self.assertTrue(ocr_ok.from_ocr)

        ocr_bad = parse_ocr_tooltip_item([
            "Shade's Lunar Amulet",
            "Lunar Amulet",
            "+1096 to maximum Energy Shield",
        ])
        self.assertIsNone(ocr_bad)


class PhasesOneToFourRoadmapTests(unittest.TestCase):
    def test_pure_python_bfs_tree_pathfinding_without_networkx(self) -> None:
        from poe2_companion.tree_data import PassiveNode, PassiveTreeGraph, _SimpleGraph, _bfs_nearest_target

        g = _SimpleGraph()
        for u, v in ((1, 2), (2, 3), (3, 4), (2, 5)):
            g.add_edge(u, v)
        self.assertEqual(g.number_of_nodes(), 5)
        self.assertEqual(g.number_of_edges(), 4)
        path = _bfs_nearest_target(g, {1}, {4, 5})
        self.assertEqual(path, [1, 2, 5])

        tg = PassiveTreeGraph()
        tg.loaded = True
        for nid, x, y, asc in ((10, 0, 0, ""), (11, 1, 0, ""), (12, 2, 0, ""), (20, 10, 10, "Shaman"), (21, 11, 10, "Shaman")):
            tg.nodes[nid] = PassiveNode(node_id=nid, string_id=f"s{nid}", name=f"N{nid}", x=x, y=y, ascendancy_name=asc)
            tg.graph.add_node(nid)
        tg.graph.add_edge(10, 11)
        tg.graph.add_edge(11, 12)
        tg.graph.add_edge(20, 21)
        self.assertEqual(tg.compute_next_steps_path({10}, [12]), [11, 12])
        self.assertEqual(tg.compute_ascendancy_path({20}, [21], ascendancy="Shaman"), [21])

    def test_economy_cache_parse_lookup_ttl_and_trade_instant(self) -> None:
        from poe2_companion.economy_cache import Poe2EconomyCache, parse_poe_ninja_exchange_payload
        from poe2_companion.trade_api import Poe2TradeClient, SpecialMarketItem

        sample = {
            "core": {"rates": {"exalted": 100.0, "chaos": 10.0}, "items": []},
            "items": [{"id": "annul", "name": "Orb of Annulment"}],
            "lines": [{"id": "annul", "primaryValue": 0.5, "volumePrimaryValue": 42, "sparkline": {"totalChange": 12.5}}],
        }
        rates, quotes = parse_poe_ninja_exchange_payload(sample, "Currency")
        self.assertEqual(rates["divine"], 100.0)
        self.assertAlmostEqual(rates["chaos"], 10.0, places=1)
        q = quotes["orb of annulment"]
        self.assertEqual(q.exalted_value, 50.0)
        self.assertEqual(q.change_7d_pct, 12.5)
        self.assertIn("50.0 Exalted", q.price_label)

        ec = Poe2EconomyCache(ttl_sec=600.0)
        ec.store_quotes("TestLeague", rates, quotes, now_ts=1000.0)
        self.assertTrue(ec.is_fresh("TestLeague", now_ts=1500.0))
        self.assertFalse(ec.is_fresh("TestLeague", now_ts=1700.0))
        hit = ec.lookup_instant_price("Orb of Annulment", "TestLeague", allow_fetch=False, now_ts=1100.0)
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.exalted_value, 50.0)

        client = Poe2TradeClient()
        client.economy_cache = ec
        res = client.search_special_item_market(
            SpecialMarketItem(kind="currency_or_misc", name="", base_type="Orb of Annulment"),
            league="TestLeague",
        )
        self.assertEqual(res.min_price_label, "50.0 Exalted")
        self.assertIn("poe.ninja", res.exchange_rate_note)

    def test_high_value_mods_and_custom_mod_ratio_search(self) -> None:
        from poe2_companion.item_evaluator import detect_high_value_mods, parse_detailed_clipboard_item
        from poe2_companion.trade_api import Poe2TradeClient

        boots = parse_detailed_clipboard_item(
            "Item Class: Boots\nRarity: Rare\nStorm Stride\nBound Sandals\n--------\n"
            "30% increased Movement Speed\n+95 to maximum Life\n+40% to Fire Resistance\n+35% to Cold Resistance\n"
        )
        assert boots is not None
        badges = detect_high_value_mods(boots)
        self.assertTrue(any("Move Speed" in b for b in badges))
        self.assertTrue(any("Vida" in b for b in badges))
        self.assertTrue(any("Resis" in b for b in badges))

        client = Poe2TradeClient()
        client.stat_ids = {"move_speed": "s.ms", "total_life": "s.life", "total_ele_res": "s.res"}
        captured = {}

        def _fake_fetch(**kwargs):
            captured["payload"] = kwargs["payload"]
            from poe2_companion.trade_api import TradeSearchResult
            return TradeSearchResult(
                item_query="x",
                league="L",
                query_id="q1",
                total_found=1,
                trade_url="",
                min_price_label="1 Exalted",
                median_price_label="1 Exalted",
            )

        with unittest.mock.patch.object(client, "_run_search_and_fetch", side_effect=_fake_fetch):
            client.search_rare_item_market(
                boots,
                league="Standard",
                slot_family="boots",
                selected_stat_keys=["move_speed"],
                min_roll_ratio=0.90,
            )
        flts = captured["payload"]["query"]["stats"][0]["filters"]
        self.assertEqual(len(flts), 1)
        self.assertEqual(flts[0]["id"], "s.ms")
        self.assertEqual(flts[0]["value"]["min"], 27)  # 30 * 0.90

    def test_session_profitability_per_char_filters_and_zone_bonus_alerts(self) -> None:
        from poe2_companion.campaign_data import find_pending_campaign_bonuses_for_zone
        from poe2_companion.session_tracker import SessionTracker
        from poe2_companion import storage

        st = SessionTracker(start_ts=1000.0)
        st.record_loot_drop("1 Divine Orb", 100.0)
        st.record_loot_drop("20 Exalted", 20.0)
        sm = st.get_summary(now_ts=1000.0 + 1800.0, divine_to_exalted=100.0)
        self.assertEqual(sm["total_earned_exalted"], 120.0)
        self.assertAlmostEqual(sm["exalted_per_hour"], 240.0, places=1)
        self.assertAlmostEqual(sm["divine_per_hour"], 2.4, places=2)
        st2 = SessionTracker.from_dict(st.to_dict(), now_ts=1000.0 + 1800.0)
        self.assertEqual(st2.manual_loot_exalted, 120.0)

        # Per-character filter profiles round-trip in temp dir
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            orig = storage.FILTER_CONFIG_FILE
            storage.FILTER_CONFIG_FILE = Path(td) / "filter_config.json"
            try:
                storage.save_filter_config({"strictness": "uber"}, character_name="Shomla")
                storage.save_filter_config({"strictness": "campaign"}, character_name="Llomla")
                self.assertEqual(storage.load_filter_config("Shomla")["strictness"], "uber")
                self.assertEqual(storage.load_filter_config("Llomla")["strictness"], "campaign")
            finally:
                storage.FILTER_CONFIG_FILE = orig

        pending = find_pending_campaign_bonuses_for_zone("The Venom Crypts", set())
        self.assertTrue(len(pending) >= 1)
        cleared = find_pending_campaign_bonuses_for_zone("The Venom Crypts", {"the venom crypts"})
        self.assertEqual(cleared, [])

    def test_phase2_ux_fixes_and_phase4_modular_mixins(self) -> None:
        from poe2_companion.ui_builds_tab import BuildsTabMixin
        from poe2_companion.ui_dashboard_tab import DashboardTabMixin
        from poe2_companion.ui_main import MainWindow
        from poe2_companion.ui_market_tab import MarketTabMixin
        from poe2_companion.ui_settings_tab import SettingsTabMixin

        self.assertTrue(issubclass(MainWindow, DashboardTabMixin))
        self.assertTrue(issubclass(MainWindow, MarketTabMixin))
        self.assertTrue(issubclass(MainWindow, BuildsTabMixin))
        self.assertTrue(issubclass(MainWindow, SettingsTabMixin))

        main_lines = (ROOT / "poe2_companion" / "ui_main.py").read_text(encoding="utf-8").splitlines()
        self.assertLess(len(main_lines), 3800)

        all_src = _read_main_ui_sources()
        self.assertIn("_clear_character_equipped_gear_confirmed", all_src)
        self.assertIn("sld_opacity.setRange(45, 100)", all_src)
        self.assertIn("Ahora (Prioridades)", all_src)
        ov_src = (ROOT / "poe2_companion" / "ui_overlay.py").read_text(encoding="utf-8")
        self.assertIn("sld_mini_opacity.setRange(45, 100)", ov_src)
        self.assertIn("btn_toggle_mods", ov_src)
        self.assertIn("_run_exp_market_search", ov_src)

    def test_unidentified_unique_parses_without_name_and_queries_by_base_type(self) -> None:
        from poe2_companion.item_evaluator import parse_detailed_clipboard_item
        from poe2_companion.trade_api import Poe2TradeClient, SpecialMarketItem, UniqueCatalogItem

        clip = (
            "Item Class: Two Hand Maces\n"
            "Rarity: Unique\n"
            "Temple Maul\n"
            "--------\n"
            "Physical Damage: 32-66\n"
            "Cold Damage: 9-15 (augmented)\n"
            "Critical Hit Chance: 5.00%\n"
            "Attacks per Second: 1.20\n"
            "--------\n"
            "Requires: Level 1, 52 Str\n"
            "--------\n"
            "Adds 9 to 15 Cold Damage\n"
            "Gain 35 Life per enemy killed\n"
            "--------\n"
            "Unidentified\n"
        )
        detailed = parse_detailed_clipboard_item(clip)
        self.assertIsNotNone(detailed)
        assert detailed is not None
        self.assertTrue(detailed.unidentified)
        self.assertEqual(detailed.name, "")
        self.assertEqual(detailed.base_type, "Temple Maul")

        client = Poe2TradeClient()
        client._set_uniques([UniqueCatalogItem(name="Shyaba", base_type="Temple Maul", category="weapon")])
        seen_payloads: list[dict] = []

        def _fake_req(url: str, payload=None, timeout: int = 15):
            if "/search/poe2/" in url:
                seen_payloads.append(payload)
                return {"id": "qid123", "total": 1, "result": ["item1"]}
            if "/fetch/" in url:
                return {
                    "result": [
                        {
                            "item": {"name": "Shyaba", "typeLine": "Temple Maul", "ilvl": 40, "identified": True},
                            "listing": {
                                "price": {"amount": 5, "currency": "chaos", "type": "~price"},
                                "account": {"name": "seller1"},
                                "indexed": "2026-12-26T12:00:00Z",
                            },
                        }
                    ]
                }
            return {}

        with unittest.mock.patch.object(client, "get_exchange_rates", return_value={"exalted": 1.0, "chaos": 2.0, "divine": 100.0}), \
                unittest.mock.patch.object(client, "_request_json", side_effect=_fake_req):
            # Case A: name="" (normal path after parser fix)
            res_a = client.search_special_item_market(
                SpecialMarketItem(
                    kind="unique",
                    name="",
                    base_type="Temple Maul",
                    rarity="Unique",
                    unidentified=True,
                ),
                league="Standard",
            )
            # Case B: defensive path if someone passes name="Temple Maul" with unidentified=True
            res_b = client.search_special_item_market(
                SpecialMarketItem(
                    kind="unique",
                    name="Temple Maul",
                    base_type="Temple Maul",
                    rarity="Unique",
                    unidentified=True,
                ),
                league="Standard",
            )

        self.assertEqual(len(seen_payloads), 2)
        for p in seen_payloads:
            q = p["query"]
            self.assertNotIn("name", q)
            self.assertEqual(q["type"], "Temple Maul")
            self.assertEqual(q["filters"]["type_filters"]["filters"]["rarity"]["option"], "unique")
        self.assertIn("posible: Shyaba", res_a.applied_filters_summary)
        self.assertIn("posible: Shyaba", res_b.applied_filters_summary)

    def test_search_unique_http_400_unknown_item_name_falls_back_to_type(self) -> None:
        from poe2_companion.trade_api import Poe2TradeClient

        client = Poe2TradeClient()
        seen_payloads: list[dict] = []

        def _fake_req(url: str, payload=None, timeout: int = 15):
            if "/search/poe2/" in url:
                seen_payloads.append(payload)
                if "name" in payload.get("query", {}):
                    raise RuntimeError(
                        'Error HTTP 400 en PoE 2 Trade API: {"error":{"code":2,"message":"Unknown item name"}}'
                    )
                return {"id": "qid456", "total": 1, "result": ["item1"]}
            if "/fetch/" in url:
                return {
                    "result": [
                        {
                            "item": {"name": "Shyaba", "typeLine": "Temple Maul", "ilvl": 40, "identified": True},
                            "listing": {
                                "price": {"amount": 1, "currency": "regal", "type": "~price"},
                                "account": {"name": "seller2"},
                                "indexed": "2026-12-26T12:00:00Z",
                            },
                        }
                    ]
                }
            return {}

        with unittest.mock.patch.object(client, "get_exchange_rates", return_value={"exalted": 1.0, "chaos": 2.0, "divine": 100.0}), \
                unittest.mock.patch.object(client, "_request_json", side_effect=_fake_req):
            res = client.search_unique_market(
                item_name="Unknown Unique Name",
                league="Standard",
                fallback_base_type="Temple Maul",
            )

        self.assertEqual(len(seen_payloads), 2)
        self.assertEqual(seen_payloads[0]["query"].get("name"), "Unknown Unique Name")
        self.assertNotIn("name", seen_payloads[1]["query"])
        self.assertEqual(seen_payloads[1]["query"].get("type"), "Temple Maul")
        self.assertEqual(seen_payloads[1]["query"]["filters"]["type_filters"]["filters"]["rarity"]["option"], "unique")
        self.assertEqual(res.total_found, 1)
        self.assertEqual(res.listings[0].name, "Shyaba")

    def test_f7_and_mode_switches_never_duplicate_minihud_over_full_app(self) -> None:
        from unittest.mock import patch
        from poe2_companion import ui_main
        from poe2_companion.ui_settings_tab import SettingsTabMixin

        class _FakeTabs:
            def __init__(self, idx: int) -> None:
                self._idx = idx

            def currentIndex(self) -> int:
                return self._idx

            def setCurrentIndex(self, idx: int) -> None:
                self._idx = idx

            def count(self) -> int:
                return 7

        class _FakeOverlay:
            def __init__(self, visible: bool = False) -> None:
                self._visible = visible

            def isVisible(self) -> bool:
                return self._visible

            def setVisible(self, vis: bool) -> None:
                self._visible = bool(vis)

            def hide(self) -> None:
                self._visible = False

            def show(self) -> None:
                self._visible = True

        class _FakeMain:
            def __init__(self, overlay_app_mode: bool, display_mode: str) -> None:
                self._overlay_app_mode = overlay_app_mode
                self._app_display_mode = display_mode
                self._overlay_hidden_for_fullscreen = False
                self._overlay_hidden_by_blur = True
                self._f7_restore_main_window = False
                self._f7_last_tab_index = ui_main.TAB_GUIDE
                self._f7_last_sub_tabs: dict[int, int] = {}
                self._visible = True
                self.tabs = _FakeTabs(ui_main.TAB_TREE)
                self.overlay = _FakeOverlay(visible=False)
                self.settings = {"overlay_visible": True, "overlay_auto_hide_on_blur": True}
                self.builds = []

            def isVisible(self) -> bool:
                return self._visible

            def isMinimized(self) -> bool:
                return False

            def hide(self) -> None:
                self._visible = False

            def _flush_build_editor_to_memory(self) -> None:
                pass

            def _sync_header_toggle_buttons(self) -> None:
                pass

            def _apply_app_overlay_presentation(self, show_now: bool = False) -> None:
                if show_now and self.overlay.isVisible():
                    self.overlay.hide()
                self._visible = True

        # 1) Ventana normal (_overlay_app_mode=False) y 2) Ventana flotante (_overlay_app_mode=True)
        for ov_mode, disp_mode in ((False, "floating"), (True, "floating")):
            fake = _FakeMain(ov_mode, disp_mode)
            with patch.object(ui_main, "save_settings"), patch.object(ui_main.QTimer, "singleShot"):
                ui_main.MainWindow.toggle_overlay_visibility(fake)
                self.assertFalse(fake.isVisible())
                self.assertFalse(fake.overlay.isVisible())
                self.assertTrue(fake._f7_restore_main_window)
                self.assertEqual(fake._f7_last_tab_index, ui_main.TAB_TREE)

                fake.overlay.show()
                fake.tabs.setCurrentIndex(ui_main.TAB_SETTINGS)
                ui_main.MainWindow.toggle_overlay_visibility(fake)
                self.assertTrue(fake.isVisible())
                self.assertFalse(fake.overlay.isVisible())
                self.assertFalse(fake._f7_restore_main_window)
                self.assertEqual(fake.tabs.currentIndex(), ui_main.TAB_TREE)

            # 3) _apply_overlay_blur_auto_hide(True) con App Completa visible no muestra Mini-HUD
            fake._overlay_hidden_by_blur = True
            SettingsTabMixin._apply_overlay_blur_auto_hide(fake, True)
            self.assertFalse(fake.overlay.isVisible())

        # 4) Comprobación de código fuente en _apply_app_overlay_presentation
        main_src = (ROOT / "poe2_companion" / "ui_main.py").read_text(encoding="utf-8")
        start = main_src.index("def _apply_app_overlay_presentation(")
        end = main_src.index("def show_initial_window(", start)
        block = main_src[start:end]
        self.assertIn("self.overlay.hide()", block)
        self.assertNotIn("self.overlay.show()", block)


class IdealAppFeaturesTests(unittest.TestCase):
    def test_advanced_ctrl_alt_c_affix_tiers_and_simple_estimation(self) -> None:
        from poe2_companion.item_evaluator import (
            format_affix_summary_badge,
            parse_detailed_clipboard_item,
        )

        adv_clip = (
            "Item Class: Boots\n"
            "Rarity: Rare\n"
            "Storm Stride\n"
            "Bound Sandals\n"
            "--------\n"
            "Item Level: 81\n"
            "--------\n"
            "{ Prefix Modifier \"Cheetah's\" (Tier: 1) — Speed }\n"
            "30% increased Movement Speed\n"
            "{ Prefix Modifier \"Vigorous\" (Tier: 2) — Life }\n"
            "+95(90-99) to maximum Life\n"
            "{ Suffix Modifier \"of the Magma\" (Tier: 1) — Elemental, Fire, Resistance }\n"
            "+43(42-45)% to Fire Resistance\n"
            "{ Suffix Modifier \"of the Walrus\" (Tier: 2) — Elemental, Cold, Resistance }\n"
            "+38(36-41)% to Cold Resistance\n"
            "{ Suffix Modifier \"of the Tempest\" (Tier: 3) — Elemental, Lightning, Resistance }\n"
            "+33(30-35)% to Lightning Resistance\n"
        )
        it = parse_detailed_clipboard_item(adv_clip)
        assert it is not None
        self.assertTrue(it.has_advanced_mod_info)
        self.assertEqual(it.prefix_count, 2)
        self.assertEqual(it.open_prefixes, 1)
        self.assertEqual(it.suffix_count, 3)
        self.assertEqual(it.open_suffixes, 0)
        badge = format_affix_summary_badge(it)
        self.assertIn("2/3 Prefijos (1 libre)", badge)
        self.assertIn("3/3 Sufijos (lleno)", badge)
        self.assertIn("T1", badge)

        simple_clip = (
            "Item Class: Boots\n"
            "Rarity: Rare\n"
            "Dusk Pace\n"
            "Bound Sandals\n"
            "--------\n"
            "Item Level: 75\n"
            "--------\n"
            "25% increased Movement Speed\n"
            "+70 to maximum Life\n"
            "+35% to Fire Resistance\n"
        )
        it_s = parse_detailed_clipboard_item(simple_clip)
        assert it_s is not None
        self.assertFalse(it_s.has_advanced_mod_info)
        self.assertEqual(it_s.prefix_count, 2)
        self.assertEqual(it_s.suffix_count, 1)
        self.assertIn("~2/3 Prefijos", format_affix_summary_badge(it_s))

    def test_global_character_stats_and_swap_alerts(self) -> None:
        from poe2_companion.item_evaluator import (
            compute_character_global_stats,
            compute_swap_global_alerts,
            parse_detailed_clipboard_item,
            serialize_equipped_item,
        )
        from poe2_companion.models import CharacterState

        old_boots = parse_detailed_clipboard_item(
            "Item Class: Boots\nRarity: Rare\nOld Boots\nBound Sandals\n--------\n"
            "+40% to Cold Resistance\n+30 to Dexterity\n+30 to Spirit\n"
        )
        chest = parse_detailed_clipboard_item(
            "Item Class: Body Armours\nRarity: Rare\nSafe Chest\nUtzaal Cuirass\n--------\n"
            "+45% to all Elemental Resistances\n+55% to Fire Resistance\n"
            "+55% to Cold Resistance\n+55% to Lightning Resistance\n"
        )
        helmet = parse_detailed_clipboard_item(
            "Item Class: Helmets\nRarity: Rare\nSafe Helm\nHunter Hood\n--------\n"
            "+35% to all Elemental Resistances\n"
        )
        assert old_boots is not None and chest is not None and helmet is not None
        ch = CharacterState(
            name="Shomla",
            level=75,
            equipped_items={
                "boots": serialize_equipped_item(old_boots, 50.0),
                "chest": serialize_equipped_item(chest, 60.0),
                "helmet": serialize_equipped_item(helmet, 55.0),
            },
        )
        gs = compute_character_global_stats(ch)
        # Penalización Nv.75 = -60, all_ele = 80, cold = 40+55 -> 75+40 = 115
        self.assertEqual(gs["penalty"], -60.0)
        self.assertGreaterEqual(gs["cold_res"], 75.0)

        new_boots_bad = parse_detailed_clipboard_item(
            "Item Class: Boots\nRarity: Rare\nNo Res Boots\nBound Sandals\n--------\n"
            "30% increased Movement Speed\n+100 to maximum Life\n"
        )
        assert new_boots_bad is not None
        # Bajar la res de frío en el pecho para provocar caída bajo 75%
        ch.equipped_items["chest"]["stats"]["cold_res"] = 10.0
        ch.equipped_items["helmet"]["stats"]["all_ele_res"] = 20.0
        # cold_res before = -60 + (45+20) + 10 + 40 = 55; after = 15 (baja más)
        alerts = compute_swap_global_alerts(ch, "boots", new_boots_bad)
        self.assertTrue(any("Frío" in a for a in alerts))
        self.assertTrue(any("Destreza" in a for a in alerts))
        self.assertTrue(any("Spirit" in a for a in alerts))

        # Al alcanzar el cap >=75% muestra alerta verde
        ch.equipped_items["chest"]["stats"]["cold_res"] = 50.0
        # before = -60 + 65 + 50 + 0 = 55; after with +25% cold = 80
        ch.equipped_items["boots"]["stats"]["cold_res"] = 0.0
        good_boots = parse_detailed_clipboard_item(
            "Item Class: Boots\nRarity: Rare\nCap Boots\nBound Sandals\n--------\n"
            "+25% to Cold Resistance\n"
        )
        assert good_boots is not None
        alerts_ok = compute_swap_global_alerts(ch, "boots", good_boots)
        self.assertTrue(any("¡Alcanzas cap de Res. Frío!" in a for a in alerts_ok))

    def test_pobbin_url_fetch_and_recommended_gear_extraction(self) -> None:
        import base64
        import zlib
        from unittest.mock import MagicMock, patch
        from poe2_companion.mobalytics_importer import (
            import_pob2_from_input,
            looks_like_pobbin_url,
            parse_pob2_code,
        )

        self.assertTrue(looks_like_pobbin_url("https://pobb.in/AbCd1234"))
        self.assertTrue(looks_like_pobbin_url("pobb.in/XyZ987"))
        self.assertTrue(looks_like_pobbin_url("https://poe.ninja/poe2/pob/abc123"))
        self.assertTrue(looks_like_pobbin_url("https://pastebin.com/AbCd1234"))
        self.assertFalse(looks_like_pobbin_url("https://mobalytics.gg/poe-2/builds/foo"))

        xml = (
            '<PathOfBuilding>'
            '<Build className="Shadow" ascendClassName="Infiltrator" level="82"/>'
            '<Notes>Combo: Viper Strike + Blade Vortex</Notes>'
            '<Tree><Spec title="Endgame" nodes="101,102,103"/></Tree>'
            '<Skills><SkillSet title="Main"><Skill mainActiveSkill="1" enabled="true">'
            '<Gem nameSpec="Viper Strike" enabled="true"/>'
            '<Gem nameSpec="Deadly Poison" support="true" enabled="true"/>'
            '</Skill></SkillSet></Skills>'
            '<Items activeItemSet="1">'
            '<Item id="1">Rarity: UNIQUE\nShyaba\nTemple Maul\n--------\nAdds 9 to 15 Cold Damage</Item>'
            '<Item id="2">Rarity: RARE\nStorm Stride\nBound Sandals\n30% increased Movement Speed\n+90 to maximum Life</Item>'
            '<ItemSet id="1"><Slot name="Weapon 1" itemId="1"/><Slot name="Boots" itemId="2"/></ItemSet>'
            '</Items>'
            '</PathOfBuilding>'
        )
        pob_code = base64.urlsafe_b64encode(zlib.compress(xml.encode("utf-8"))).decode("ascii")
        g = parse_pob2_code(pob_code)
        self.assertEqual(g.class_name, "Shadow")
        self.assertEqual(g.ascendancy, "Infiltrator")
        self.assertIn("Shyaba", g.stages[0].unique_items)
        self.assertEqual(g.stages[0].recommended_gear["weapon"]["name"], "Shyaba")
        self.assertEqual(g.stages[0].recommended_gear["boots"]["base_type"], "Bound Sandals")

        fake_resp = MagicMock()
        fake_resp.read.side_effect = [pob_code.encode("utf-8"), b""]
        fake_resp.headers = {}
        fake_resp.__enter__.return_value = fake_resp
        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            g2 = import_pob2_from_input("https://pobb.in/TestBuild99")
            self.assertIn("https://pobb.in/TestBuild99/raw", mock_open.call_args[0][0].full_url)
        self.assertEqual(g2.source_url, "https://pobb.in/TestBuild99")
        self.assertEqual(g2.stages[0].recommended_gear["boots"]["name"], "Storm Stride")

    def test_unique_economy_cache_atlas_presets_and_hideout_hotkey(self) -> None:
        from poe2_companion.economy_cache import Poe2EconomyCache, parse_poe_ninja_unique_overview_payload
        from poe2_companion.hotkeys import HIDEOUT_KEY_OPTIONS, HOTKEY_ID_HIDEOUT
        from poe2_companion.ingame_tools import ATLAS_STRATEGY_PRESETS
        from poe2_companion.trade_api import Poe2TradeClient

        payload = {
            "core": {"rates": {"exalted": 350.0, "chaos": 25.0}},
            "lines": [
                {"name": "Mageblood", "primaryValue": 2.0, "listingCount": 40, "corrupted": False, "sparkLine": {"totalChange": 5.5}},
                {"name": "Mageblood", "primaryValue": 1.2, "listingCount": 80, "corrupted": True, "sparkLine": {"totalChange": -3.0}},
            ],
        }
        rates, uqs = parse_poe_ninja_unique_overview_payload(payload, "UniqueAccessories")
        self.assertEqual(rates["divine"], 350.0)
        # Prefiere la entrada no-corrupta
        self.assertEqual(uqs["mageblood"].divine_value, 2.0)
        self.assertEqual(uqs["mageblood"].exalted_value, 700.0)
        self.assertEqual(uqs["mageblood"].change_7d_pct, 5.5)

        ec = Poe2EconomyCache(ttl_sec=600.0)
        ec.store_quotes("TestLg", rates, {}, now_ts=1000.0, unique_quotes=uqs)
        hit = ec.lookup_instant_unique_price("Mageblood", "TestLg", allow_fetch=False, now_ts=1200.0)
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.price_label, "2.00 Divine")

        client = Poe2TradeClient()
        client.economy_cache = ec
        res = client.search_unique_market("Mageblood", league="TestLg")
        self.assertEqual(res.query_id, "poe-ninja-unique")
        self.assertEqual(res.min_price_label, "2.00 Divine")
        self.assertIn("poe.ninja", res.exchange_rate_note)

        # Con corrupted_filter='true' NO debe devolver el cache genérico
        with unittest.mock.patch.object(client, "_run_search_and_fetch") as mock_live:
            mock_live.return_value = res
            client.search_unique_market("Mageblood", league="TestLg", corrupted_filter="true")
            mock_live.assert_called_once()

        self.assertGreaterEqual(len(ATLAS_STRATEGY_PRESETS), 6)
        self.assertIn("F5", HIDEOUT_KEY_OPTIONS)
        self.assertIsNone(HIDEOUT_KEY_OPTIONS["Desactivado"])
        self.assertEqual(HOTKEY_ID_HIDEOUT, 9106)

    def test_perfect_item_craft_plan_generator(self) -> None:
        from poe2_companion.crafting_engine import generate_perfect_item_craft_plan

        plan = generate_perfect_item_craft_plan(
            base_id="lizardscale_boots",
            desired_mod_groups=["move_speed", "life_arm", "res_fire", "res_cold", "res_light", "res_chaos"],
            target_tier=1,
            include_sockets_quality=True,
            include_vaal=True,
        )
        self.assertEqual(plan.base_id, "lizardscale_boots")
        self.assertLessEqual(len(plan.selected_prefixes), 3)
        self.assertLessEqual(len(plan.selected_suffixes), 3)
        self.assertGreaterEqual(plan.ilvl_required, 65)
        self.assertGreater(plan.total_est_cost_ex, 0.0)
        self.assertTrue(len(plan.steps) >= 5)
        self.assertTrue(len(plan.simulator_steps) >= 3)
        self.assertTrue(any(st.material_id == "vaal" for st in plan.steps))
        self.assertIn("move_speed", plan.market_query)


class MarketParityFinalFeaturesTests(unittest.TestCase):
    def test_sparkline_points_and_rare_ilvl_corrupted_filters(self) -> None:
        from poe2_companion.economy_cache import (
            Poe2EconomyCache,
            parse_poe_ninja_exchange_payload,
            parse_poe_ninja_unique_overview_payload,
        )
        from poe2_companion.item_evaluator import parse_detailed_clipboard_item
        from poe2_companion.trade_api import Poe2TradeClient, TradeSearchResult

        ex_payload = {
            "core": {"rates": {"exalted": 100.0, "chaos": 10.0}},
            "items": [{"id": "divine", "name": "Divine Orb"}],
            "lines": [{"id": "divine", "primaryValue": 1.0, "volumePrimaryValue": 500, "sparkline": {"totalChange": 8.0, "data": [0, 2, 4, 8]}}],
        }
        rates, qs = parse_poe_ninja_exchange_payload(ex_payload, "Currency")
        self.assertEqual(qs["divine orb"].sparkline_points, [0.0, 2.0, 4.0, 8.0])

        uq_payload = {
            "core": {"rates": {"exalted": 200.0}},
            "lines": [{"name": "Headhunter", "primaryValue": 10.0, "listingCount": 12, "corrupted": False, "sparkLine": {"totalChange": -2.5, "data": [10, 9, 8, 7.5]}}],
        }
        _, uqs = parse_poe_ninja_unique_overview_payload(uq_payload, "UniqueAccessories")
        self.assertEqual(uqs["headhunter"].sparkline_points, [10.0, 9.0, 8.0, 7.5])

        ec = Poe2EconomyCache(ttl_sec=600.0)
        ec.store_quotes("LgSp", rates, qs, now_ts=1000.0, unique_quotes=uqs)
        hit = ec.lookup_instant_unique_price("Headhunter", "LgSp", allow_fetch=False, now_ts=1100.0)
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.sparkline_points, [10.0, 9.0, 8.0, 7.5])

        boots = parse_detailed_clipboard_item(
            "Item Class: Boots\nRarity: Rare\nWind Runner\nBound Sandals\n--------\n"
            "Item Level: 80\n--------\n30% increased Movement Speed\n+90 to maximum Life\n"
        )
        assert boots is not None
        client = Poe2TradeClient()
        client.stat_ids = {"move_speed": "s.ms", "total_life": "s.life"}
        captured = {}

        def _fake_fetch(**kwargs):
            captured["payload"] = kwargs["payload"]
            return TradeSearchResult(
                item_query="x", league="L", query_id="q1", total_found=1,
                trade_url="", min_price_label="1 Ex", median_price_label="1 Ex",
            )

        with unittest.mock.patch.object(client, "_run_search_and_fetch", side_effect=_fake_fetch):
            client.search_rare_item_market(
                boots, league="Standard", slot_family="boots",
                selected_stat_keys=["move_speed"], min_roll_ratio=0.9,
                min_ilvl=75, corrupted_filter="false",
            )
        flt = captured["payload"]["query"]["filters"]
        self.assertEqual(flt["type_filters"]["filters"]["ilvl"]["min"], 75)
        self.assertEqual(flt["misc_filters"]["filters"]["corrupted"]["option"], "false")

    def test_stack_size_and_session_loot_calculation(self) -> None:
        from poe2_companion.economy_cache import Poe2EconomyCache, InstantPriceQuote
        from poe2_companion.session_tracker import SessionTracker
        from poe2_companion.trade_api import Poe2TradeClient, parse_special_or_misc_clipboard_item

        sp = parse_special_or_misc_clipboard_item(
            "Item Class: Stackable Currency\nRarity: Currency\nExalted Orb\n--------\nStack Size: 12/20\n"
        )
        self.assertIsNotNone(sp)
        assert sp is not None
        self.assertEqual(sp.stack_size, 12)

        ec = Poe2EconomyCache(ttl_sec=600.0)
        ec.store_quotes(
            "LgSt",
            {"divine": 100.0, "exalted": 1.0},
            {"chaos orb": InstantPriceQuote("Chaos Orb", "Currency", 5.0, 0.05, 1.0, 50.0, sparkline_points=[1.0, 1.5])},
            now_ts=1000.0,
        )
        sp_c = parse_special_or_misc_clipboard_item(
            "Item Class: Stackable Currency\nRarity: Currency\nChaos Orb\n--------\nStack Size: 7/20\n"
        )
        assert sp_c is not None
        client = Poe2TradeClient()
        client.economy_cache = ec
        res = client.search_special_item_market(sp_c, league="LgSt")
        self.assertEqual(res.stack_size, 7)
        self.assertEqual(res.estimated_exalted, 5.0)
        self.assertEqual(res.sparkline_points, [1.0, 1.5])

        st = SessionTracker(start_ts=1000.0)
        st.record_loot_drop("Chaos Orb (×7)", res.estimated_exalted * res.stack_size)
        self.assertEqual(st.manual_loot_exalted, 35.0)

    def test_spanish_to_english_translator_and_trade_integration(self) -> None:
        from poe2_companion.es_en_translator import (
            translate_spanish_item_name,
            translate_spanish_mod_line_to_english,
        )
        from poe2_companion.trade_api import match_explicit_mod_line, parse_special_or_misc_clipboard_item

        self.assertEqual(translate_spanish_item_name("Orbe Divino"), "Divine Orb")
        self.assertEqual(translate_spanish_item_name("Barya de Djinn"), "Djinn Barya")
        self.assertEqual(translate_spanish_item_name("Gema de habilidad sin cortar (Nivel 14)"), "Uncut Skill Gem (Level 14)")
        self.assertEqual(translate_spanish_item_name("Piedra de camino (Nivel 15)"), "Waystone (Tier 15)")
        self.assertEqual(translate_spanish_item_name("Esencia mayor de abrasión"), "Greater Essence of Abrasion")
        self.assertEqual(translate_spanish_item_name("Presagio de tallado"), "Omen of Whittling")
        self.assertEqual(translate_spanish_item_name("Shyaba"), "Shyaba")

        self.assertEqual(
            translate_spanish_mod_line_to_english("+35% a la resistencia al fuego"),
            "+35% to Fire Resistance",
        )
        self.assertEqual(
            translate_spanish_mod_line_to_english("+2 al nivel de todas las habilidades de hechizos"),
            "+2 to Level of all Spell Skills",
        )

        sp_es = parse_special_or_misc_clipboard_item(
            "Clase de objeto: Monedas de prueba\nRareza: Normal\nBarya de Djinn\n--------\nNivel de área: 75\n"
        )
        assert sp_es is not None
        self.assertEqual(sp_es.kind, "area_level_key")
        self.assertEqual(sp_es.base_type, "Djinn Barya")
        self.assertEqual(sp_es.area_level, 75)

        stat_map = {"+#% to fire resistance": "explicit.fire_res"}
        hit = match_explicit_mod_line("+35% a la resistencia al fuego", stat_map)
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit[0], "explicit.fire_res")
        self.assertEqual(hit[1], 35.0)

    def test_update_checker_semver_and_github_and_json_feeds(self) -> None:
        import json
        from unittest.mock import MagicMock, patch
        from poe2_companion.update_checker import (
            check_for_updates,
            is_newer_version,
            normalize_update_feed_url,
            parse_semver,
        )

        self.assertEqual(parse_semver("v2.1.3"), (2, 1, 3))
        self.assertTrue(is_newer_version("v2.0.1", "2.0.0"))
        self.assertFalse(is_newer_version("v2.0.0", "2.0.0"))
        self.assertEqual(
            normalize_update_feed_url("owner/poe2-companion"),
            "https://api.github.com/repos/owner/poe2-companion/releases/latest",
        )
        self.assertEqual(
            normalize_update_feed_url("https://github.com/owner/repo"),
            "https://api.github.com/repos/owner/repo/releases/latest",
        )

        gh_body = json.dumps({
            "tag_name": "v2.2.0",
            "html_url": "https://github.com/owner/repo/releases/tag/v2.2.0",
            "body": "Notas de la versión",
            "assets": [{"name": "PoE2Companion-Windows.zip", "browser_download_url": "https://example.com/PoE2Companion-Windows.zip"}],
        }).encode("utf-8")
        fake_resp = MagicMock()
        fake_resp.read.return_value = gh_body
        fake_resp.__enter__.return_value = fake_resp
        with patch("urllib.request.urlopen", return_value=fake_resp):
            r = check_for_updates("owner/repo", current_version="2.0.0")
        self.assertTrue(r.ok)
        self.assertTrue(r.has_update)
        self.assertEqual(r.latest_version, "2.2.0")
        self.assertTrue(r.download_url.endswith(".zip"))

        empty_r = check_for_updates("", current_version="2.0.0")
        self.assertFalse(empty_r.ok)


class AutoUpdaterAndGitHubSyncTests(unittest.TestCase):
    def test_default_repo_and_sha256_and_safe_update_preparation(self) -> None:
        import hashlib
        import io
        import tempfile
        import zipfile
        from unittest.mock import patch
        from poe2_companion.storage import DEFAULT_SETTINGS
        from poe2_companion.update_checker import (
            DEFAULT_UPDATE_REPO,
            UpdateCheckResult,
            download_and_prepare_update,
            parse_sha256sums,
        )

        self.assertEqual(DEFAULT_SETTINGS["update_feed_url"], DEFAULT_UPDATE_REPO)
        self.assertEqual(DEFAULT_UPDATE_REPO, "Llomla/poe2-companion")
        self.assertTrue(DEFAULT_SETTINGS["auto_check_updates"])

        # Construir ZIP de prueba en memoria con PoE2Companion/PoE2Companion.exe
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("PoE2Companion/PoE2Companion.exe", b"MZ-FAKE-EXE")
        zip_bytes = buf.getvalue()
        good_hash = hashlib.sha256(zip_bytes).hexdigest()
        sums_txt = f"{good_hash}  PoE2Companion-Windows.zip\n"
        self.assertEqual(parse_sha256sums(sums_txt, "PoE2Companion-Windows.zip"), good_hash)

        class _FakeResp:
            def __init__(self, data: bytes) -> None:
                self._bio = io.BytesIO(data)
                self.headers = {"Content-Length": str(len(data))}

            def read(self, n: int = -1) -> bytes:
                return self._bio.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        res = UpdateCheckResult(
            ok=True,
            current_version="2.0.0",
            latest_version="2.0.1",
            has_update=True,
            download_url="https://example.com/PoE2Companion-Windows.zip",
            checksum_url="https://example.com/SHA256SUMS.txt",
        )
        with tempfile.TemporaryDirectory() as td:
            def _fake_open(req, timeout=30.0):
                url = getattr(req, "full_url", str(req))
                if "SHA256SUMS.txt" in url:
                    return _FakeResp(sums_txt.encode("utf-8"))
                return _FakeResp(zip_bytes)

            with patch("urllib.request.urlopen", side_effect=_fake_open):
                script_path, src_dir = download_and_prepare_update(
                    res, install_dir=Path(td) / "inst", temp_root=Path(td) / "stage"
                )
            self.assertTrue(script_path.is_file())
            self.assertTrue((src_dir / "PoE2Companion.exe").is_file())
            ps_txt = script_path.read_text(encoding="utf-8")
            self.assertIn("/XD data", ps_txt)

            # Verificar rechazo por SHA-256 inválido
            def _bad_open(req, timeout=30.0):
                url = getattr(req, "full_url", str(req))
                if "SHA256SUMS.txt" in url:
                    return _FakeResp((("0" * 64) + "  PoE2Companion-Windows.zip\n").encode("utf-8"))
                return _FakeResp(zip_bytes)

            with patch("urllib.request.urlopen", side_effect=_bad_open):
                with self.assertRaises(RuntimeError):
                    download_and_prepare_update(
                        res, install_dir=Path(td) / "inst2", temp_root=Path(td) / "stage2"
                    )

            # Verificar rechazo contra ZipSlip
            evil_buf = io.BytesIO()
            with zipfile.ZipFile(evil_buf, "w") as zf:
                zf.writestr("../evil.txt", b"boom")
            evil_bytes = evil_buf.getvalue()
            res_no_chk = UpdateCheckResult(
                ok=True, current_version="2.0.0", latest_version="2.0.1", has_update=True,
                download_url="https://example.com/PoE2Companion-Windows.zip",
            )
            with patch("urllib.request.urlopen", return_value=_FakeResp(evil_bytes)):
                with self.assertRaises(RuntimeError):
                    download_and_prepare_update(
                        res_no_chk, install_dir=Path(td) / "inst3", temp_root=Path(td) / "stage3"
                    )

    def test_open_source_github_sync_excludes_private_and_build_dirs(self) -> None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "sync_github_source", ROOT / "scripts" / "sync_github_source.py"
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        collected = mod.collect_open_source_files(ROOT)
        rels = {rel for rel, _ in collected}
        self.assertIn("poe2_companion/ui_main.py", rels)
        self.assertIn("LICENSE", rels)
        self.assertIn(".gitignore", rels)
        self.assertIn(".github/workflows/ci.yml", rels)
        self.assertIn(".github/workflows/release.yml", rels)
        allowed_seed = {
            "build_seed_data/poe2_tree_1_0_v3.json",
            "build_seed_data/icon_index.json",
            "build_seed_data/uniques_db.json",
            "build_seed_data/trade_catalog_cache.json",
            "build_seed_data/assets/tree/background-druid.webp",
            "build_seed_data/assets/tree/background-duelist.webp",
            "build_seed_data/assets/tree/background-huntress.webp",
            "build_seed_data/assets/tree/background-mercenary.webp",
            "build_seed_data/assets/tree/background-monk.webp",
            "build_seed_data/assets/tree/background-ranger.webp",
            "build_seed_data/assets/tree/background-shadow.webp",
            "build_seed_data/assets/tree/background-sorceress.webp",
            "build_seed_data/assets/tree/background-warrior.webp",
            "build_seed_data/assets/tree/background-witch.webp",
            "build_seed_data/assets/tree/frame.webp",
            "build_seed_data/assets/tree/group-background.webp",
            "build_seed_data/assets/tree/mastery-effect-active.webp",
            "build_seed_data/assets/tree/skills.webp",
        }
        for rel in allowed_seed:
            self.assertIn(rel, rels)
        for rel in rels:
            for bad_prefix in ("data/", "dist/", "build/", "build_seed_data/assets/icons/"):
                self.assertFalse(rel.startswith(bad_prefix), f"No debe subir {rel}")
            if rel.startswith("build_seed_data/"):
                self.assertIn(rel, allowed_seed, f"Solo seed genérico permitido: {rel}")
            self.assertFalse(rel.endswith(".zip"))
            self.assertFalse(rel.endswith(".exe"))

    def test_v21_es_v_paperdoll_regression_and_free_upgrades(self) -> None:
        from poe2_companion.models import CharacterState
        from poe2_companion.ui_character_hub import CharacterHubWidget
        from poe2_companion.session_tracker import SessionTracker
        from poe2_companion.item_evaluator import parse_detailed_clipboard_item, serialize_equipped_item, detect_free_gear_upgrades

        clip = """Item Class: Boots
Rarity: Rare
Vortex Sole
Bound Sandals
--------
Energy Shield: 68
--------
Requirements:
Level: 65
--------
Sockets: S
--------
Item Level: 70
--------
30% increased Movement Speed
+154 to maximum Life
+24 to maximum Energy Shield
+34% to Cold Resistance
"""
        det = parse_detailed_clipboard_item(clip)
        self.assertIsNotNone(det)
        assert det is not None
        self.assertTrue(det.quality_known)
        self.assertEqual(det.quality, 0)
        self.assertTrue(det.sockets_known)
        self.assertEqual(det.sockets_total, 1)
        self.assertEqual(det.sockets_filled, 0)

        ch = CharacterState(name="TestES", level=72)
        ch.equipped_items["boots"] = serialize_equipped_item(det, 75.0)
        upgrades = detect_free_gear_upgrades(ch)
        tags = {u["tag"] for u in upgrades}
        self.assertIn("0% Cal.", tags)
        self.assertIn("1 Eng. vacío", tags)

        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])
        hub = CharacterHubWidget(session_tracker=SessionTracker())
        try:
            hub._refresh_paperdoll(ch)
            self.assertTrue(hasattr(hub, "lbl_free_upgrades_strip"))
            self.assertIn("0% calidad", hub.lbl_free_upgrades_strip.text())
        finally:
            hub.deleteLater()

    def test_v21_parse_item_for_perfect_craft_all_sources(self) -> None:
        from poe2_companion.crafting_engine import parse_item_for_perfect_craft, generate_perfect_item_craft_plan

        mob_txt = """Obsidian Dagger
(100-139)% increased Physical Damage
Adds 20 to 30 Physical Damage
+4 to Level of all Melee Skills
22% increased Attack Speed
"""
        p1 = parse_item_for_perfect_craft(mob_txt)
        self.assertEqual(p1.base_id, "gothic_dagger")
        self.assertEqual(p1.source_kind, "mobalytics_text")
        for grp in ("phys_pct", "flat_phys", "level_melee", "attack_speed"):
            self.assertIn(grp, p1.desired_mod_groups)
        plan = generate_perfect_item_craft_plan(p1.base_id, p1.desired_mod_groups, target_tier=p1.target_tier)
        self.assertGreaterEqual(len(plan.steps), 3)

        slot_dict = {
            "slot": "boots",
            "name": "Botas Recomendadas",
            "base_type": "Dragonscale Boots",
            "item_class": "Boots",
            "mods": ["30% increased Movement Speed", "+110 to maximum Life", "+38% to Fire Resistance"],
        }
        p2 = parse_item_for_perfect_craft(slot_dict, slot_hint="boots")
        self.assertEqual(p2.base_id, "lizardscale_boots")
        self.assertEqual(p2.source_kind, "build_slot")
        self.assertIn("move_speed", p2.desired_mod_groups)
        self.assertIn("life_arm", p2.desired_mod_groups)
        self.assertIn("res_fire", p2.desired_mod_groups)

        poe_txt = """Item Class: Amulets
Rarity: Rare
Solar Pendant
Solar Amulet
--------
Item Level: 80
--------
+14 to Spirit (implicit)
--------
+45 to Spirit
+3 to Level of all Spell Skills
+22% to Chaos Resistance
"""
        p3 = parse_item_for_perfect_craft(poe_txt)
        self.assertEqual(p3.base_id, "solar_amulet")
        self.assertEqual(p3.source_kind, "poe2_clipboard")
        self.assertIn("spirit_amu", p3.desired_mod_groups)
        self.assertIn("level_all_amu", p3.desired_mod_groups)
        self.assertIn("res_chaos", p3.desired_mod_groups)

    def test_v21_session_tracker_remove_and_undo(self) -> None:
        from poe2_companion.session_tracker import SessionTracker

        st = SessionTracker(start_ts=1000.0)
        st.record_loot_drop("Drop: 10 Ex", 10.0, log_timestamp="10:00:00")
        st.record_loot_drop("Drop: 1 Divine", 100.0, log_timestamp="10:05:00")
        self.assertEqual(len(st.sales), 2)
        self.assertAlmostEqual(st.manual_loot_exalted, 110.0, places=1)
        removed = st.undo_last_sale()
        self.assertIsNotNone(removed)
        self.assertEqual(len(st.sales), 1)
        self.assertAlmostEqual(st.manual_loot_exalted, 10.0, places=1)
        st.remove_sale_at(0)
        self.assertEqual(len(st.sales), 0)
        self.assertAlmostEqual(st.manual_loot_exalted, 0.0, places=1)

    def test_v21_dont_undersell_warning_and_verdict(self) -> None:
        from poe2_companion.item_evaluator import (
            ItemEvaluationReport,
            detect_dont_undersell_warning,
            parse_detailed_clipboard_item,
        )
        from poe2_companion.ui_overlay import classify_f9_verdict

        adv_txt = """Item Class: Boots
Rarity: Rare
Wind Stride
Dragonscale Boots
--------
Item Level: 80
--------
{ Prefix Modifier "Cheetah's" (Tier: 1) }
35% increased Movement Speed
{ Prefix Modifier "Rapturous" (Tier: 2) }
+95 to maximum Life
{ Suffix Modifier "of the Tempest" (Tier: 2) }
+34% to Lightning Resistance
"""
        det = parse_detailed_clipboard_item(adv_txt)
        self.assertIsNotNone(det)
        assert det is not None
        warn = detect_dont_undersell_warning(det)
        self.assertIn("NO LO REGALES", warn)
        rep = ItemEvaluationReport(
            item=det,
            active_fit=None,
            best_alt_fit=None,
            market_worthy=True,
            market_reason="T1/T2",
        )
        label, _fg, _bg = classify_f9_verdict(None, rep)
        self.assertIn("NO LO REGALES", label)

    def test_v21_spirit_budget_and_atlas_persistence(self) -> None:
        from poe2_companion.models import CharacterState
        from poe2_companion.progression_advisor import compute_spirit_budget

        ch = CharacterState(
            name="AuraTester",
            level=70,
            equipped_items={"amulet": {"stats": {"spirit": 40}}},
            active_spirit_buffs=["herald_of_ice", "wind_dancer", "ghost_dance"],
            atlas_progress={"atlas_core": 24, "atlas_breach": 6},
        )
        sb = compute_spirit_budget(ch)
        self.assertEqual(sb["campaign_spirit"], 100)
        self.assertEqual(sb["gear_spirit"], 40)
        self.assertEqual(sb["total_spirit"], 140)
        self.assertEqual(sb["reserved_spirit"], 90)
        self.assertTrue(sb["ok"])
        restored = CharacterState.from_dict(ch.to_dict())
        self.assertEqual(restored.active_spirit_buffs, ["herald_of_ice", "wind_dancer", "ghost_dance"])
        self.assertEqual(restored.atlas_progress["atlas_core"], 24)
        self.assertEqual(restored.atlas_progress["atlas_breach"], 6)

    def test_v21_maxroll_and_poeninja_importers(self) -> None:
        from poe2_companion.mobalytics_importer import (
            looks_like_maxroll_url,
            looks_like_poeninja_build_url,
            parse_maxroll_or_poeninja_html,
        )

        self.assertTrue(looks_like_maxroll_url("https://maxroll.gg/poe2/build-guides/spark-stormweaver"))
        self.assertTrue(looks_like_poeninja_build_url("https://poe.ninja/poe2/builds/dawn/character/Test"))
        self.assertFalse(looks_like_maxroll_url("https://mobalytics.gg/poe-2/builds/demo"))

        html_sample = """<html><head><title>Spark Stormweaver Endgame - Maxroll.gg</title></head>
        <body><h1>Spark Stormweaver</h1>
        <h2>Skill Gems</h2><p>Spark: Archmage, Arcane Tempo, Considered Casting</p>
        <h2>Equipment</h2><p>Prioritize +Spirit, +Spell Damage and Lightning Resistance</p>
        </body></html>"""
        g = parse_maxroll_or_poeninja_html(html_sample, "https://maxroll.gg/poe2/build-guides/spark-stormweaver")
        self.assertEqual(g.import_source, "maxroll")
        self.assertEqual(g.author, "Maxroll")
        self.assertIn("Spark Stormweaver", g.title)

    def test_v21_overlay_presets_and_desktop_shortcut(self) -> None:
        import sys
        from PySide6.QtWidgets import QApplication
        from poe2_companion.ui_overlay import InGameOverlayWindow
        from poe2_companion.runtime_checks import create_desktop_shortcut

        _app = QApplication.instance() or QApplication([])
        seen: list[str] = []
        ov = InGameOverlayWindow(
            on_step_stage=lambda _d: None,
            on_auto_stage=lambda: None,
            on_mark_bonus_done=lambda _k: None,
            on_position_changed=lambda _x, _y: None,
            on_preset_changed=lambda p: seen.append(p),
        )
        try:
            self.assertEqual(ov.apply_overlay_preset("farming"), "farming")
            self.assertEqual(ov.view_mode, "strip")
            self.assertEqual(ov.apply_overlay_preset("trade"), "trade")
            self.assertFalse(ov.isVisible())
            self.assertEqual(ov.apply_overlay_preset("campaign"), "campaign")
            self.assertEqual(ov.view_mode, "normal")
            self.assertEqual(seen, ["farming", "trade", "campaign"])
        finally:
            ov.hide()
            ov.deleteLater()

        if sys.platform.startswith("win"):
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                dummy = td_p / "PoE2Companion.exe"
                dummy.write_bytes(b"MZ")
                lnk = create_desktop_shortcut(dummy, shortcut_name="PoE2TestShortcut", desktop_dir=td_p)
                self.assertTrue(lnk.is_file())
                self.assertEqual(lnk.suffix.lower(), ".lnk")

    def test_v211_builds_tab_mixin_static_helpers_work_on_instance_and_class(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage
        from poe2_companion.ui_builds_tab import BuildsTabMixin

        class _DummyBuilds(BuildsTabMixin):
            pass

        inst = _DummyBuilds()
        payload = {"title": "Test", "stages": [{"name": "Endgame", "passives": [], "skills": []}]}
        s_inst = inst._describe_capture(payload, True)
        s_cls = BuildsTabMixin._describe_capture(payload, True)
        self.assertEqual(s_inst, s_cls)

        g1 = BuildGuide(title="Build A", class_name="Shadow", ascendancy="Infiltrator", stages=[BuildStage(name="S1")])
        g2 = BuildGuide(title="Build B", class_name="Shadow", ascendancy="Infiltrator", stages=[BuildStage(name="S1"), BuildStage(name="S2")])
        self.assertEqual(inst._build_fingerprint(g1), BuildsTabMixin._build_fingerprint(g1))
        diffs_i = inst._diff_build_guides(g1, g2)
        diffs_c = BuildsTabMixin._diff_build_guides(g1, g2)
        self.assertEqual(diffs_i, diffs_c)
        self.assertTrue(any("Título:" in d for d in diffs_i))
        inst._apply_imported_build(g1, g2, True)
        self.assertEqual(g1.title, "Build B")
        self.assertEqual(len(g1.stages), 2)

    def test_v211_fetch_single_unique_uses_matched_slug(self) -> None:
        from unittest.mock import patch
        from poe2_companion import uniques_db as udb_mod

        fake_html = '<div class="itemName typeLine"><span>Test Blade</span></div>'
        with tempfile.TemporaryDirectory() as td:
            tmp_db = Path(td) / "uniques.json"
            with patch.object(udb_mod, "UNIQUES_DB_FILE", tmp_db), patch.object(udb_mod, "_fetch_text", return_value=fake_html):
                db = udb_mod.UniqueDatabase()
                info = db.fetch_single_unique("Test Unique")
            self.assertIsNotNone(info)
            assert info is not None
            self.assertEqual(info.slug, "/us/Test_Unique")
            self.assertEqual(info.base_type, "Test Blade")

    def test_v211_ast_no_missing_self_or_undefined_names_across_package(self) -> None:
        import ast
        import builtins

        builtins_set = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__spec__"}
        pkg_dir = ROOT / "poe2_companion"
        missing_self: list[str] = []
        undef_names: list[str] = []

        def _collect_scope_defs(stmts: list[ast.stmt]) -> set[str]:
            names: set[str] = set()
            for n in stmts:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.add(n.name)
                elif isinstance(n, ast.Import):
                    for a in n.names:
                        names.add(a.asname or a.name.split(".")[0])
                elif isinstance(n, ast.ImportFrom):
                    for a in n.names:
                        if a.name != "*":
                            names.add(a.asname or a.name)
                elif isinstance(n, ast.Assign):
                    for t in n.targets:
                        for x in ast.walk(t):
                            if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                                names.add(x.id)
                elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                    names.add(n.target.id)
                elif isinstance(n, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
                    for field_name in ("body", "orelse", "finalbody", "handlers"):
                        sub = getattr(n, field_name, None)
                        if isinstance(sub, list):
                            for h in sub:
                                if isinstance(h, ast.ExceptHandler):
                                    if h.name:
                                        names.add(h.name)
                                    names |= _collect_scope_defs(h.body)
                                else:
                                    names |= _collect_scope_defs([h])
            return names

        def _walk_func(fname: str, fn: ast.FunctionDef | ast.AsyncFunctionDef, parent_defs: set[str]) -> None:
            local_defs = set(parent_defs)
            for a in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs:
                local_defs.add(a.arg)
            if fn.args.vararg:
                local_defs.add(fn.args.vararg.arg)
            if fn.args.kwarg:
                local_defs.add(fn.args.kwarg.arg)

            def _gather(node: ast.AST) -> None:
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        local_defs.add(child.name)
                        continue
                    if isinstance(child, ast.Import):
                        for a in child.names:
                            local_defs.add(a.asname or a.name.split(".")[0])
                    elif isinstance(child, ast.ImportFrom):
                        for a in child.names:
                            if a.name != "*":
                                local_defs.add(a.asname or a.name)
                    elif isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                        local_defs.add(child.id)
                    elif isinstance(child, ast.ExceptHandler) and child.name:
                        local_defs.add(child.name)
                    elif isinstance(child, (ast.Global, ast.Nonlocal)):
                        local_defs.update(child.names)
                    _gather(child)

            _gather(fn)

            def _check(node: ast.AST, comp_defs: set[str]) -> None:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    _walk_func(fname, node, local_defs | comp_defs)
                    return
                if isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            _walk_func(fname, item, local_defs | comp_defs)
                    return
                if isinstance(node, ast.Lambda):
                    ld = set(comp_defs)
                    for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                        ld.add(a.arg)
                    if node.args.vararg:
                        ld.add(node.args.vararg.arg)
                    if node.args.kwarg:
                        ld.add(node.args.kwarg.arg)
                    _check(node.body, ld)
                    return
                if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                    cd = set(comp_defs)
                    for gen in node.generators:
                        _check(gen.iter, cd)
                        for x in ast.walk(gen.target):
                            if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                                cd.add(x.id)
                        for cond in gen.ifs:
                            _check(cond, cd)
                    for fld in ("elt", "key", "value"):
                        sub = getattr(node, fld, None)
                        if sub is not None:
                            _check(sub, cd)
                    return
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    if node.id not in local_defs and node.id not in comp_defs:
                        undef_names.append(f"{fname}:{node.lineno} in {fn.name}(): {node.id!r}")
                    return
                for child in ast.iter_child_nodes(node):
                    if isinstance(node, (ast.AnnAssign, ast.arg)) and child is getattr(node, "annotation", None):
                        continue
                    _check(child, comp_defs)

            for stmt in fn.body:
                _check(stmt, set())

        dup_static: list[str] = []
        for p in sorted(pkg_dir.glob("*.py")):
            src = p.read_text(encoding="utf-8-sig")
            tree = ast.parse(src, filename=str(p))
            mod_defs = builtins_set | _collect_scope_defs(tree.body)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    _walk_func(p.name, node, mod_defs)
                elif isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            decs = [ast.unparse(d) for d in item.decorator_list]
                            sm_cnt = sum(1 for d in decs if d == "staticmethod" or d.endswith(".staticmethod"))
                            if sm_cnt > 1:
                                dup_static.append(f"{p.name}:{item.lineno} {node.name}.{item.name} ({sm_cnt}x @staticmethod)")
                            if not any(d in ("staticmethod", "classmethod") or d.endswith(".staticmethod") for d in decs):
                                args = [a.arg for a in item.args.args]
                                if not args or args[0] not in ("self", "cls"):
                                    missing_self.append(f"{p.name}:{item.lineno} {node.name}.{item.name}({', '.join(args)})")
                            _walk_func(p.name, item, mod_defs)

        self.assertEqual(missing_self, [], "Métodos de clase sin self/cls/@staticmethod:\n" + "\n".join(missing_self))
        self.assertEqual(dup_static, [], "Decoradores @staticmethod duplicados:\n" + "\n".join(dup_static))
        self.assertEqual(undef_names, [], "Posibles NameError detectados:\n" + "\n".join(undef_names))

    def test_v212_updater_local_staging_extraction_progress_throttle_and_log(self) -> None:
        import io
        import zipfile
        from unittest.mock import patch
        from poe2_companion.update_checker import UpdateCheckResult, download_and_prepare_update

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("PoE2Companion/PoE2Companion.exe", b"MZ" + b"\x00" * 1024)
            for i in range(30):
                zf.writestr(f"PoE2Companion/_internal/file_{i}.dat", b"X" * 4096)
        zip_bytes = buf.getvalue()

        class _ChunkedResp:
            def __init__(self, payload: bytes) -> None:
                self._bio = io.BytesIO(payload)
                self.headers = {"Content-Length": str(len(payload))}

            def read(self, n: int = -1) -> bytes:
                # Forzar chunks pequeños para comprobar el throttle
                return self._bio.read(min(n, 1024) if n > 0 else 1024)

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        events: list[tuple[int, str]] = []
        res = UpdateCheckResult(
            ok=True,
            current_version="2.1.1",
            latest_version="2.1.2",
            has_update=True,
            download_url="https://example.com/PoE2Companion-Windows.zip",
        )
        with tempfile.TemporaryDirectory() as td:
            inst_dir = Path(td) / "app"
            inst_dir.mkdir(parents=True, exist_ok=True)
            with patch("urllib.request.urlopen", return_value=_ChunkedResp(zip_bytes)):
                script_path, src_dir = download_and_prepare_update(
                    res,
                    install_dir=inst_dir,
                    progress_cb=lambda pct, msg: events.append((pct, msg)),
                    temp_root=None,
                )
            # 1) Staging dentro de install_dir / _update_staging
            self.assertIn("_update_staging", script_path.parts)
            self.assertTrue((src_dir / "PoE2Companion.exe").is_file())

            # 2) Progreso intermedio de extracción (85..98)
            extract_events = [(p, m) for p, m in events if "Extrayendo archivos (" in m]
            self.assertGreaterEqual(len(extract_events), 2)
            self.assertTrue(all(85 <= p <= 98 for p, _ in extract_events))
            self.assertEqual(events[-1][0], 100)

            # 3) Throttle en descarga: no más de 66 eventos entre 5 y 70
            dl_events = [p for p, m in events if m.startswith("Descargando...")]
            self.assertLessEqual(len(dl_events), 66)

            # 4) Log persistente en data/update.log
            log_path = inst_dir / "data" / "update.log"
            self.assertTrue(log_path.is_file())
            log_txt = log_path.read_text(encoding="utf-8")
            self.assertIn("Iniciando actualización a v2.1.2", log_txt)
            self.assertIn("Extracción completada OK", log_txt)
            self.assertIn("Extraído OK: PoE2Companion/PoE2Companion.exe", log_txt)

            # 5) robocopy excluye data y _update_staging
            ps_txt = script_path.read_text(encoding="utf-8")
            self.assertIn("/XD data _update_staging", ps_txt)

    def test_v213_ensure_data_dir_repairs_missing_tree_sprites_and_corrupt_tree_json(self) -> None:
        import json
        import sys
        import tempfile
        from unittest.mock import patch
        import poe2_companion.storage as st

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data_dir = base / "data"
            meipass = base / "meipass"
            seed_dir = meipass / "seed_data"
            (seed_dir / "assets" / "tree").mkdir(parents=True)
            # Simular carpeta data/assets ya existente (sin tree/) y JSON corrupto
            (data_dir / "assets" / "icons").mkdir(parents=True)
            (data_dir / "poe2_tree_1_0_v3.json").write_text("{corrupt", encoding="utf-8")

            valid_tree_payload = {
                "version": "1_0_v3",
                "nodes": {str(i): {"id": i, "name": f"N{i}"} for i in range(10)},
                "sprites": {"skills": {"k": [0, 0, 10, 10]}},
                "pad": "x" * 110_000,
            }
            (seed_dir / "poe2_tree_1_0_v3.json").write_text(
                json.dumps(valid_tree_payload), encoding="utf-8"
            )
            fake_webp = b"RIFF" + b"\x00" * 512
            (seed_dir / "assets" / "tree" / "skills.webp").write_bytes(fake_webp)
            (seed_dir / "assets" / "tree" / "frame.webp").write_bytes(fake_webp)
            # Archivo existente truncado también debe repararse
            (data_dir / "assets" / "tree").mkdir(parents=True, exist_ok=True)
            (data_dir / "assets" / "tree" / "frame.webp").write_bytes(b"bad")

            with (
                patch.object(st, "DATA_DIR", data_dir),
                patch.object(st, "_DATA_DIR_READY", False),
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "_MEIPASS", str(meipass), create=True),
            ):
                st.ensure_data_dir()

            self.assertTrue(st._is_valid_tree_json(data_dir / "poe2_tree_1_0_v3.json"))
            self.assertEqual((data_dir / "assets" / "tree" / "skills.webp").read_bytes(), fake_webp)
            self.assertEqual((data_dir / "assets" / "tree" / "frame.webp").read_bytes(), fake_webp)

    def test_v213_compute_next_steps_path_follows_explicit_build_route(self) -> None:
        from poe2_companion.tree_data import PassiveNode, PassiveTreeGraph, _SimpleGraph

        tg = PassiveTreeGraph()
        tg.loaded = True
        tg.graph = _SimpleGraph()
        # Grafo en diamante: start(1) -> atajo(99) -> fin(4) (longitud 2)
        # vs ruta explícita de la build: start(1) -> 2 -> 3 -> fin(4) (longitud 3)
        for nid in (1, 2, 3, 4, 99):
            tg.nodes[nid] = PassiveNode(node_id=nid, string_id=f"n{nid}", name=f"N{nid}", x=float(nid), y=0.0)
            tg.graph.add_node(nid)
        for u, v in ((1, 2), (2, 3), (3, 4), (1, 99), (99, 4)):
            tg.graph.add_edge(u, v)
        tg.class_start_nodes["shadow"] = 1

        steps = tg.compute_next_steps_path(
            allocated_ids={1},
            target_ids=[2, 3, 4],
            class_name="Shadow",
        )
        self.assertEqual(steps, [2, 3, 4])
        self.assertNotIn(99, steps)

        # Fallback: si target está desconectado de frontier (falta nodo intermedio 2), conecta igual
        steps_fb = tg.compute_next_steps_path(
            allocated_ids={1},
            target_ids=[4],
            class_name="Shadow",
        )
        self.assertEqual(steps_fb, [99, 4])

    def test_v213_crafting_hover_no_active_omens_crash_and_paperdoll_forge_callable(self) -> None:
        import inspect
        from PySide6.QtWidgets import QApplication
        from poe2_companion.ui_crafting_tab import CraftingSimulatorWidget
        from poe2_companion.ui_main import MainWindow

        _app = QApplication.instance() or QApplication([])
        # MainWindow._open_forge_from_paperdoll debe ser un método normal (no staticmethod)
        raw_desc = MainWindow.__dict__["_open_forge_from_paperdoll"]
        self.assertFalse(isinstance(raw_desc, staticmethod))
        self.assertIn("self", inspect.signature(MainWindow._open_forge_from_paperdoll).parameters)

        w = CraftingSimulatorWidget(
            get_active_build=lambda: None,
            get_active_char=lambda: None,
            icon_mgr=None,
        )
        try:
            w._on_material_hovered("chaos")
            w._on_material_hovered("omen_whittling")
            w._on_material_unhovered()
            w._on_material_clicked("omen_whittling")
            w._on_material_hovered("chaos")
            w._on_material_unhovered()
        finally:
            w.close()
            w.deleteLater()

    def test_v213_unique_hunting_guide_analysis_and_ui(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion.uniques_db import build_unique_hunting_guide, get_unique_db
        from poe2_companion.ui_crafting_tab import CraftingSimulatorWidget

        _app = QApplication.instance() or QApplication([])
        udb = get_unique_db()

        # 1) Boss-only (Sine Aequo — The Arbiter of Ash)
        g_boss = build_unique_hunting_guide("Sine Aequo", db=udb)
        self.assertTrue(g_boss["found"])
        self.assertTrue(g_boss["boss_exclusive"])
        self.assertFalse(g_boss["chanceable"])
        self.assertEqual(g_boss["chance_status"], "no")
        self.assertIsNotNone(g_boss["boss_howto"])
        self.assertGreaterEqual(len(g_boss["boss_howto"]["steps"]), 3)

        # 2) Frasco no chanceable (Lavianga's Spirits)
        g_flask = build_unique_hunting_guide("Lavianga's Spirits", db=udb)
        self.assertTrue(g_flask["found"])
        self.assertFalse(g_flask["chanceable"])
        self.assertEqual(g_flask["chance_status"], "no")

        # 3) T0 Chase con base compartida (Mageblood -> Utility Belt)
        g_mb = build_unique_hunting_guide("Mageblood", db=udb)
        self.assertTrue(g_mb["found"])
        self.assertTrue(g_mb["chanceable"])
        self.assertTrue(g_mb["rarity_tier"].startswith("T0"))
        self.assertEqual(g_mb["chance_status"], "warn")
        self.assertGreaterEqual(len(g_mb["shared_base_uniques"]), 1)

        # 4) Global único exclusivo de su base (Belmund's Bane -> Winged Dagger)
        g_bb = build_unique_hunting_guide("Belmund's Bane", db=udb)
        self.assertTrue(g_bb["found"])
        self.assertTrue(g_bb["chanceable"])
        self.assertEqual(g_bb["base_type"], "Winged Dagger")
        self.assertEqual(g_bb["chance_status"], "ok")

        # 5) UI en offscreen Qt (widget movido a Mercado -> 🎯 Guía de Únicos)
        from poe2_companion.ui_unique_guide import UniqueHuntingGuideWidget
        w = UniqueHuntingGuideWidget(
            get_active_build=lambda: None,
            get_active_char=lambda: None,
            icon_mgr=None,
        )
        try:
            w.open_unique_hunting_guide("Belmund's Bane")
            self.assertEqual(w._current_hunt_unique_name, "Belmund's Bane")
            w.open_unique_hunting_guide("Sine Aequo")
            self.assertEqual(w._current_hunt_unique_name, "Sine Aequo")
        finally:
            w.close()
            w.deleteLater()

    def test_v214_ui_overlay_verdict_and_toast_reset(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion.item_evaluator import DetailedItem, ItemEvaluationReport, SlotUpgradeComparison
        from poe2_companion.ui_overlay import PriceCheckToastPopup, classify_f9_verdict

        _app = QApplication.instance() or QApplication([])
        it = DetailedItem(item_class="Boots", trade_category="armour.boots", rarity="Rare", name="B", base_type="Sandals")
        comp = SlotUpgradeComparison(
            slot_key="boots", slot_label="Botas", replaced_name="Old",
            old_score=10.0, new_score=40.0, pct_improvement=300.0, is_upgrade=True,
        )
        rep = ItemEvaluationReport(item=it, active_fit=None, best_alt_fit=None, market_worthy=False, market_reason="", slot_comparison=comp)
        label, _fg, _bg = classify_f9_verdict(None, rep)
        self.assertIn("MEJORA", label)

        pop = PriceCheckToastPopup(on_add_to_session=lambda *_: None)
        try:
            pop._last_session_ex = 50.0
            pop.btn_add_session.setEnabled(True)
            pop.btn_add_session.setText("💰 +50 Ex")
            pop.sparkline_widget.set_points([1.0, 2.0, 3.0])
            pop.show_message("Error de prueba")
            self.assertFalse(pop.btn_add_session.isEnabled())
            self.assertEqual(pop._last_session_ex, 0.0)
            self.assertEqual(pop.btn_add_session.text(), "💰 +Sesión")
        finally:
            pop.close()
            pop.deleteLater()

    def test_v214_tree_no_foreign_starts_no_prose_small_nodes_and_phase_res_penalty(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState
        from poe2_companion.phase_progress import compute_phase_progress
        from poe2_companion.tree_data import PassiveTreeGraph

        tg = PassiveTreeGraph()
        tg.ensure_loaded()
        m_ids, _a_ids = tg.extract_target_nodes_from_stage(
            [
                "Nodos Árbol IDs [Level 40]: 44683",
                "Defensa temprana: Nodos híbridos de Armour / Energy Shield o Evasion + Life",
            ],
            anchor_ids=set(),
            ascendancy="Assassin",
        )
        # No debe incluir 40 (del encabezado), 44683 (classes_start) ni nodos pequeños de prosa (Armour/Life/Evasion/ES)
        self.assertNotIn(40, m_ids)
        self.assertNotIn(44683, m_ids)
        for nid in m_ids:
            nd = tg.nodes[nid]
            self.assertTrue(nd.is_notable or nd.is_keystone, f"Nodo pequeño falso extraído: {nid} {nd.name}")

        # Resistencias en nivel 75 deben aplicar -60% penalización de campaña
        ch = CharacterState(
            name="TestRes",
            level=75,
            equipped_items={"helmet": {"score": 50.0, "stats": {"fire_res": 75, "cold_res": 75, "lightning_res": 75}}},
        )
        b = BuildGuide(id="b1", title="T", class_name="Shadow", ascendancy="Assassin", stages=[BuildStage(id="s1", name="Endgame", min_level=65, max_level=100)])
        rep = compute_phase_progress(ch, b, b.stages[0], tree_graph=tg)
        self.assertEqual(rep.res_totals["fire_res"], 15)
        self.assertLess(rep.res_pct, 100)

    def test_v214_crafting_uniques_evaluator_filter_logs_and_updater(self) -> None:
        import json
        import tempfile
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from poe2_companion.crafting_engine import generate_build_crafting_plan, parse_item_for_perfect_craft
        from poe2_companion.economy_cache import parse_poe_ninja_exchange_payload
        from poe2_companion.ingame_tools import VENDOR_FILTERS, analyze_clipboard_waystone, _drop_pct_regex
        from poe2_companion.item_evaluator import compute_character_global_stats, parse_detailed_clipboard_item
        from poe2_companion.log_watcher import parse_log_line
        from poe2_companion.loot_filter_gen import FilterConfig, generate_poe2_loot_filter, validate_poe2_filter_text
        from poe2_companion.mobalytics_importer import fetch_pobbin_code, infer_level_range_from_label, looks_like_pobbin_url
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState
        from poe2_companion.session_tracker import _estimate_price_exalted, is_town_or_hideout
        import poe2_companion.storage as st
        from poe2_companion.ui_crafting_tab import CraftingSimulatorWidget
        from poe2_companion.uniques_db import UniqueItemInfo, get_unique_db
        from poe2_companion.update_checker import parse_semver

        # 1) Crafting: damage_types_override, fallback melee, parse_item +(40-50) e (implicit)
        generic_b = BuildGuide(id="g", title="Monk Invoker", class_name="Monk", ascendancy="Invoker", stages=[BuildStage(id="s", name="Map", min_level=65, max_level=100)])
        pl = generate_build_crafting_plan(generic_b, "weapon", damage_types_override={"cold": 1.0})
        self.assertEqual(pl.recommended_base_id, "gothic_dagger")
        self.assertNotIn("spell_dmg", pl.target_mod_groups)

        parsed_m = parse_item_for_perfect_craft(
            "Solar Amulet\n+(40-50) to Spirit\n+(2-3) to Level of all Spell Skills\n+28% to Fire Resistance (implicit)\n+35% to Cold Resistance"
        )
        self.assertIn("spirit_amu", parsed_m.desired_mod_groups)
        self.assertNotIn("res_fire", parsed_m.desired_mod_groups)
        self.assertIn("res_cold", parsed_m.desired_mod_groups)

        _app = QApplication.instance() or QApplication([])
        cw = CraftingSimulatorWidget(get_active_build=lambda: generic_b, get_active_char=lambda: None, icon_mgr=None)
        try:
            cw._preload_perfect_mods_from_build()
            cw._rebuild_perfect_plan_preview()
            cw._practice_perfect_plan_in_simulator()
            self.assertEqual(cw._guided_recipe_id, "__custom_build__")
            self.assertTrue(len(cw._current_guided_steps()) >= 1)
        finally:
            cw.close()
            cw.deleteLater()

        # 2) Uniques DB: apostrofe curvo, singular/plural, bases no chanceables y Original Sin
        udb = get_unique_db()
        self.assertIsNotNone(udb.lookup("Lavianga’s Spirit"))
        self.assertIsNotNone(udb.lookup("Lavianga's Spirit"))
        self.assertIsNotNone(udb.lookup("Belmund’s Bane"))
        tabula = udb.lookup("Tabula Rasa")
        if tabula is not None:
            self.assertFalse(tabula.chanceable)
        orig_sin = udb.lookup("Original Sin")
        if orig_sin is not None:
            self.assertTrue(orig_sin.boss_exclusive)
            self.assertFalse(orig_sin.chanceable)

        # 3) Evaluador: Minion Skills, Tower Shields, Spirit/ES sin doble conteo, Talismanes Charm
        min_wand = parse_detailed_clipboard_item(
            "Item Class: Wands\nRarity: Rare\nBone Wand\nWithered Wand\n--------\n+4 to Level of all Minion Skills\n"
        )
        assert min_wand is not None
        self.assertEqual(min_wand.stats_extracted.get("minion_gem_levels"), 4.0)

        t_shield = parse_detailed_clipboard_item(
            "Item Class: Tower Shields\nRarity: Rare\nIron Wall\nBarricade Tower Shield\n--------\nArmour: 420\n"
        )
        assert t_shield is not None
        self.assertEqual(t_shield.trade_category, "armour.shield")
        self.assertEqual(t_shield.armour, 420)

        sp_sceptre = parse_detailed_clipboard_item(
            "Item Class: Sceptres\nRarity: Rare\nSoul Rod\nRattling Sceptre\n--------\nSpirit: 140 (augmented)\n--------\n+40 to Spirit\n"
        )
        assert sp_sceptre is not None
        self.assertEqual(sp_sceptre.stats_extracted.get("spirit"), 140.0)

        es_char = CharacterState(name="ES", equipped_items={"helmet": {"energy_shield": 350, "stats": {"es_flat": 50.0}}})
        self.assertEqual(compute_character_global_stats(es_char)["es"], 350.0)

        # 4) Loot filter syntax válido en PoE 2
        ftxt = generate_poe2_loot_filter(build=None, config=FilterConfig())
        ok_f, warns_f, _cnt_f = validate_poe2_filter_text(ftxt)
        self.assertTrue(ok_f, f"Filtro inválido: {warns_f}")
        self.assertNotIn("Rarity Magic Rare", ftxt)
        self.assertNotIn("Rarity Normal Magic Rare", ftxt)
        self.assertNotIn("Uncut Skill Gem (Level 20)", ftxt)
        ok_bad, warns_bad, _ = validate_poe2_filter_text("Show\nRarity Magic Rare\n")
        self.assertFalse(ok_bad)
        self.assertTrue(any("Rarity" in w for w in warns_bad))

        # 5) Log watcher: [SCENE], [LOADING SCREEN] y susurro @Desde en inglés
        ev_scene = parse_log_line("2026/12/26 12:00:00 123 [INFO Client 1] [SCENE] Set Source [Act 2]")
        self.assertIsNotNone(ev_scene)
        ev_load = parse_log_line("2026/12/26 12:00:00 123 [INFO Client 1] [LOADING SCREEN] (Clearfell) Duration = 1.2")
        self.assertIsNotNone(ev_load)
        ev_wh = parse_log_line(
            '2026/12/26 12:00:00 123 [INFO Client 1] @Desde Buyer: Hi, I would like to buy your Mageblood listed for 50 divine in Standard (stash tab "Sell"; position: left 1, top 2)'
        )
        self.assertIsNotNone(ev_wh)
        assert ev_wh is not None
        self.assertEqual(ev_wh.kind, "trade_whisper")

        # 6) Ingame tools regex, economy cache, session tracker, semver, pobbin y storage .bak recovery
        import re as _re
        ms_pat = dict((k, p) for k, _l, p in VENDOR_FILTERS)["ms_25"]
        self.assertIsNotNone(_re.search(ms_pat, "25% increased Movement Speed", _re.I))
        self.assertIsNotNone(_re.search(_drop_pct_regex(100), "Waystone Drop Chance: +120%", _re.I))
        ws_rep = analyze_clipboard_waystone("Item Class: Waystones\nRarity: Rare\nX\nWaystone (Tier 15)\n--------\nWaystone Tier: 15\nWaystone Drop Chance: +120% (augmented)\n")
        self.assertEqual(ws_rep.waystone_drop_pct, 120)

        empty_rates, empty_quotes = parse_poe_ninja_exchange_payload({"core": {"rates": {}, "items": []}, "lines": []}, "Currency")
        self.assertEqual(empty_rates, {})
        self.assertEqual(empty_quotes, {})

        self.assertFalse(is_town_or_hideout("Ciudadela de hierro"))
        self.assertGreater(_estimate_price_exalted("4 orbe real"), 0.0)
        self.assertEqual(_estimate_price_exalted("3 exa"), 3.0)
        self.assertLess(parse_semver("v2.1-rc1"), parse_semver("2.1.1"))
        self.assertTrue(looks_like_pobbin_url("https://pobb.in/u/User/AbCdEf12"))
        self.assertEqual(infer_level_range_from_label("Act 2 - Act 4")[:2], (16, 58))

        with tempfile.TemporaryDirectory() as td:
            sf = Path(td) / "settings.json"
            bak = Path(td) / "settings.json.bak"
            sf.write_text("{corrupt", encoding="utf-8")
            bak.write_text(json.dumps({"selected_league": "TestLeagueBak", "perf_opacity_migrated_v1": True}), encoding="utf-8")
            with patch.object(st, "SETTINGS_FILE", sf):
                loaded_s = st.load_settings()
            self.assertEqual(loaded_s["selected_league"], "TestLeagueBak")
            self.assertIn("TestLeagueBak", bak.read_text(encoding="utf-8"))

    def test_v215_market_price_shows_real_listing_currency_without_exalted_decimals(self) -> None:
        from unittest.mock import patch
        from poe2_companion.economy_cache import InstantPriceQuote, Poe2EconomyCache
        from poe2_companion.trade_api import (
            Poe2TradeClient,
            SpecialMarketItem,
            TradeListing,
            TradeSearchResult,
            _analyze_prices_with_fixer_detection,
        )

        rates = {"divine": 100.0, "chaos": 10.0, "exalted": 1.0}
        # 1) Listados mayormente en Chaos -> mostrar en Chaos (NO Exalted con coma)
        chaos_listings = [
            TradeListing("X", "Base", amt, "chaos", "~price", 70, False, False, "a", "1m", equiv_exalted=amt * 10.0)
            for amt in (3, 3, 4, 4)
        ]
        min_l, med_l, _w = _analyze_prices_with_fixer_detection(chaos_listings, rates)
        self.assertEqual(min_l, "3 Chaos")
        self.assertIn("Chaos", med_l)
        self.assertNotIn("Exalted", med_l)
        self.assertNotIn(".", med_l)

        # 2) Listados mayormente en Exalted -> entero limpio sin decimales
        ex_listings = [
            TradeListing("Y", "Base", amt, "exalted", "~price", 70, False, False, "b", "1m", equiv_exalted=float(amt))
            for amt in (10, 10, 12)
        ]
        _min_e, med_e, _we = _analyze_prices_with_fixer_detection(ex_listings, rates)
        self.assertEqual(med_e, "~10 Exalted")

        # 3) allow_instant_cache=False consulta Trade2 en vivo y adjunta sparkline de poe.ninja si existe
        ec = Poe2EconomyCache(ttl_sec=600.0)
        ec.store_quotes(
            "LiveLg",
            rates,
            {"orb of annulment": InstantPriceQuote("Orb of Annulment", "Currency", 50.0, 0.5, sparkline_points=[1.0, 2.0, 3.0])},
            now_ts=9_999_999_999.0,
        )
        client = Poe2TradeClient()
        client.economy_cache = ec
        live_res = TradeSearchResult(
            item_query="Orb of Annulment", league="LiveLg", query_id="q1", total_found=10,
            trade_url="https://example.test", min_price_label="3 Chaos", median_price_label="~3 Chaos",
        )
        with patch.object(client, "_run_search_and_fetch", return_value=live_res) as mock_live:
            out = client.search_special_item_market(
                SpecialMarketItem(kind="currency_or_misc", name="", base_type="Orb of Annulment"),
                league="LiveLg",
                allow_instant_cache=False,
            )
            mock_live.assert_called_once()
        self.assertEqual(out.min_price_label, "3 Chaos")
        self.assertEqual(out.median_price_label, "~3 Chaos")
        self.assertEqual(out.sparkline_points, [1.0, 2.0, 3.0])

    def test_v216_popup_close_x_saved_positions_and_f9_ocr_suppression(self) -> None:
        import time
        from types import SimpleNamespace
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from poe2_companion.item_evaluator import DetailedItem
        from poe2_companion.ui_ingame_widgets import WaystoneAlertPopup
        from poe2_companion.ui_main import MainWindow
        from poe2_companion.ui_overlay import PriceCheckToastPopup, TradeWhisperPopup, UpgradeAlertPopup

        _app = QApplication.instance() or QApplication([])
        saved_coords: list[tuple[str, int, int]] = []

        up = UpgradeAlertPopup(
            on_confirm_equip=lambda *_: None,
            on_ignore_item=lambda *_: None,
            on_position_changed=lambda x, y: saved_coords.append(("up", x, y)),
        )
        pt = PriceCheckToastPopup(
            on_position_changed=lambda x, y: saved_coords.append(("pt", x, y)),
        )
        tw = TradeWhisperPopup(
            on_position_changed=lambda x, y: saved_coords.append(("tw", x, y)),
        )
        ws = WaystoneAlertPopup(
            on_position_changed=lambda x, y: saved_coords.append(("ws", x, y)),
        )
        try:
            # 1) Botón de cerrar/ignorar es solo '✕'
            self.assertEqual(up.btn_ignore.text(), "✕")
            self.assertNotIn("Ignorar", up.btn_ignore.text())

            # 2) Memoria de posición respetada al mostrar
            from poe2_companion.item_evaluator import SlotUpgradeComparison
            it = DetailedItem(item_class="Boots", trade_category="armour.boots", rarity="Rare", name="Test Boots", base_type="Sandals")
            comp = SlotUpgradeComparison(
                slot_key="boots", slot_label="Botas", replaced_name="Old",
                old_score=10.0, new_score=50.0, pct_improvement=400.0, is_upgrade=True,
            )
            up.set_saved_position((120, 140))
            up.show_comparison(it, comp)
            self.assertEqual((up.x(), up.y()), (120, 140))

            pt.set_saved_position((160, 180))
            pt.show_message("Prueba")
            self.assertEqual((pt.x(), pt.y()), (160, 180))

            tw.set_saved_position((200, 220))
            tw.add_whisper({"buyer": "B", "item": "I", "price": "1 ex"})
            self.assertEqual((tw.x(), tw.y()), (200, 220))

            ws.set_saved_position((240, 260))
            self.assertEqual(ws._saved_pos, (240, 260))

            # 3) _on_passive_ocr_tooltip_lines se ignora durante F9 cooldown o con toast visible
            fake = SimpleNamespace(
                _shutting_down=False,
                _hover_capture_busy=False,
                _equip_scan_mode=False,
                settings={"inventory_scan_mode": False},
                price_toast_popup=pt,
                _last_f9_ts=time.monotonic(),
                _ignored_item_fps=set(),
                _last_auto_clip_fp="",
            )
            with patch("poe2_companion.ui_main.parse_ocr_tooltip_item") as mock_parse:
                MainWindow._on_passive_ocr_tooltip_lines(fake, ["line1", "line2"])  # type: ignore[arg-type]
                mock_parse.assert_not_called()
        finally:
            for w in (up, pt, tw, ws):
                w.close()
                w.deleteLater()

    def test_v220_bugs_compare_two_items_and_client_txt_cleanup(self) -> None:
        import tempfile
        import urllib.error
        from types import SimpleNamespace
        from unittest.mock import patch
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication
        from poe2_companion.item_evaluator import compare_two_items_for_build, parse_detailed_clipboard_item
        from poe2_companion.log_watcher import get_client_txt_size_mb, trim_client_txt_safely
        from poe2_companion.models import BuildGuide, BuildStage
        from poe2_companion.ui_ingame_widgets import WaystoneAlertPopup
        from poe2_companion.ui_overlay import PriceCheckToastPopup, UpgradeAlertPopup
        from poe2_companion.update_checker import check_for_updates

        # 1) GitHub 403 API fallback -> redirección web /releases/latest
        class _FakeRedirectResp:
            def geturl(self) -> str:
                return "https://github.com/Llomla/poe2-companion/releases/tag/v2.2.0"

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

        def _fake_urlopen(req, timeout=8.0):
            url = getattr(req, "full_url", str(req))
            if "api.github.com" in url:
                raise urllib.error.HTTPError(url, 403, "rate limit exceeded", hdrs=None, fp=None)  # type: ignore[arg-type]
            return _FakeRedirectResp()

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            res_fb = check_for_updates("Llomla/poe2-companion", "2.1.6")
        self.assertTrue(res_fb.ok)
        self.assertTrue(res_fb.has_update)
        self.assertEqual(res_fb.latest_version, "2.2.0")
        self.assertIn("/v2.2.0/PoE2Companion-Windows.zip", res_fb.download_url)
        self.assertIn("/v2.2.0/SHA256SUMS.txt", res_fb.checksum_url)

        # 2) Comparador entre 2 ítems no equipados + toggle en UpgradeAlertPopup + pausa hover
        _app = QApplication.instance() or QApplication([])
        b = BuildGuide(
            id="b1", title="Phys Dagger", class_name="Shadow", ascendancy="Assassin",
            stages=[BuildStage(id="s1", name="Map", min_level=65, max_level=100)],
        )
        d1 = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nWeak Blade\nGothic Dagger\n--------\nPhysical Damage: 40-80\nAttacks per Second: 1.50\n"
        )
        d2 = parse_detailed_clipboard_item(
            "Item Class: Daggers\nRarity: Rare\nStrong Blade\nGothic Dagger\n--------\nPhysical Damage: 85-150\nAttacks per Second: 1.70\n--------\n+25% to Critical Damage Bonus\n"
        )
        assert d1 is not None and d2 is not None
        vs_prev = compare_two_items_for_build(d1, d2, b, char_level=80)
        self.assertIsNotNone(vs_prev)
        assert vs_prev is not None
        self.assertIn("F9 anterior:", vs_prev.replaced_name)
        self.assertTrue(vs_prev.is_upgrade)

        up = UpgradeAlertPopup(on_confirm_equip=lambda *_: None, on_ignore_item=lambda *_: None)
        pt = PriceCheckToastPopup()
        ws = WaystoneAlertPopup()
        try:
            up.show_comparison(d2, vs_prev, vs_prev_comp=vs_prev)
            self.assertFalse(up.btn_compare_prev.isHidden())
            self.assertTrue(up.toggle_compare_previous())
            self.assertIn("Mi Equipo", up.btn_compare_prev.text())
            self.assertFalse(up.toggle_compare_previous())
            self.assertIn("F9 anterior", up.btn_compare_prev.text())

            # Pausa auto-hide en hover
            from PySide6.QtCore import QPointF
            from PySide6.QtGui import QEnterEvent
            ev_in = QEnterEvent(QPointF(1.0, 1.0), QPointF(1.0, 1.0), QPointF(1.0, 1.0))
            ev_out = QEvent(QEvent.Type.Leave)
            up.enterEvent(ev_in)
            self.assertFalse(up._auto_hide_timer.isActive())
            up.leaveEvent(ev_out)
            self.assertTrue(up._auto_hide_timer.isActive())

            pt.show_message("Hover test")
            pt.enterEvent(ev_in)
            self.assertFalse(pt._auto_hide_timer.isActive())
            pt.leaveEvent(ev_out)
            self.assertTrue(pt._auto_hide_timer.isActive())

            ws.show()
            ws._hide_timer.start(15_000)
            ws.enterEvent(ev_in)
            self.assertFalse(ws._hide_timer.isActive())
            ws.leaveEvent(ev_out)
            self.assertTrue(ws._hide_timer.isActive())
        finally:
            for w in (up, pt, ws):
                w.close()
                w.deleteLater()

        # 3) trim_client_txt_safely recorta sin partir líneas
        with tempfile.TemporaryDirectory() as td:
            log_p = Path(td) / "Client.txt"
            line_sample = "2026/12/26 12:00:00 123 [INFO Client 1] Line index {i:06d}\n"
            with log_p.open("w", encoding="utf-8") as fh:
                for i in range(6000):  # ~340 KB
                    fh.write(line_sample.format(i=i))
            self.assertGreater(get_client_txt_size_mb(str(log_p)), 0.25)
            res_t = trim_client_txt_safely(str(log_p), keep_tail_mb=0.064)
            self.assertTrue(res_t["ok"])
            self.assertFalse(res_t["skipped"])
            self.assertLess(res_t["after_mb"], res_t["before_mb"])
            trimmed_lines = log_p.read_text(encoding="utf-8").splitlines()
            self.assertTrue(trimmed_lines[0].startswith("2026/12/26 12:00:00"))
            self.assertTrue(trimmed_lines[-1].endswith("005999"))

    def test_v221_trade_whisper_popup_hover_click_and_ast_integrity(self) -> None:
        import ast
        from unittest.mock import patch
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QEnterEvent
        from PySide6.QtWidgets import QApplication
        from poe2_companion.ui_overlay import TradeWhisperPopup

        # 1) Regresión TradeWhisperPopup: hover enter/leave + clic en respuestas rápidas sin crash
        _app = QApplication.instance() or QApplication([])
        feedback: list[str] = []
        sent_cmds: list[str] = []
        tw = TradeWhisperPopup(on_copy_feedback=feedback.append)
        try:
            tw.add_whisper({"buyer": "BuyerTest", "item": "Gothic Dagger", "price": "10 ex", "tab": "Sell"})
            self.assertTrue(tw.isVisible())
            ev_in = QEnterEvent(QPointF(1.0, 1.0), QPointF(1.0, 1.0), QPointF(1.0, 1.0))
            ev_out = QEvent(QEvent.Type.Leave)
            tw.enterEvent(ev_in)
            tw.leaveEvent(ev_out)
            with patch("poe2_companion.hotkeys.send_poe2_chat_command", side_effect=lambda txt: (sent_cmds.append(txt), True)[1]):
                tw.btn_wait.click()
                tw.btn_invite.click()
                tw.btn_ty.click()
            self.assertIn("@BuyerTest 1 min, finishing map!", sent_cmds)
            self.assertIn("/invite BuyerTest", sent_cmds)
            self.assertIn("@BuyerTest ty gl!", sent_cmds)
            tw.btn_done.click()
            self.assertFalse(tw.isVisible())
        finally:
            tw.close()
            tw.deleteLater()

        # 2) Chequeo AST permanente: sin métodos duplicados en ninguna clase ni self._attr sin asignar en clases no-Mixin
        dup_methods: list[str] = []
        unassigned_priv: list[str] = []
        pkg_dir = ROOT / "poe2_companion"
        for py_file in sorted(pkg_dir.glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8-sig"), filename=str(py_file))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                seen: dict[str, int] = {}
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        decs = [ast.unparse(d) for d in item.decorator_list]
                        if any(
                            d.endswith(".setter")
                            or d.endswith(".deleter")
                            or d == "overload"
                            or d.endswith(".overload")
                            for d in decs
                        ):
                            continue
                        if item.name in seen:
                            dup_methods.append(f"{py_file.name}:{node.name}.{item.name} ({seen[item.name]}, {item.lineno})")
                        seen[item.name] = item.lineno

                if "Mixin" in node.name or node.name == "MainWindow":
                    continue
                assigned: set[str] = set()
                for b in node.body:
                    if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        assigned.add(b.name)
                    elif isinstance(b, ast.Assign):
                        for t in b.targets:
                            if isinstance(t, ast.Name):
                                assigned.add(t.id)
                    elif isinstance(b, ast.AnnAssign) and isinstance(b.target, ast.Name):
                        assigned.add(b.target.id)
                for item in ast.walk(node):
                    if isinstance(item, ast.Assign):
                        for t in item.targets:
                            if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                                assigned.add(t.attr)
                    elif isinstance(item, ast.AnnAssign):
                        t = item.target
                        if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                            assigned.add(t.attr)
                for item in ast.walk(node):
                    if (
                        isinstance(item, ast.Attribute)
                        and isinstance(item.value, ast.Name)
                        and item.value.id == "self"
                        and isinstance(item.ctx, ast.Load)
                        and item.attr.startswith("_")
                        and not item.attr.startswith("__")
                        and item.attr not in assigned
                    ):
                        unassigned_priv.append(f"{py_file.name}:{node.name}.{item.attr}:{item.lineno}")

        self.assertEqual(dup_methods, [], f"Métodos duplicados en clase: {dup_methods}")
        self.assertEqual(unassigned_priv, [], f"Atributos privados self._attr sin asignar: {unassigned_priv}")

    def test_v230_market_item_autocomplete_and_watchlist_currencies(self) -> None:
        from types import SimpleNamespace
        from poe2_companion.ui_market_tab import (
            MarketTabMixin,
            _norm_item_lookup_key,
            evaluate_watchlist_budget_hit,
            format_watchlist_budget_short,
            parse_watchlist_budget,
        )

        # 1) Retrocompatibilidad y formato de presupuesto Watchlist
        self.assertEqual(parse_watchlist_budget(50), (50.0, "exalted"))
        self.assertEqual(parse_watchlist_budget(0), (0.0, "exalted"))
        self.assertEqual(parse_watchlist_budget(None), (0.0, "exalted"))
        self.assertEqual(parse_watchlist_budget({"amount": 20, "currency": "chaos"}), (20.0, "chaos"))
        self.assertEqual(parse_watchlist_budget({"amount": 2.5, "currency": "div"}), (2.5, "divine"))
        self.assertEqual(format_watchlist_budget_short(20, "chaos"), "20Ch")
        self.assertEqual(format_watchlist_budget_short(50, "exalted"), "50Ex")
        self.assertEqual(format_watchlist_budget_short(2, "divine"), "2Div")
        self.assertEqual(format_watchlist_budget_short(1.5, "divine"), "1.5Div")

        # 2) Comparación de tope en misma moneda y cruzada con tasas en vivo
        rates = {"divine": 120.0, "chaos": 2.0, "exalted": 1.0}
        self.assertTrue(evaluate_watchlist_budget_hit("18 Chaos", 20, "chaos", rates=rates))
        self.assertFalse(evaluate_watchlist_budget_hit("25 Chaos", 20, "chaos", rates=rates))
        self.assertTrue(evaluate_watchlist_budget_hit("~1 Divine", 150, "exalted", rates=rates))
        self.assertFalse(evaluate_watchlist_budget_hit("2 Divine", 150, "exalted", rates=rates))
        self.assertFalse(evaluate_watchlist_budget_hit("10 Chaos", 15, "exalted", rates=rates))
        self.assertTrue(evaluate_watchlist_budget_hit("10 Chaos", 20, "exalted", rates=rates))
        self.assertFalse(evaluate_watchlist_budget_hit("0 ofertas", 100, "divine", rates=rates))
        self.assertFalse(evaluate_watchlist_budget_hit("Error", 100, "divine", rates=rates))

        # 3) Normalización y resolución de nombres de únicos (con/sin apóstrofe, prefijo unique:, base)
        dummy = SimpleNamespace(
            _unique_display_to_name={
                "Belmund's Bane — Winged Dagger": "Belmund's Bane",
                "belmund's bane — winged dagger": "Belmund's Bane",
            },
            _unique_norm_to_name={
                _norm_item_lookup_key("Belmund's Bane"): "Belmund's Bane",
            },
        )
        self.assertEqual(MarketTabMixin._resolve_known_unique_name(dummy, "Belmund's Bane — Winged Dagger"), "Belmund's Bane")
        self.assertEqual(MarketTabMixin._resolve_known_unique_name(dummy, "unique:belmunds bane"), "Belmund's Bane")
        self.assertEqual(MarketTabMixin._resolve_known_unique_name(dummy, "Belmunds Bane"), "Belmund's Bane")
        self.assertTrue(MarketTabMixin._resolve_known_unique_name(dummy, "mageblood").lower().startswith("mageblood"))

        # 4) Verificación de UI wiring en ui_market_tab.py
        src = (ROOT / "poe2_companion" / "ui_market_tab.py").read_text(encoding="utf-8")
        for token in (
            "self.txt_item_name_search",
            "self.item_name_completer",
            "self.cmb_wl_currency",
            "self.btn_wl_from_build",
            '"2 min", 2',
            '"15 min", 15',
        ):
            self.assertIn(token, src)

    def test_v231_resistance_calibration_bars_and_watchlist_shortcut(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion.gear_advisor import compute_priority_upgrades
        from poe2_companion.item_evaluator import compute_character_global_stats
        from poe2_companion.models import CharacterState
        from poe2_companion.session_tracker import SessionTracker
        from poe2_companion.ui_character_hub import CharacterHubWidget

        ch = CharacterState(
            name="ShomlaTest",
            level=85,
            equipped_items={
                "ring1": {"name": "R1", "stats": {"fire_res": 116.0, "cold_res": 78.0, "lightning_res": 68.0, "chaos_res": 14.0}},
            },
        )
        gs0 = compute_character_global_stats(ch)
        self.assertEqual(gs0["fire_res"], 56.0)
        self.assertEqual(gs0["cold_res"], 18.0)
        self.assertEqual(gs0["lightning_res"], 8.0)
        self.assertEqual(gs0["chaos_res"], 14.0)
        self.assertEqual(gs0["calibrated"], 0.0)

        ch.extra_resistances = {"fire_res": 15, "cold_res": 20, "lightning_res": 20}
        rt = CharacterState.from_dict(ch.to_dict())
        self.assertEqual(rt.extra_resistances, {"fire_res": 15, "cold_res": 20, "lightning_res": 20})

        gs1 = compute_character_global_stats(rt)
        self.assertEqual(gs1["fire_res"], 71.0)
        self.assertEqual(gs1["cold_res"], 38.0)
        self.assertEqual(gs1["lightning_res"], 28.0)
        self.assertEqual(gs1["chaos_res"], 14.0)
        self.assertEqual(gs1["calibrated"], 1.0)

        recs = compute_priority_upgrades(rt, None, limit=5)
        self.assertTrue(any("28%/75%" in r.headline for r in recs), f"Recs inesperadas: {[r.headline for r in recs]}")

        _app = QApplication.instance() or QApplication([])
        called_wl: list[bool] = []
        hub = CharacterHubWidget(
            session_tracker=SessionTracker(),
            on_open_watchlist=lambda: called_wl.append(True),
        )
        try:
            self.assertTrue(hasattr(hub, "btn_calibrate_res"))
            hub._refresh_paperdoll(rt)
            self.assertEqual(hub._res_bars["fire_res"].value(), 71)
            self.assertEqual(hub._res_bars["fire_res"].text(), "71% / 75%")
            self.assertEqual(hub._res_bars["cold_res"].text(), "38% / 75%")
            self.assertEqual(hub._res_bars["lightning_res"].text(), "28% / 75%")
            self.assertEqual(hub._res_bars["chaos_res"].text(), "14% / 75%")
            self.assertIn("Calibrado", hub.lbl_global_caps_bar.text())
        finally:
            hub.close()
            hub.deleteLater()

    def test_v240_perfect_craft_expanded_and_market_unique_guide(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion.crafting_engine import (
            ITEM_BASES,
            get_available_mods_for_base,
            parse_item_for_perfect_craft,
        )
        from poe2_companion.ui_unique_guide import UniqueHuntingGuideWidget

        # 1) Todas las bases clave presentes
        for bid in (
            "solar_amulet", "lunar_amulet", "stellar_amulet", "gold_amulet",
            "amber_amulet", "jade_amulet", "lapis_amulet", "crimson_amulet",
            "azure_amulet", "bloodstone_amulet",
            "ruby_ring", "sapphire_ring", "topaz_ring", "amethyst_ring",
            "prismatic_ring", "breach_ring", "iron_ring", "gold_ring", "unset_ring",
            "gauze_wraps", "titan_gauntlets", "silk_gloves",
            "heavy_belt", "fine_belt", "utility_belt", "double_belt",
            "broadhead_quiver", "tasseled_focus", "tower_shield",
        ):
            self.assertIn(bid, ITEM_BASES, f"Falta base {bid}")

        # 2) Sufijos +Level of Projectile / Melee / Minion / All Skills / All Ele Res en amuletos
        pool = get_available_mods_for_base("lunar_amulet", ilvl=82)
        suf_groups = {m["group"] for m in pool["suffixes"]}
        for grp in (
            "level_all_amu",
            "level_proj_amu",
            "level_melee_amu",
            "level_minion_amu",
            "level_all_skills_amu",
            "all_ele_res",
        ):
            self.assertIn(grp, suf_groups, f"Falta sufijo {grp} en lunar_amulet")

        # 3) Parser detecta Lunar Amulet + Projectile Skills + All Elemental Resistances
        parsed = parse_item_for_perfect_craft(
            "Lunar Amulet\n+45 to Spirit\n+3 to Level of all Projectile Skills\n+15% to all Elemental Resistances"
        )
        self.assertEqual(parsed.base_id, "lunar_amulet")
        for grp in ("spirit_amu", "level_proj_amu", "all_ele_res"):
            self.assertIn(grp, parsed.desired_mod_groups)

        # 4) Sub-pestañas en Mercado y confirmación visual en botón 'Vigilar precio'
        mkt_src = (ROOT / "poe2_companion" / "ui_market_tab.py").read_text(encoding="utf-8")
        self.assertIn("self.market_sub_tabs", mkt_src)
        self.assertIn("Tasador && Watchlist", mkt_src)
        self.assertIn("Guía de Únicos", mkt_src)

        _app = QApplication.instance() or QApplication([])
        watched: set[str] = set()
        opened_wl: list[str] = []

        def _add_ok(nm: str):
            watched.add(nm)
            return (True, "Añadido a tu Watchlist.")

        w = UniqueHuntingGuideWidget(
            on_add_watchlist=_add_ok,
            is_in_watchlist=lambda nm: nm in watched,
            on_open_watchlist_for_item=lambda nm: opened_wl.append(nm),
        )
        try:
            w.open_unique_hunting_guide("Belmund's Bane")
            assert w._btn_hunt_wl is not None
            self.assertIn("Vigilar precio", w._btn_hunt_wl.text())
            w._btn_hunt_wl.click()
            self.assertIn("Belmund's Bane", watched)
            self.assertIn("En Watchlist", w._btn_hunt_wl.text())
            self.assertFalse(w._lbl_hunt_wl_status.isHidden())
            w._btn_hunt_wl.click()
            self.assertEqual(opened_wl, ["Belmund's Bane"])

            # Caso Watchlist llena (8/8)
            w.on_add_watchlist = lambda _nm: (False, "Watchlist llena (8/8).")
            w.open_unique_hunting_guide("Mageblood")
            assert w._btn_hunt_wl is not None
            w._btn_hunt_wl.click()
            self.assertIn("Watchlist llena", w._lbl_hunt_wl_status.text())
            self.assertIn("Vigilar precio", w._btn_hunt_wl.text())
        finally:
            w.close()
            w.deleteLater()

    def test_v241_f9_fallback_ctrl_c_on_rings_and_normal_ring_base(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from PySide6.QtWidgets import QApplication
        from poe2_companion.item_evaluator import parse_detailed_clipboard_item
        from poe2_companion.trade_api import Poe2TradeClient, TradeSearchResult
        from poe2_companion.ui_main import MainWindow

        # 1) Fallback automático Ctrl+Alt+C -> Ctrl+C plano cuando PoE 2 ignora Ctrl+Alt+C en un anillo
        _app = QApplication.instance() or QApplication([])
        clip = _app.clipboard()
        clip.clear()
        calls: list[bool] = []
        evaluated: list[bool] = []
        notified: list[str] = []

        ring_clip = (
            "Item Class: Rings\nRarity: Unique\nIcefang Orbit\nIron Ring\n--------\n"
            "Item Level: 79\n--------\nAdds 1 to 4 Physical Damage to Attacks (implicit)\n"
        )

        def _fake_send_ctrl_c(include_alt: bool = False) -> None:
            calls.append(include_alt)
            if not include_alt:
                clip.setText(ring_clip)

        fake_win = SimpleNamespace(
            _hover_capture_mode="eval",
            _hover_capture_busy=True,
            _hover_poll_attempts=0,
            _hover_fallback_stage=0,
            _saved_pre_capture_clip="",
            settings={"price_check_hotkey": "F9"},
            evaluate_and_price_clipboard=lambda from_hotkey=False: evaluated.append(from_hotkey),
            _register_clipboard_as_equipped=lambda: None,
            _register_clipboard_as_inventory_item=lambda: None,
            _notify_price_message=lambda msg, force_floating=False: notified.append(msg),
        )
        fake_win._poll_auto_copied_item = lambda: MainWindow._poll_auto_copied_item(fake_win)  # type: ignore[arg-type]

        with patch("poe2_companion.ui_main.send_ctrl_c_to_active_window", side_effect=_fake_send_ctrl_c), patch(
            "poe2_companion.ui_main.QTimer.singleShot", lambda _ms, fn: fn()
        ):
            MainWindow._dispatch_auto_ctrl_c(fake_win)  # type: ignore[arg-type]

        self.assertEqual(calls, [True, False])
        self.assertEqual(evaluated, [True])
        self.assertEqual(notified, [])
        self.assertFalse(fake_win._hover_capture_busy)

        # 2) Base blanca Normal (Breach Ring iLvl 82) busca por type + rarity=normal + ilvl.min=82
        tc = Poe2TradeClient()
        tc.stat_ids = {"total_life": "pseudo.pseudo_total_life"}
        captured_payloads: list[dict] = []

        def _fake_run(**kwargs):
            captured_payloads.append(kwargs["payload"])
            return TradeSearchResult(
                item_query=kwargs["label"],
                league=kwargs["league"],
                query_id="q1",
                total_found=10,
                trade_url="https://example.com",
                min_price_label="5 Chaos",
                median_price_label="~6 Chaos",
                listings=[],
            )

        tc._run_search_and_fetch = MagicMock(side_effect=_fake_run)  # type: ignore[method-assign]
        breach = parse_detailed_clipboard_item(
            "Item Class: Rings\nRarity: Normal\nBreach Ring\n--------\nItem Level: 82\n--------\nMaximum Quality is 50% (implicit)\n"
        )
        assert breach is not None
        tc.search_rare_item_market(breach, league="Conquerors of Wraeclast", slot_family="ring")
        self.assertEqual(len(captured_payloads), 1)
        q = captured_payloads[0]["query"]
        self.assertEqual(q["type"], "Breach Ring")
        self.assertEqual(q["filters"]["type_filters"]["filters"]["rarity"]["option"], "normal")
        self.assertEqual(q["filters"]["type_filters"]["filters"]["ilvl"]["min"], 82)

    def test_v250_pro_poe2_1_0_1_loot_filter_generator(self) -> None:
        from poe2_companion.loot_filter_gen import (
            FILTER_CATEGORY_LABELS,
            FILTER_SECTION_ORDER_DEFAULT,
            FILTER_THEMES,
            CustomFilterRule,
            FilterConfig,
            generate_poe2_loot_filter,
            get_filter_preview_samples,
            infer_build_focus_summary,
            simulate_drop_in_filter,
            validate_poe2_filter_text,
        )
        from poe2_companion.models import BuildGuide, BuildStage, SkillGroup
        from poe2_companion.session_tracker import SessionTracker
        from poe2_companion.ui_character_hub import CharacterHubWidget

        shadow = BuildGuide(
            title="Screamheart Shadow Daggers",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[BuildStage(name="Endgame", skills=[SkillGroup(main_skill="Whirling Blades")], unique_items=["Belmund's Bane", "Lavianga's Spirits"])],
        )
        warrior = BuildGuide(
            title="Titan Maul Slam",
            class_name="Warrior",
            ascendancy="Titan",
            stages=[BuildStage(name="Endgame", skills=[SkillGroup(main_skill="Rolling Slam")])],
        )

        # 1) Todos los perfiles (incluido dynamic) x todos los temas generan sintaxis válida
        for preset in ("dynamic", "campaign", "balanced", "endgame", "uber"):
            for theme_id, theme_data in FILTER_THEMES.items():
                for cat_k in FILTER_CATEGORY_LABELS:
                    self.assertIn(cat_k, theme_data, f"Falta categoría {cat_k} en tema {theme_id}")
                cfg = FilterConfig(color_theme=theme_id)
                cfg.apply_preset(preset)
                txt = generate_poe2_loot_filter(shadow, config=cfg)
                ok, warns, count = validate_poe2_filter_text(txt)
                self.assertTrue(ok, f"preset={preset} theme={theme_id} warns={warns}")
                self.assertGreaterEqual(count, 20)
                self.assertNotIn("Rarity Magic Rare", txt)
                self.assertNotIn("Rarity Normal Magic Rare", txt)
                self.assertNotIn('"Distilled"', txt)
                self.assertNotIn("Expert ", txt)
                self.assertNotIn("Advanced ", txt)

        # 2) Inferencia automática y override manual de arma/defensa
        wk_s, _, dk_s, _ = infer_build_focus_summary(shadow)
        self.assertEqual((wk_s, dk_s), ("daggers", "ev_es"))
        wk_w, _, dk_w, _ = infer_build_focus_summary(warrior)
        self.assertEqual((wk_w, dk_w), ("maces", "armour"))

        cfg_auto = FilterConfig()
        cfg_auto.apply_preset("dynamic")
        txt_shadow = generate_poe2_loot_filter(shadow, config=cfg_auto)
        self.assertIn("Enfoque: Arma=Dagas | Defensa=Evasión / ES (EV+ES)", txt_shadow)
        self.assertIn("BaseArmour == 0", txt_shadow)
        self.assertIn("AreaLevel >= 79", txt_shadow)

        cfg_manual = FilterConfig(weapon_focus="bows", defense_focus="es")
        cfg_manual.apply_preset("dynamic")
        txt_manual = generate_poe2_loot_filter(shadow, config=cfg_manual)
        self.assertIn("Enfoque: Arma=Arcos + Carcaj | Defensa=Escudo Energía (ES)", txt_manual)

        # 3) Características PoE 2 1.0.1 y personalización (overrides + section_order + round-trip)
        for token in (
            "Bloodvial of Sevira",
            "Revelatory Wombgift",
            "Celestial Alloy",
            "Sevira's Malice",
            "Verisium",
            "Djinn Barya",
            "StackSize >= 10",
            "Quality >= 24",
            "Width <= 2",
            "HasVaalUniqueMod True",
            "GemLevel >= 20",
        ):
            self.assertIn(token, txt_shadow)

        cfg_custom = FilterConfig(
            weapon_focus="daggers",
            defense_focus="ev_es",
            min_exceptional_quality=23,
            leveling_transition_area=55,
            compact_salvage_only=True,
            fade_low_value_uniques=True,
            fade_offbuild_rares=True,
            show_1_0_1_content=True,
            scale_by_stack_size=True,
            progressive_uncut_gems=True,
            hide_low_runes_endgame=True,
            category_overrides={
                "exceptional": {
                    "border_hex": "#11ff22",
                    "font_size": 42,
                    "sound_id": 9,
                    "beam_color": "Pink",
                    "minimap_icon": "Pink Star",
                }
            },
            section_order=["uniques", "currency"] + [k for k in FILTER_SECTION_ORDER_DEFAULT if k not in ("uniques", "currency")],
            custom_rules=[
                CustomFilterRule(
                    name="No Corruptos Act 1",
                    action="Hide",
                    item_class="Daggers",
                    max_area_level=30,
                    min_unid_tier=2,
                    corrupted_filter="True",
                )
            ],
        )
        rt = FilterConfig.from_dict(cfg_custom.to_dict())
        self.assertEqual(rt.weapon_focus, "daggers")
        self.assertEqual(rt.defense_focus, "ev_es")
        self.assertEqual(rt.min_exceptional_quality, 23)
        self.assertEqual(rt.leveling_transition_area, 55)
        self.assertEqual(rt.section_order[0], "uniques")
        self.assertEqual(rt.custom_rules[0].max_area_level, 30)
        self.assertEqual(rt.custom_rules[0].corrupted_filter, "True")

        txt_custom = generate_poe2_loot_filter(shadow, config=rt)
        ok_c, warns_c, _ = validate_poe2_filter_text(txt_custom)
        self.assertTrue(ok_c, warns_c)
        self.assertIn("SetBorderColor 17 255 34 255", txt_custom)
        self.assertIn("PlayEffect Pink", txt_custom)
        self.assertIn("Pink Star", txt_custom)
        self.assertIn("AreaLevel <= 30", txt_custom)
        self.assertIn("Corrupted True", txt_custom)
        self.assertLess(txt_custom.index("[8] ÚNICOS"), txt_custom.index("[1] CURRENCY"))

        # 4) Simulador de drops: AreaLevel, DropLevel, Calidad excepcional, Bloodvial y Width/Height
        sim_low_act1 = simulate_drop_in_filter(
            txt_shadow, item_class="Body Armours", base_type="Hermit Garb", rarity="Normal",
            ilvl=10, area_level=10, drop_level=5, sockets=0, quality=0, base_evasion=20, base_es=20,
        )
        sim_low_end = simulate_drop_in_filter(
            txt_shadow, item_class="Body Armours", base_type="Hermit Garb", rarity="Normal",
            ilvl=75, area_level=79, drop_level=5, sockets=0, quality=0, base_evasion=20, base_es=20,
        )
        self.assertEqual(sim_low_end["action"], "Hide")
        self.assertIn("RETIRAR BASES OBSOLETAS", sim_low_end["rule_comment"])
        self.assertNotIn("RETIRAR BASES OBSOLETAS", sim_low_act1["rule_comment"])

        sim_exc = simulate_drop_in_filter(
            txt_shadow, item_class="Daggers", base_type="Midnight Dirk", rarity="Normal",
            ilvl=78, area_level=79, quality=22,
        )
        self.assertEqual(sim_exc["action"], "Show")
        self.assertIn("EXCEPCIONAL", sim_exc["rule_comment"])

        sim_bv = simulate_drop_in_filter(
            txt_shadow, item_class="Stackable Currency", base_type="Bloodvial of Sevira", rarity="Normal",
            ilvl=80, area_level=80,
        )
        self.assertEqual(sim_bv["action"], "Show")
        self.assertIn("BLOODVIALS", sim_bv["rule_comment"])

        sim_bulky_salv = simulate_drop_in_filter(
            txt_shadow, item_class="Body Armours", base_type="Austere Garb", rarity="Normal",
            ilvl=60, area_level=65, drop_level=60, sockets=1, width=2, height=3, base_evasion=100, base_es=50,
        )
        sim_compact_salv = simulate_drop_in_filter(
            txt_shadow, item_class="Gloves", base_type="Secured Wraps", rarity="Normal",
            ilvl=60, area_level=65, drop_level=60, sockets=1, width=2, height=2, base_evasion=50, base_es=30,
        )
        self.assertEqual(sim_bulky_salv["action"], "Hide")
        self.assertEqual(sim_compact_salv["action"], "Show")
        self.assertIn("DESGUACE COMPACTO", sim_compact_salv["rule_comment"])

        sim_vaal_u = simulate_drop_in_filter(
            txt_shadow, item_class="Gloves", base_type="Suede Bracers", rarity="Unique",
            ilvl=75, area_level=79, has_vaal_unique_mod=True,
        )
        self.assertEqual(sim_vaal_u["action"], "Show")
        self.assertIn("ESPECIALES PROTEGIDOS", sim_vaal_u["rule_comment"])

        samples = get_filter_preview_samples(rt, shadow)
        self.assertGreaterEqual(len(samples), 16)

        # 5) Smoke check UI offscreen en CharacterHubWidget
        hub = CharacterHubWidget(session_tracker=SessionTracker())
        hub.refresh_view(None, shadow, None)
        idx_dyn = hub.cmb_filter_strict.findData("dynamic")
        self.assertGreaterEqual(idx_dyn, 0)
        hub.cmb_filter_strict.setCurrentIndex(idx_dyn)
        self.assertIn("Dagas", hub.lbl_filter_auto_focus.text())
        self.assertEqual(hub.lst_section_order.count(), len(FILTER_SECTION_ORDER_DEFAULT))
        hub._run_drop_simulator()
        self.assertTrue(len(hub.lbl_sim_result.text()) > 20)
        hub.deleteLater()

    def test_v251_filter_tab_layout_no_horizontal_overflow(self) -> None:
        from PySide6.QtWidgets import QApplication, QTabWidget
        from poe2_companion.session_tracker import SessionTracker
        from poe2_companion.ui_character_hub import CharacterHubWidget

        app = QApplication.instance()
        assert app is not None
        hub = CharacterHubWidget(session_tracker=SessionTracker())
        hub.resize(1050, 680)
        hub.show()
        hub.sub_tabs.setCurrentIndex(2)
        app.processEvents()

        flt_page = hub.sub_tabs.widget(2)
        self.assertLessEqual(
            flt_page.minimumSizeHint().width(),
            850,
            f"flt_page overflow: {flt_page.minimumSizeHint()}",
        )
        left_inner = hub.filter_left_tabs.widget(0).widget()
        self.assertLessEqual(
            left_inner.minimumSizeHint().width(),
            540,
            f"left_inner overflow: {left_inner.minimumSizeHint()}",
        )
        right_tabs = [tw for tw in flt_page.findChildren(QTabWidget) if tw is not hub.filter_left_tabs][0]
        self.assertTrue(right_tabs.isVisible())
        self.assertEqual(right_tabs.count(), 3)
        tab_titles = [right_tabs.tabText(i) for i in range(right_tabs.count())]
        self.assertTrue(any("Probar Drop" in t for t in tab_titles), tab_titles)
        self.assertLessEqual(
            right_tabs.geometry().right(),
            flt_page.width() + 4,
            f"right_tabs clipped: {right_tabs.geometry()} vs {flt_page.width()}",
        )
        self.assertTrue(hub.cmb_filter_weapon.isVisible())
        self.assertTrue(hub.cmb_filter_defense.isVisible())
        hub.deleteLater()

    def test_v252_dagger_bases_and_multiline_title_sanitization(self) -> None:
        from poe2_companion.loot_filter_gen import (
            FilterConfig,
            generate_poe2_loot_filter,
            validate_poe2_filter_text,
        )
        from poe2_companion.models import BuildGuide, BuildStage

        wyvern = BuildGuide(
            title="PoE 2\nWyvern Druid (Leveling & Endgame)",
            class_name="Druid",
            ascendancy="Oracle",
            stages=[BuildStage(name="Endgame")],
        )
        cfg = FilterConfig()
        cfg.apply_preset("dynamic")
        txt_w = generate_poe2_loot_filter(wyvern, config=cfg)
        ok_w, warns_w, _cnt_w = validate_poe2_filter_text(txt_w)
        self.assertTrue(ok_w, warns_w)
        self.assertIn("PoE 2 Wyvern Druid", txt_w)

        shadow = BuildGuide(
            title="Shadow Daggers",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[BuildStage(name="Endgame")],
        )
        txt_s = generate_poe2_loot_filter(shadow, config=cfg)
        ok_s, warns_s, _cnt_s = validate_poe2_filter_text(txt_s)
        self.assertTrue(ok_s, warns_s)
        self.assertIn("Obsidian Dagger", txt_s)
        self.assertIn("Cinquedea", txt_s)

    def test_v253_all_generated_basetypes_valid_poe2_1_0_1(self) -> None:
        import re
        from poe2_companion.loot_filter_gen import (
            DEFENSE_FOCUS_OPTIONS,
            WEAPON_FOCUS_OPTIONS,
            FilterConfig,
            generate_poe2_loot_filter,
            validate_poe2_filter_text,
        )

        forbidden_exact = {
            "Thaumaturgic Flux",
            "Refined Alloy",
            "Driftwood Club",
            "Rusty Sword",
            "Brigand Mace",
            "Broad Sword",
            "Plumed Focus",
            "Prime Quiver",
            "Slicing Quarterstaff",
            "Greater Vision Rune",
            "Kamasa Tiara",
            "Falconer Jacket",
            "Titan Gauntlets",
            "Tasseled Focus",
            "Silk Gloves",
        }
        saw_flux_sub = False
        for wf, _ in WEAPON_FOCUS_OPTIONS:
            if wf == "auto":
                continue
            for df, _ in DEFENSE_FOCUS_OPTIONS:
                if df == "auto":
                    continue
                cfg = FilterConfig(weapon_focus=wf, defense_focus=df)
                cfg.apply_preset("dynamic")
                txt = generate_poe2_loot_filter(None, config=cfg)
                ok, warns, _cnt = validate_poe2_filter_text(txt)
                self.assertTrue(ok, f"wf={wf} df={df} warns={warns}")
                for ln in txt.splitlines():
                    s = ln.strip()
                    if s.startswith("BaseType =="):
                        for tok in re.findall(r'"([^"]+)"', s):
                            self.assertNotIn(tok, forbidden_exact, f"Token inválido '{tok}' en wf={wf} df={df}")
                    elif s == 'BaseType "Thaumaturgic Flux"':
                        saw_flux_sub = True
        self.assertTrue(saw_flux_sub)

    def test_v254_white_dagger_crafting_not_noisy_and_only_top_bases(self) -> None:
        from poe2_companion.loot_filter_gen import (
            FilterConfig,
            generate_poe2_loot_filter,
            simulate_drop_in_filter,
            validate_poe2_filter_text,
        )
        from poe2_companion.models import BuildGuide, BuildStage

        shadow = BuildGuide(
            title="Shadow Daggers",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[BuildStage(name="Endgame")],
        )
        cfg = FilterConfig()
        cfg.apply_preset("endgame")
        txt = generate_poe2_loot_filter(shadow, config=cfg)
        ok, warns, _cnt = validate_poe2_filter_text(txt)
        self.assertTrue(ok, warns)

        # Superior Honed Dagger blanca (iLvl 78, Qual 5%) NO debe llevar rayo ni sonido ni destacarse
        sim_honed = simulate_drop_in_filter(
            txt, item_class="Daggers", base_type="Honed Dagger", rarity="Normal",
            ilvl=78, area_level=79, drop_level=65, quality=5,
        )
        self.assertEqual(sim_honed["action"], "Hide")
        self.assertEqual(sim_honed["beam"], "")
        self.assertEqual(sim_honed["sound"], "")

        # Obsidian Dagger blanca iLvl 82 SÍ se muestra con rayo Temp limpio
        sim_obs = simulate_drop_in_filter(
            txt, item_class="Daggers", base_type="Obsidian Dagger", rarity="Normal",
            ilvl=82, area_level=82, drop_level=70, quality=0,
        )
        self.assertEqual(sim_obs["action"], "Show")
        self.assertIn("Temp", sim_obs["beam"])

        # Daga rara genérica sin T3/T4 NO lleva rayo PlayEffect
        sim_rare_plain = simulate_drop_in_filter(
            txt, item_class="Daggers", base_type="Honed Dagger", rarity="Rare",
            ilvl=76, area_level=79, drop_level=65, unid_tier=0,
        )
        self.assertEqual(sim_rare_plain["action"], "Show")
        self.assertEqual(sim_rare_plain["beam"], "")

    def test_v255_weapon_base_selector_and_no_beam_spam(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion.loot_filter_gen import (
            FilterConfig,
            generate_poe2_loot_filter,
            simulate_drop_in_filter,
            validate_poe2_filter_text,
        )
        from poe2_companion.models import BuildGuide, BuildStage
        from poe2_companion.session_tracker import SessionTracker
        from poe2_companion.ui_character_hub import CharacterHubWidget

        shadow = BuildGuide(
            title="Shadow Infiltrator Daggers",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[BuildStage(name="Endgame")],
        )

        # 1) Selector de bases de arma: round-trip y respeto exacto en [9]
        cfg = FilterConfig(
            weapon_focus="daggers",
            defense_focus="ev_es",
            selected_weapon_bases=["Obsidian Dagger", "Cinquedea"],
        )
        cfg.apply_preset("endgame")
        rt = FilterConfig.from_dict(cfg.to_dict())
        self.assertEqual(rt.selected_weapon_bases, ["Obsidian Dagger", "Cinquedea"])
        txt = generate_poe2_loot_filter(shadow, config=rt)
        ok, warns, _cnt = validate_poe2_filter_text(txt)
        self.assertTrue(ok, warns)

        sim_obs = simulate_drop_in_filter(
            txt, item_class="Daggers", base_type="Obsidian Dagger", rarity="Normal",
            ilvl=82, area_level=82, drop_level=70,
        )
        sim_dirk = simulate_drop_in_filter(
            txt, item_class="Daggers", base_type="Midnight Dirk", rarity="Normal",
            ilvl=82, area_level=82, drop_level=70,
        )
        self.assertEqual(sim_obs["action"], "Show")
        self.assertEqual(sim_dirk["action"], "Hide")

        # 2) EV+ES excluye botas/cascos de Evasión pura (Dragonscale Boots)
        sim_ds = simulate_drop_in_filter(
            txt, item_class="Boots", base_type="Dragonscale Boots", rarity="Magic",
            ilvl=78, area_level=79, drop_level=65, base_evasion=244, base_es=0, base_armour=0,
        )
        self.assertEqual(sim_ds["action"], "Hide")
        self.assertEqual(sim_ds["beam"], "")

        # 3) Sin spam de rayos permanentes en Charms, Anillos raros, Runas básicas, Gemas bajas y T3 genérico
        for label, kw in (
            ("charm", dict(item_class="Charms", base_type="Golden Charm", rarity="Normal", ilvl=75, area_level=79)),
            ("rare_ring", dict(item_class="Rings", base_type="Gold Ring", rarity="Rare", ilvl=75, area_level=79)),
            ("basic_rune", dict(item_class="Augment", base_type="Iron Rune", rarity="Normal", ilvl=75, area_level=60)),
            ("low_gem", dict(item_class="Uncut Skill Gems", base_type="Uncut Skill Gem", rarity="Normal", gem_level=10, area_level=36)),
            ("t3_offbuild", dict(item_class="Bows", base_type="Gemini Bow", rarity="Rare", ilvl=75, area_level=79, unid_tier=3)),
        ):
            s = simulate_drop_in_filter(txt, **kw)
            self.assertEqual(s["beam"], "", f"Unexpected beam on {label}: {s}")

        # 4) UI offscreen: chips de arma y sin overflow horizontal
        app = QApplication.instance()
        assert app is not None
        hub = CharacterHubWidget(session_tracker=SessionTracker())
        hub.resize(1050, 680)
        hub.refresh_view(None, shadow, None)
        hub.show()
        hub.sub_tabs.setCurrentIndex(2)
        app.processEvents()
        self.assertIn("Obsidian Dagger", hub._wep_base_checks)
        self.assertIn("Cinquedea", hub._wep_base_checks)
        hub._wep_base_checks["Cinquedea"].setChecked(False)
        self.assertNotIn("Cinquedea", hub._filter_cfg.selected_weapon_bases)
        self.assertLessEqual(hub.sub_tabs.widget(2).minimumSizeHint().width(), 850)
        self.assertLessEqual(hub.filter_left_tabs.widget(0).widget().minimumSizeHint().width(), 540)
        hub.deleteLater()

    def test_v271_build_update_matches_canonical_url_target_id_and_title(self) -> None:
        from poe2_companion.models import BuildGuide, BuildStage
        from poe2_companion.ui_builds_tab import BuildsTabMixin

        self.assertEqual(
            BuildsTabMixin._canonical_build_url(
                "https://www.mobalytics.gg/poe-2/builds/screamhearts-shadow-daggers-build-guide?weaponSet=set2&ws-ngf5=activeVariantId%2C4#top"
            ),
            "mobalytics.gg/poe-2/builds/screamhearts-shadow-daggers-build-guide",
        )
        self.assertEqual(
            BuildsTabMixin._canonical_build_url(
                "https://mobalytics.gg/poe-2/builds/screamhearts-shadow-daggers-build-guide/?weaponSet=set2&ws-ngf5=activeVariantId%2C6"
            ),
            "mobalytics.gg/poe-2/builds/screamhearts-shadow-daggers-build-guide",
        )
        self.assertEqual(
            BuildsTabMixin._canonical_build_url("https://mobalytics.gg/poe-2/builds"),
            "",
        )

        class _FakeBuildsHost(BuildsTabMixin):
            def __init__(self, builds):
                self.builds = builds

        orig = BuildGuide(
            id="9f60389fd8",
            title="[1.0] WHIRLING VIPER - Daggers ONLY",
            source_url="https://mobalytics.gg/poe-2/builds/screamhearts-shadow-daggers-build-guide?weaponSet=set2&activeVariantId=4",
            assigned_character="Shomla",
            stages=[BuildStage(name="Maps")],
        )
        other = BuildGuide(
            id="61cd803a2c",
            title="PoE 2\xa0\nWyvern Druid",
            source_url="https://mobalytics.gg/poe-2/builds/wyvern-druid-leveling",
            stages=[BuildStage(name="Act 1")],
        )
        host = _FakeBuildsHost([orig, other])

        # 1) Misma build Mobalytics con distinto query param (activeVariantId=6)
        re_cap = BuildGuide(
            id="new1",
            title="Renamed Title",
            source_url="https://mobalytics.gg/poe-2/builds/screamhearts-shadow-daggers-build-guide?weaponSet=set2&activeVariantId=6",
            stages=[BuildStage(name="Budget Overkill")],
        )
        self.assertIs(host._find_existing_build_match(re_cap), orig)

        # 2) target_build_id explícito gana incluso si URL y título cambiaron
        renamed = BuildGuide(
            id="new2",
            title="Completely Different",
            source_url="https://mobalytics.gg/poe-2/builds/new-slug",
            stages=[BuildStage(name="Endgame")],
        )
        self.assertIs(host._find_existing_build_match(renamed, target_build_id="9f60389fd8"), orig)

        # 3) Respaldo por título normalizado sin URL (ej. PoB2 / portapapeles)
        pob_re = BuildGuide(
            id="new3",
            title="  PoE 2   Wyvern Druid  ",
            source_url="",
            stages=[BuildStage(name="Act 2")],
        )
        self.assertIs(host._find_existing_build_match(pob_re), other)

        # 4) Build genuinamente distinta no colisiona
        diff = BuildGuide(
            id="new4",
            title="Lightning Deadeye",
            source_url="https://mobalytics.gg/poe-2/builds/lightning-deadeye",
            stages=[BuildStage(name="Act 1")],
        )
        self.assertIsNone(host._find_existing_build_match(diff))

    def test_v270_single_instance_security_and_optimizations(self) -> None:
        import base64
        import gzip
        import io
        import os
        import tempfile
        import time
        import zipfile
        import zlib
        from pathlib import Path
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication

        from poe2_companion.app_security import (
            ALLOWED_CAPTURE_HOSTS,
            SingleInstanceGuard,
            is_safe_http_url,
            open_safe_url,
            read_bounded_http_response,
            rotate_and_prune_logs,
            safe_zlib_decompress,
            sanitize_sensitive_text,
        )
        from poe2_companion.loot_filter_gen import decode_portable_build_code
        from poe2_companion.update_checker import (
            UpdateCheckResult,
            _safe_extract_zip,
            download_and_prepare_update,
        )
        from poe2_companion.webview_capture import run_capture_window

        app = QApplication.instance() or QApplication([])

        # 1) SingleInstanceGuard: adquiere lock, rechaza segunda copia, notifica SHOW por IPC y libera limpio
        test_key = f"PoE2Companion_Test_{os.getpid()}_{int(time.time() * 1000)}"
        activated: list[bool] = []
        g1 = SingleInstanceGuard(app_key=test_key)
        g2 = SingleInstanceGuard(app_key=test_key)
        try:
            self.assertTrue(g1.try_acquire(on_activate=lambda: activated.append(True)))
            self.assertFalse(g2.try_acquire())
            deadline = time.monotonic() + 1.5
            while not activated and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.02)
            self.assertTrue(activated, "IPC SHOW callback did not fire")
        finally:
            g2.release()
            g1.release()
        app.processEvents()
        g3 = SingleInstanceGuard(app_key=test_key)
        try:
            self.assertTrue(g3.try_acquire())
        finally:
            g3.release()

        # 2) Validación de URLs seguras
        self.assertTrue(is_safe_http_url("https://www.pathofexile.com/trade2/search/poe2/Standard"))
        self.assertTrue(is_safe_http_url("https://mobalytics.gg/poe-2/builds/test", https_only=True, allowed_hosts=ALLOWED_CAPTURE_HOSTS))
        self.assertFalse(is_safe_http_url("http://mobalytics.gg/poe-2/builds/test", https_only=True, allowed_hosts=ALLOWED_CAPTURE_HOSTS))
        self.assertFalse(is_safe_http_url("https://evil.example.com/phish", https_only=True, allowed_hosts=ALLOWED_CAPTURE_HOSTS))
        self.assertFalse(is_safe_http_url("file:///C:/Windows/System32/cmd.exe"))
        self.assertFalse(is_safe_http_url("javascript:alert(1)"))
        self.assertFalse(is_safe_http_url("C:\\Windows\\notepad.exe"))
        with patch("webbrowser.open") as m_wb:
            self.assertFalse(open_safe_url("file:///C:/Windows/System32/cmd.exe"))
            m_wb.assert_not_called()
            self.assertTrue(open_safe_url("https://github.com/Llomla/poe2-companion"))
            m_wb.assert_called_once()

        # 3) Sanitización de POESESSID en logs/tracebacks/JSON
        raw_log = 'Cookie: POESESSID=abcdef1234567890; {"poesessid": "secret999", "ok": true}'
        redacted = sanitize_sensitive_text(raw_log)
        self.assertNotIn("abcdef1234567890", redacted)
        self.assertNotIn("secret999", redacted)
        self.assertIn("[REDACTED]", redacted)

        # 4) safe_zlib_decompress y POE2B1 con tope de memoria
        bomb = zlib.compress(b"A" * 50000)
        with self.assertRaises(ValueError):
            safe_zlib_decompress(bomb, max_bytes=1024)
        huge_b64 = base64.urlsafe_b64encode(zlib.compress(b"{" + b" " * (6 * 1024 * 1024) + b"}")).decode("ascii").rstrip("=")
        with self.assertRaises(ValueError):
            decode_portable_build_code("POE2B1:" + huge_b64)

        # 5) Auto-updater: solo HTTPS, SHA-256 obligatorio para GitHub y límite anti-ZIP-bomb
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                download_and_prepare_update(
                    UpdateCheckResult(ok=True, current_version="2.7.0", latest_version="2.8.0", has_update=True,
                                      download_url="http://github.com/Llomla/poe2-companion/releases/download/v2.8.0/x.zip"),
                    install_dir=Path(td) / "i1", temp_root=Path(td) / "s1",
                )
            with self.assertRaises(RuntimeError):
                download_and_prepare_update(
                    UpdateCheckResult(ok=True, current_version="2.7.0", latest_version="2.8.0", has_update=True,
                                      download_url="https://github.com/Llomla/poe2-companion/releases/download/v2.8.0/x.zip",
                                      checksum_url=""),
                    install_dir=Path(td) / "i2", temp_root=Path(td) / "s2",
                )
            # Límite de entradas en _safe_extract_zip
            z_buf = io.BytesIO()
            with zipfile.ZipFile(z_buf, "w") as zf:
                for i in range(5):
                    zf.writestr(f"f{i}.txt", b"ok")
            zp = Path(td) / "many.zip"
            zp.write_bytes(z_buf.getvalue())
            with patch("poe2_companion.update_checker.MAX_UPDATE_ZIP_ENTRIES", 3):
                with self.assertRaises(RuntimeError):
                    _safe_extract_zip(zp, Path(td) / "ext")

        # 6) read_bounded_http_response: decodifica gzip y corta respuestas gigantes
        class _FakeGzipResp:
            def __init__(self, data: bytes, enc: str = ""):
                self._buf = io.BytesIO(data)
                self.headers = {"Content-Encoding": enc} if enc else {}

            def read(self, n: int = -1) -> bytes:
                return self._buf.read(n)

        gz_data = gzip.compress(b'{"hello":"world"}')
        self.assertEqual(read_bounded_http_response(_FakeGzipResp(gz_data, "gzip")), b'{"hello":"world"}')
        with self.assertRaises(ValueError):
            read_bounded_http_response(_FakeGzipResp(b"X" * 2048), max_bytes=1024)

        # 7) rotate_and_prune_logs recorta update.log y purga logs viejos de captura
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "update.log").write_text("\n".join(f"line {i}" for i in range(700)) + "\n", encoding="utf-8")
            logs_d = d / "logs"
            logs_d.mkdir()
            old_log = logs_d / "mobalytics_import_old.log"
            new_log = logs_d / "mobalytics_import_new.log"
            old_log.write_text("old", encoding="utf-8")
            new_log.write_text("new", encoding="utf-8")
            old_ts = time.time() - (20 * 86400)
            os.utime(old_log, (old_ts, old_ts))
            count = rotate_and_prune_logs(d, max_update_lines=500, max_capture_age_days=14)
            self.assertEqual(count, 2)
            self.assertEqual(len((d / "update.log").read_text(encoding="utf-8").splitlines()), 500)
            self.assertFalse(old_log.exists())
            self.assertTrue(new_log.exists())

        # 8) webview_capture rechaza dominio fuera de allowlist sin abrir ventana
        with tempfile.TemporaryDirectory() as td:
            out_fp = Path(td) / "out.json"
            log_fp = Path(td) / "cap.log"
            rc = run_capture_window("https://evil.example.com/bad", str(out_fp), str(log_fp))
            self.assertEqual(rc, 1)
            self.assertIn("URL no permitida", out_fp.read_text(encoding="utf-8"))

    def test_v262_securable_instant_buyout_default_and_live_exchange_rates(self) -> None:
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from poe2_companion.economy_cache import InstantPriceQuote, Poe2EconomyCache
        from poe2_companion.item_evaluator import parse_detailed_clipboard_item
        from poe2_companion.trade_api import (
            DEFAULT_TRADE_STATUS_OPTION,
            Poe2TradeClient,
            SpecialMarketItem,
            TradeListing,
            TradeSearchResult,
            _analyze_prices_with_fixer_detection,
        )
        from poe2_companion.ui_overlay import UpgradeAlertPopup

        self.assertEqual(DEFAULT_TRADE_STATUS_OPTION, "securable")

        client = Poe2TradeClient()
        client.stat_ids = {"total_life": "pseudo.pseudo_total_life", "spirit": "explicit.stat_spirit"}
        calls: list[dict[str, object]] = []

        def fake_fetch(**kwargs):
            calls.append(kwargs)
            return TradeSearchResult(
                item_query="ok", league="Conquerors of Wraeclast", query_id="q",
                total_found=5, trade_url="https://example.com",
                min_price_label="40 Exalted", median_price_label="~40 Exalted",
            )

        sp = SpecialMarketItem(
            kind="area_level_key", name="", base_type="Djinn Barya", area_level=75,
        )
        rare = parse_detailed_clipboard_item(
            "Item Class: Amulets\nRarity: Rare\nTest Amulet\nSolar Amulet\n--------\n+25 to Spirit\n+60 to maximum Life\n"
        )
        assert rare is not None
        with patch.object(client, "_run_search_and_fetch", side_effect=fake_fetch):
            client.search_unique_market("Greentusk", league="Conquerors of Wraeclast", allow_instant_cache=False)
            client.search_special_item_market(sp, league="Conquerors of Wraeclast", allow_instant_cache=False)
            client.search_by_attributes("spirit>=20", league="Conquerors of Wraeclast")
            client.search_rare_item_market(rare, league="Conquerors of Wraeclast")

        self.assertEqual(len(calls), 4)
        for c in calls:
            self.assertEqual(c["online_option"], "securable")
            self.assertEqual(c["payload"]["query"]["status"]["option"], "securable")  # type: ignore[index]

        # Tasas en vivo desde economy_cache (sin golpear /exchange/poe2)
        eco = Poe2EconomyCache()
        with patch.object(eco, "_save_disk"):
            eco.store_quotes(
                "TestLeague",
                {"divine": 349.6, "exalted": 1.0, "chaos": 24.413},
                {
                    "orb of annulment": InstantPriceQuote(
                        name="Orb of Annulment", category="Currency", exalted_value=40.0, divine_value=0.11,
                    )
                },
            )
        client.economy_cache = eco
        with patch.object(client, "_request_json", side_effect=AssertionError("should not call Trade2 exchange")):
            rates = client.get_exchange_rates("TestLeague")
        self.assertAlmostEqual(rates["divine"], 349.6, places=2)
        self.assertAlmostEqual(rates["chaos"], 24.41, places=2)
        self.assertAlmostEqual(rates["annul"], 40.0, places=2)

        # Con tasas reales (1 Chaos ≈ 24.41 Ex), 1 Chaos NO es price-fix contra 40 Exalted; un snipe de 3 Exalted SÍ lo es
        listings = [
            TradeListing("Greentusk", "Sanctuary Sword", 3, "exalted", "~b/o", 80, False, False, "a", "hace 5s", equiv_exalted=3.0),
            TradeListing("Greentusk", "Sanctuary Sword", 1, "chaos", "~b/o", 80, False, False, "b", "hace 8s", equiv_exalted=24.41),
            TradeListing("Greentusk", "Sanctuary Sword", 39, "exalted", "~b/o", 80, False, False, "c", "hace 12s", equiv_exalted=39.0),
            TradeListing("Greentusk", "Sanctuary Sword", 40, "exalted", "~b/o", 80, False, False, "d", "hace 18s", equiv_exalted=40.0),
            TradeListing("Greentusk", "Sanctuary Sword", 40, "exalted", "~b/o", 80, False, False, "e", "hace 25s", equiv_exalted=40.0),
            TradeListing("Greentusk", "Sanctuary Sword", 45, "exalted", "~b/o", 80, False, False, "f", "hace 30s", equiv_exalted=45.0),
        ]
        _min_l, med_l, warn_l = _analyze_prices_with_fixer_detection(listings, rates)
        self.assertTrue(listings[0].is_price_fix_suspect)
        self.assertFalse(listings[1].is_price_fix_suspect)
        self.assertEqual(med_l, "~40 Exalted")
        self.assertIn("Price-Fix", warn_l)

        # Popup UI: cmb_mod_online por defecto en "securable" y contiene las 4 opciones
        _app = QApplication.instance() or QApplication([])
        pop = UpgradeAlertPopup(on_confirm_equip=lambda *_: None, on_ignore_item=lambda *_: None)
        self.assertEqual(pop.cmb_mod_online.currentData(), "securable")
        opts = [pop.cmb_mod_online.itemData(i) for i in range(pop.cmb_mod_online.count())]
        self.assertEqual(opts, ["securable", "available", "online", "any"])
        pop.deleteLater()

    def test_v261_filter_never_ignores_flask_upgrades_gems_jewels_or_runes(self) -> None:
        from poe2_companion.loot_filter_gen import (
            FilterConfig,
            generate_poe2_loot_filter,
            simulate_drop_in_filter,
            validate_poe2_filter_text,
        )
        from poe2_companion.models import BuildGuide, BuildStage

        shadow = BuildGuide(
            title="Shadow Infiltrator Daggers",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[BuildStage(name="Endgame")],
        )

        for preset in ("dynamic", "campaign", "balanced", "endgame", "uber"):
            cfg_p = FilterConfig()
            cfg_p.apply_preset(preset)
            txt_p = generate_poe2_loot_filter(shadow, config=cfg_p)
            ok_p, warns_p, _cnt_p = validate_poe2_filter_text(txt_p)
            self.assertTrue(ok_p, f"preset={preset} warns={warns_p}")

        cfg_end = FilterConfig()
        cfg_end.apply_preset("endgame")
        self.assertFalse(cfg_end.show_low_currency)
        self.assertFalse(cfg_end.hide_low_runes_endgame)
        txt_end = generate_poe2_loot_filter(shadow, config=cfg_end)

        # 1) Mejoras de frascos, gemas y casters siempre visibles y destacadas
        for bt in ("Glassblower's Bauble", "Gemcutter's Prism", "Arcanist's Etcher"):
            sim = simulate_drop_in_filter(
                txt_end, item_class="Stackable Currency", base_type=bt, rarity="Normal", area_level=79,
            )
            self.assertEqual(sim["action"], "Show", bt)
            self.assertGreaterEqual(sim["font_size"], 35, bt)

        # 2) Mejoras de equipo, orbes Greater, Chance Shard y Lesser Jeweller's Orb discretas
        for bt in (
            "Blacksmith's Whetstone",
            "Armourer's Scrap",
            "Greater Orb of Transmutation",
            "Greater Orb of Augmentation",
            "Chance Shard",
            "Lesser Jeweller's Orb",
        ):
            sim = simulate_drop_in_filter(
                txt_end, item_class="Stackable Currency", base_type=bt, rarity="Normal", area_level=79,
            )
            self.assertEqual(sim["action"], "Show", bt)
            self.assertLessEqual(sim["font_size"], 31, bt)
            self.assertEqual(sim["beam"], "", bt)
            self.assertEqual(sim["sound"], "", bt)

        # 3) Gemas Uncut bajas (Skill / Spirit / Support) nunca ocultas en endgame, solo discretas
        for cls_name, bt, glv in (
            ("Uncut Skill Gems", "Uncut Skill Gem", 14),
            ("Uncut Spirit Gems", "Uncut Spirit Gem", 14),
            ("Uncut Support Gems", "Uncut Support Gem", 2),
        ):
            sim = simulate_drop_in_filter(
                txt_end, item_class=cls_name, base_type=bt, rarity="Normal", gem_level=glv, area_level=79,
            )
            self.assertEqual(sim["action"], "Show", bt)
            self.assertLessEqual(sim["font_size"], 30, bt)
            self.assertEqual(sim["beam"], "", bt)
            self.assertEqual(sim["sound"], "", bt)

        # 4) Joyas mágicas/normales discretas y Time-Lost destacada con rayo Temp
        sim_ruby = simulate_drop_in_filter(
            txt_end, item_class="Jewels", base_type="Ruby", rarity="Magic", ilvl=50, area_level=79,
        )
        self.assertEqual(sim_ruby["action"], "Show")
        self.assertLessEqual(sim_ruby["font_size"], 30)
        self.assertEqual(sim_ruby["beam"], "")
        self.assertEqual(sim_ruby["sound"], "")

        sim_tl = simulate_drop_in_filter(
            txt_end, item_class="Jewels", base_type="Time-Lost Diamond", rarity="Magic", ilvl=80, area_level=79,
        )
        self.assertEqual(sim_tl["action"], "Show")
        self.assertIn("Temp", sim_tl["beam"])

        # 5) Runas básicas / Lesser discretas en endgame
        for bt in ("Iron Rune", "Lesser Iron Rune"):
            sim = simulate_drop_in_filter(
                txt_end, item_class="Augment", base_type=bt, rarity="Normal", ilvl=75, area_level=79,
            )
            self.assertEqual(sim["action"], "Show", bt)
            self.assertLessEqual(sim["font_size"], 28, bt)
            self.assertEqual(sim["beam"], "", bt)
            self.assertEqual(sim["sound"], "", bt)

        # 6) Frascos con calidad visibles y discretos
        sim_flask = simulate_drop_in_filter(
            txt_end, item_class="Life Flasks", base_type="Gargantuan Life Flask", rarity="Normal",
            quality=5, ilvl=75, area_level=79,
        )
        self.assertEqual(sim_flask["action"], "Show")
        self.assertLessEqual(sim_flask["font_size"], 29)
        self.assertEqual(sim_flask["beam"], "")
        self.assertEqual(sim_flask["sound"], "")

        # 7) Perfil uber: mantiene Bauble/Prism/Magic Jewel, oculta gema obsoleta Lv14 y Lesser Rune
        cfg_uber = FilterConfig()
        cfg_uber.apply_preset("uber")
        txt_uber = generate_poe2_loot_filter(shadow, config=cfg_uber)
        for bt in ("Glassblower's Bauble", "Gemcutter's Prism"):
            self.assertEqual(
                simulate_drop_in_filter(
                    txt_uber, item_class="Stackable Currency", base_type=bt, rarity="Normal", area_level=79,
                )["action"],
                "Show",
                bt,
            )
        self.assertEqual(
            simulate_drop_in_filter(
                txt_uber, item_class="Jewels", base_type="Ruby", rarity="Magic", ilvl=50, area_level=79,
            )["action"],
            "Show",
        )
        self.assertEqual(
            simulate_drop_in_filter(
                txt_uber, item_class="Uncut Skill Gems", base_type="Uncut Skill Gem", rarity="Normal",
                gem_level=14, area_level=79,
            )["action"],
            "Hide",
        )
        self.assertEqual(
            simulate_drop_in_filter(
                txt_uber, item_class="Augment", base_type="Lesser Iron Rune", rarity="Normal",
                ilvl=75, area_level=79,
            )["action"],
            "Hide",
        )

    def test_v260_weapon_set_passive_tree_support(self) -> None:
        from PySide6.QtWidgets import QApplication
        from poe2_companion.icon_manager import IconManager
        from poe2_companion.mobalytics_importer import (
            _collect_passive_tree,
            build_from_webview_capture,
            export_pob2_code,
            parse_pob2_code,
        )
        from poe2_companion.models import BuildGuide, BuildStage, CharacterState
        from poe2_companion.tree_data import PassiveNode, PassiveTreeGraph
        from poe2_companion.ui_tree_viewer import PassiveTreeViewerWidget

        # 1) BuildStage round-trip
        st = BuildStage(
            name="Endgame",
            weapon_set1_nodes=[10, 11, 10],
            weapon_set2_nodes=[20, 21],
        )
        rt_st = BuildStage.from_dict(st.to_dict())
        self.assertEqual(rt_st.weapon_set1_nodes, [10, 11])
        self.assertEqual(rt_st.weapon_set2_nodes, [20, 21])

        # 2) Mobalytics _collect_passive_tree: legacy 2-arg + separated 3-arg
        pt = {
            "mainTree": {"selectedSlugs": ["node-100", "node-101"]},
            "ascendancyTree": {"selectedSlugs": ["node-200"]},
            "set1Tree": {"selectedSlugs": ["node-100", "node-301", "node-302"]},
            "set2Tree": {"selectedSlugs": ["node-101", "node-301", "node-401"]},
        }
        legacy_out: list[str] = []
        _collect_passive_tree(pt, legacy_out)
        self.assertEqual(len(legacy_out), 1)
        self.assertIn("301", legacy_out[0])
        self.assertIn("401", legacy_out[0])

        ws_out: dict[str, list[str]] = {}
        _collect_passive_tree(pt, [], weapon_sets_out=ws_out)
        self.assertEqual(ws_out["set1"], ["301", "302"])
        self.assertEqual(ws_out["set2"], ["401"])

        # 3) build_from_webview_capture preserves Nodos Arma 1/2 IDs
        payload = {
            "title": "Dual Set Shadow",
            "class_name": "Shadow",
            "ascendancy": "Infiltrator",
            "captured_stages": [
                {
                    "variant_name": "Endgame",
                    "passives": [
                        "Nodos Árbol IDs: 100, 101, 301, 401",
                        "Nodos Arma 1 IDs: 301",
                        "Nodos Arma 2 IDs: 401",
                    ],
                }
            ],
        }
        cap_guide = build_from_webview_capture(payload)
        self.assertEqual(cap_guide.stages[0].weapon_set1_nodes, [301])
        self.assertEqual(cap_guide.stages[0].weapon_set2_nodes, [401])

        # 4) PoB2 XML <WeaponSet1> / <WeaponSet2> export -> import round-trip
        pob_src = BuildGuide(
            title="PoB WS Test",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[
                BuildStage(
                    name="Mapping",
                    passives=["Nodos Árbol IDs: 100, 101"],
                    weapon_set1_nodes=[301, 302],
                    weapon_set2_nodes=[401],
                )
            ],
        )
        pob_code = export_pob2_code(pob_src)
        pob_rt = parse_pob2_code(pob_code)
        self.assertEqual(pob_rt.stages[0].weapon_set1_nodes, [301, 302])
        self.assertEqual(pob_rt.stages[0].weapon_set2_nodes, [401])

        # 5) Grafo sintético: rutas de Arma 1 y Arma 2 nunca cruzan el conjunto opuesto
        tg = PassiveTreeGraph()
        tg.loaded = True
        tg.orbit_radii = [0, 82, 162]
        def _add_node(nid: int, name: str, x: float, y: float, nbrs: list[int], start: list[str] | None = None, notable: bool = False) -> None:
            tg.nodes[nid] = PassiveNode(
                node_id=nid, string_id=f"n_{nid}", name=name, x=x, y=y,
                is_notable=notable, classes_start=list(start or []), neighbors=list(nbrs),
            )
            tg.graph.add_node(nid)
            for nb in nbrs:
                tg.graph.add_edge(nid, nb)
                tg.connector_by_pair[(min(nid, nb), max(nid, nb))] = (min(nid, nb), max(nid, nb), 0)
            if start:
                for c in start:
                    tg.class_start_nodes[c.lower()] = nid

        _add_node(1, "Start", 0, 0, [2], start=["Shadow"])
        _add_node(2, "Base Node", 100, 0, [1, 3, 4])
        _add_node(3, "Red Branch", 200, -80, [2, 5], notable=True)
        _add_node(4, "Green Branch", 200, 80, [2, 6], notable=True)
        _add_node(5, "Red Tip", 300, -80, [3], notable=True)
        _add_node(6, "Green Tip", 300, 80, [4], notable=True)

        s1_ids, s2_ids = tg.extract_weapon_set_nodes_from_stage([], [3, 5], [4, 6])
        self.assertEqual(s1_ids, [3, 5])
        self.assertEqual(s2_ids, [4, 6])
        p_ws1 = tg.compute_weapon_set_path({1, 2}, s1_ids, set(s2_ids), "Shadow", "Infiltrator")
        p_ws2 = tg.compute_weapon_set_path({1, 2}, s2_ids, set(s1_ids), "Shadow", "Infiltrator")
        self.assertEqual(set(p_ws1), {3, 5})
        self.assertEqual(set(p_ws2), {4, 6})
        self.assertFalse(set(p_ws1) & set(p_ws2))

        # 6) Offscreen PassiveTreeViewerWidget: estados Rojo/Verde, selector Conjunto y ciclo manual
        app = QApplication.instance() or QApplication([])
        viewer = PassiveTreeViewerWidget(tg, IconManager(tg), on_toggle_stage_passive=lambda _n: None)
        ch = CharacterState(name="Shomla", level=80, manual_allocated_passive_ids=[1, 2])
        bg = BuildGuide(
            title="WS Build",
            class_name="Shadow",
            ascendancy="Infiltrator",
            stages=[
                BuildStage(
                    name="Endgame",
                    passives=["Nodos Árbol IDs: 2, 3, 4, 5, 6"],
                    weapon_set1_nodes=[3, 5],
                    weapon_set2_nodes=[4, 6],
                )
            ],
        )
        viewer.refresh_tree_state(ch, bg, bg.stages[0])
        self.assertEqual(viewer._node_items[3].visual_state, "ws1")
        self.assertEqual(viewer._node_items[4].visual_state, "ws2")
        self.assertEqual(viewer._node_items[2].visual_state, "target_done_teal")
        self.assertIn("Arma 1: 2/24", viewer.lbl_summary.text())
        self.assertIn("Arma 2: 2/24", viewer.lbl_summary.text())

        # Cambiar vista a solo Arma 1 (oculta Verde)
        viewer.cmb_weapon_set_view.setCurrentIndex(viewer.cmb_weapon_set_view.findData("set1"))
        self.assertEqual(viewer._node_items[3].visual_state, "ws1")
        self.assertNotIn(viewer._node_items[4].visual_state, ("ws2", "ws2_alloc"))

        # Cambiar vista a solo Base
        viewer.cmb_weapon_set_view.setCurrentIndex(viewer.cmb_weapon_set_view.findData("base"))
        self.assertNotIn(viewer._node_items[3].visual_state, ("ws1", "ws1_alloc"))
        self.assertNotIn(viewer._node_items[4].visual_state, ("ws2", "ws2_alloc"))

        # Ciclo manual 0 -> 1 -> 2 -> 0 en nodo 2
        viewer.cmb_weapon_set_view.setCurrentIndex(viewer.cmb_weapon_set_view.findData("all"))
        viewer._selected_node_id = 2
        viewer._cycle_selected_weapon_set()
        self.assertIn(2, bg.stages[0].weapon_set1_nodes)
        viewer._cycle_selected_weapon_set()
        self.assertIn(2, bg.stages[0].weapon_set2_nodes)
        self.assertNotIn(2, bg.stages[0].weapon_set1_nodes)
        viewer._cycle_selected_weapon_set()
        self.assertNotIn(2, bg.stages[0].weapon_set2_nodes)
        viewer.deleteLater()


if __name__ == "__main__":
    unittest.main()
