from __future__ import annotations

import copy
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Optional

from .log_watcher import detect_default_client_txt
from .models import BuildGuide, BuildStage, CharacterState, SkillGroup
from .secret_storage import protect_secret, unprotect_secret


def _resolve_data_dir() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        portable_data = exe_dir / "data"
        try:
            portable_data.mkdir(parents=True, exist_ok=True)
            probe = portable_data / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return portable_data
        except OSError:
            local_app = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
            return local_app / "PoE2Companion" / "data"
    return Path(__file__).resolve().parent.parent / "data"


BASE_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
DATA_DIR = _resolve_data_dir()
SETTINGS_FILE = DATA_DIR / "settings.json"
BUILDS_FILE = DATA_DIR / "builds.json"
CHARACTERS_FILE = DATA_DIR / "characters.json"
CATALOG_CACHE_FILE = DATA_DIR / "trade_catalog_cache.json"
CRAFTING_PROJECTS_FILE = DATA_DIR / "crafting_projects.json"
SESSION_HISTORY_FILE = DATA_DIR / "session_history.json"
FILTER_CONFIG_FILE = DATA_DIR / "filter_config.json"


_DATA_DIR_READY: bool = False
_LAST_DPAPI_PAIR: tuple[str, str] = ("", "")


def _is_valid_tree_json(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        if path.stat().st_size < 100_000:
            return False
        data = json.loads(path.read_text(encoding="utf-8"))
        return (
            isinstance(data, dict)
            and data.get("version") == "1_0_v3"
            and bool(data.get("nodes"))
            and bool(data.get("sprites"))
        )
    except Exception:
        return False


def ensure_data_dir() -> None:
    global _DATA_DIR_READY
    if _DATA_DIR_READY and DATA_DIR.is_dir():
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if getattr(sys, "frozen", False):
        seed_dir = Path(getattr(sys, "_MEIPASS", BASE_DIR)) / "seed_data"
        if seed_dir.is_dir():
            tree_src = seed_dir / "poe2_tree_1_0_v3.json"
            tree_dst = DATA_DIR / "poe2_tree_1_0_v3.json"
            if tree_src.is_file() and not _is_valid_tree_json(tree_dst):
                try:
                    shutil.copy2(tree_src, tree_dst)
                except OSError:
                    pass
            for fname in ("icon_index.json", "trade_catalog_cache.json", "uniques_db.json"):
                src = seed_dir / fname
                dst = DATA_DIR / fname
                if src.is_file() and (not dst.is_file() or dst.stat().st_size < 10):
                    try:
                        shutil.copy2(src, dst)
                    except OSError:
                        pass
            src_assets = seed_dir / "assets"
            dst_assets = DATA_DIR / "assets"
            if src_assets.is_dir():
                for src_fp in src_assets.rglob("*"):
                    if not src_fp.is_file():
                        continue
                    rel = src_fp.relative_to(src_assets)
                    dst_fp = dst_assets / rel
                    try:
                        needs_copy = (not dst_fp.is_file()) or (dst_fp.stat().st_size < 100)
                        if needs_copy:
                            dst_fp.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(src_fp, dst_fp)
                    except OSError:
                        pass
    _DATA_DIR_READY = True


DEFAULT_SETTINGS: dict[str, Any] = {
    "client_txt_path": "",
    "active_build_id": "",
    "active_character": "",
    "auto_switch_build_by_character": True,
    "selected_league": "Conquerors of Wraeclast",
    "overlay_visible": True,
    "overlay_opacity": 0.90,
    "overlay_x": 30,
    "overlay_y": 80,
    "overlay_click_through": False,
    "app_overlay_always_on_top": True,
    "app_overlay_mode": "floating",
    "app_overlay_opacity": 1.0,
    "app_floating_rect": [],
    "app_normal_rect": [],
    "overlay_width": 0,
    "overlay_height": 0,
    "overlay_locked": False,
    "overlay_hover_fade": True,
    "overlay_auto_hide_on_blur": False,
    "full_app_hotkey": "Alt+P",
    "palette_hotkey": "Ctrl+K",
    "start_minimized_to_overlay": False,
    "show_progression_toasts": True,
    "price_check_hotkey": "F9",
    "equip_register_hotkey": "F10",
    "hideout_hotkey": "F5",
    "auto_log_f9_loot_to_session": False,
    "update_feed_url": "Llomla/poe2-companion",
    "auto_check_updates": True,
    "auto_hover_ocr": True,
    "auto_close_with_poe2": False,
    "minimize_to_tray_on_close": True,
    "trade_whisper_sound": True,
    "app_sound_volume": 75,
    "onboarding_completed": False,
    "overlay_sections": {
        "stage_bar": True,
        "next_passive": True,
        "tabs_body": True,
        "farming_strip": True,
    },
    "market_watchlist": [],
    "ignored_characters": [],
    "upgrade_popup_pos": [],
    "price_toast_pos": [],
    "whisper_popup_pos": [],
    "waystone_popup_pos": [],
    "pending_client_txt_cleanup": False,
    "client_txt_warn_dismissed_date": "",
}


def load_settings() -> dict[str, Any]:
    ensure_data_dir()
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    recovered_from_bak = False
    parse_failed = False
    if SETTINGS_FILE.is_file():
        try:
            loaded = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                loaded_secs = loaded.get("overlay_sections")
                settings.update(loaded)
                if isinstance(loaded_secs, dict):
                    merged_secs = copy.deepcopy(DEFAULT_SETTINGS.get("overlay_sections", {}))
                    merged_secs.update(loaded_secs)
                    settings["overlay_sections"] = merged_secs
        except Exception:
            parse_failed = True
    if parse_failed:
        bak = SETTINGS_FILE.with_suffix(".json.bak")
        if bak.is_file():
            try:
                loaded = json.loads(bak.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    loaded_secs = loaded.get("overlay_sections")
                    settings.update(loaded)
                    if isinstance(loaded_secs, dict):
                        merged_secs = copy.deepcopy(DEFAULT_SETTINGS.get("overlay_sections", {}))
                        merged_secs.update(loaded_secs)
                        settings["overlay_sections"] = merged_secs
                    recovered_from_bak = True
            except Exception:
                pass

    # Migración: versiones anteriores guardaban el POESESSID en texto plano.
    legacy_plain = str(settings.pop("poesessid", "") or "").strip()
    protected = str(settings.get("poesessid_protected", "") or "").strip()
    session_id = unprotect_secret(protected) if protected else ""

    if not session_id and legacy_plain:
        session_id = legacy_plain
        protected = protect_secret(session_id)
        settings["poesessid_protected"] = protected
        # Reescribimos el archivo en cuanto detectamos el secreto sin cifrar.
        save_settings({**settings, "poesessid": session_id})

    if protected and not session_id:
        settings.pop("poesessid_protected", None)

    if not settings.get("client_txt_path"):
        settings["client_txt_path"] = detect_default_client_txt()

    if not str(settings.get("update_feed_url") or "").strip():
        settings["update_feed_url"] = "Llomla/poe2-companion"

    # Migración única de rendimiento: pasar del default legacy 0.94 (WS_EX_LAYERED lento) a 1.0 (máx. FPS).
    if not settings.get("perf_opacity_migrated_v1"):
        settings["perf_opacity_migrated_v1"] = True
        try:
            cur_op = float(settings.get("app_overlay_opacity", 1.0))
        except (TypeError, ValueError):
            cur_op = 1.0
        if abs(cur_op - 0.94) < 0.001:
            settings["app_overlay_opacity"] = 1.0
        if not parse_failed or recovered_from_bak:
            _atomic_write_json(
                SETTINGS_FILE,
                {**{k: v for k, v in settings.items() if k != "poesessid"}},
                create_backup=(not parse_failed),
            )

    # En memoria se expone el valor descifrado; en disco solo queda el blob DPAPI.
    global _LAST_DPAPI_PAIR
    _LAST_DPAPI_PAIR = (protected, session_id) if (protected and session_id) else ("", "")
    settings["poesessid"] = session_id
    return settings


def save_settings(settings: dict[str, Any]) -> None:
    global _LAST_DPAPI_PAIR
    ensure_data_dir()
    safe_settings = dict(settings)
    has_plain_key = "poesessid" in settings
    plain_session = str(safe_settings.pop("poesessid", "") or "").strip()
    protected = str(safe_settings.get("poesessid_protected", "") or "").strip()

    if plain_session:
        if _LAST_DPAPI_PAIR == (protected, plain_session) and protected:
            pass  # Caché válida: evita llamada DPAPI en cada slider/save
        elif not protected or unprotect_secret(protected) != plain_session:
            protected = protect_secret(plain_session)
        if protected:
            settings["poesessid_protected"] = protected
            _LAST_DPAPI_PAIR = (protected, plain_session)
        else:
            settings.pop("poesessid_protected", None)
            _LAST_DPAPI_PAIR = ("", "")
    elif has_plain_key:
        protected = ""
        settings.pop("poesessid_protected", None)
        _LAST_DPAPI_PAIR = ("", "")
    elif protected:
        cached_ok = (_LAST_DPAPI_PAIR[0] == protected and bool(_LAST_DPAPI_PAIR[1]))
        if not cached_ok:
            dec = unprotect_secret(protected)
            if dec:
                _LAST_DPAPI_PAIR = (protected, dec)
            else:
                protected = ""
                settings.pop("poesessid_protected", None)
                _LAST_DPAPI_PAIR = ("", "")

    if protected:
        safe_settings["poesessid_protected"] = protected
    else:
        safe_settings.pop("poesessid_protected", None)

    _atomic_write_json(SETTINGS_FILE, safe_settings)


def create_default_user_builds(known_char_names: Optional[set[str]] = None) -> list[BuildGuide]:
    """Crea las 2 builds iniciales (vinculando Llomla/Shomla solo si existen en este PC)."""
    names_low = {n.lower() for n in (known_char_names or set())}
    druid_char = "Llomla" if "llomla" in names_low else ""
    shadow_char = "Shomla" if "shomla" in names_low else ""

    bear_druid = BuildGuide(
        title="Bear Druid - League Starter to Endgame",
        source_url="https://mobalytics.gg/poe-2/builds/bear-druid-build-league-starter-to-endgame",
        author="Mobalytics PoE 2",
        class_name="Druid",
        ascendancy="Shaman",
        assigned_character=druid_char,
        combo_rotation=[
            "🧹 Limpieza de Mapas (Mapping): Ferocious Roar (llena tu Rage al instante) → activa Walking Calamity (endgame) → mantén presionado Rampage para arrollar pantallas enteras.",
            "👹 Combo contra Jefes (Single-Target): Coloca Shockwave Totem → carga Rage con 2-3 golpes de Maul (o Ferocious Roar) → descarga Furious Slam empoderado para crear Jagged Ground gigante (el tótem detonará ondas extra sobre el suelo dentado).",
            "🛡️ Supervivencia en Combate: Mantén Rage siempre alto; con Shaman generas Rage pasivo continuo y conviertes parte del daño recibido mientras arrollas.",
        ],
        quest_choices=[
            "🏺 Acto 2 — Valley of the Titans (Altar de Reliquias): Elige '+30% increased Charm Charges gained' (cargas de talismán anti-stun/anti-freeze constantes en melee; se puede cambiar volviendo al altar).",
            "🧪 Acto 3 — The Venom Crypts (Poción de Servi — ¡PERMANENTE!): Elige '+30% increased Elemental Ailment Threshold' (reduce congelamientos/shocks; como Oso ya tienes alto Stun Threshold por Fuerza/Vida). Si sufres falta de maná en campaña y no llevas Mana Leech, '+25% Mana Regeneration Rate' también es viable.",
            "⚖️ Acto 4 — Abandoned Prison (Goddess of Justice): Elige '+30% increased Life Recovery from Flasks' para máxima curación de emergencia en combate cuerpo a cuerpo.",
            "🗿 Acto 4 — Halls of the Dead (3 Tatuajes Ancestrales): Prioriza las Resistencias Elementales que te falten para llegar al 75% (+5% Fire / Cold / Lightning Res) o '+5 Strength' si ya tienes resistencias al tope.",
        ],
        ascendancy_order=[
            "1ra Prueba (Acto 2 — Trial of the Sekhemas): Druidic Champion → Furious Wellspring (generación automática e imparable de Rage).",
            "2da Prueba (Acto 3 — The Temple of Chaos): Reactive Growth (mitigación elemental adaptativa enorme contra golpes consecutivos).",
            "3ra Prueba (Acto 4 / Interludio): Sacred Flow (+Spirit libre y regeneración para sostener Herald of Ash + reservas).",
            "4ta Prueba (Endgame): Avatar of Evolution (máximo escalado defensivo y físico/elemental en mapas T15+).",
        ],
        key_mechanics=[
            "🔥 Motor de Rage (Furious Wellspring): Elimina la pérdida natural de Rage y regenera Rage constantemente; por eso tus Slams siempre salen potenciados al máximo y Rampage dura muchísimo más.",
            "🪨 Sinergia Jagged Ground + Shockwave Totem: Furious Slam deja suelo dentado (Jagged Ground); cada pulso de tu Shockwave Totem sobre ese suelo provoca erupciones secundarias que derriten jefes.",
            "⚔️ Escalado de Daño: Toda tu build escala con un arma de alto Physical Damage base y '+1/+2 to Level of all Melee Skills' más Fuerza y Armour en todas las piezas.",
        ],
        stages=[
            BuildStage(
                name="Acto 1: Inicio e Cambio a Oso (Niveles 1 - 15)",
                min_level=1,
                max_level=15,
                act_or_zones=["Act 1", "Clearfell", "Ogham"],
                passives=[
                    "Smash",
                    "Devoted Protector",
                    "Relentless",
                    "Bono clave Acto 1: +30 Spirit en Freythorn y +4 Pasivas (Hunting Grounds + Ogham Farmlands)",
                ],
                skills=[
                    SkillGroup(
                        main_skill="Maul (Generador de Rage en forma de Oso)",
                        supports=["Rapid Attacks / Martial Tempo", "Brutality"],
                        notes="Úsalo para cargar Rage rápido antes de descargar slams.",
                    ),
                    SkillGroup(
                        main_skill="Furious Slam (Daño en área + Jagged Ground)",
                        supports=["Magnified Area", "Melee Physical Damage"],
                        notes="Gasta Rage para agrandar la onda expansiva y dejar Jagged Ground.",
                    ),
                    SkillGroup(
                        main_skill="Shockwave Totem (Apoyo en jefes)",
                        supports=["Faster Attacks"],
                        notes="Golpea sobre el Jagged Ground de Furious Slam para daño extra constante.",
                    ),
                ],
                gear_notes=[
                    "Prioriza arma con alto Physical Damage base cada 4-5 niveles",
                    "Piezas de Armour + Maximum Life y botas con Movement Speed",
                    "Cold Resistance para el jefe final del Acto 1 (Count Geonor)",
                ],
                unique_items=["Goldrim", "Wanderlust"],
                gameplay_notes="Empieza con hechizos básicos hasta Nv.6 y pásate fijo a Oso en cuanto tengas Maul + Shockwave Totem + Furious Slam.",
            ),
            BuildStage(
                name="Actos 2 a 4: Progresión y Rampage (Niveles 16 - 55)",
                min_level=16,
                max_level=55,
                act_or_zones=["Act 2", "Act 3", "Act 4", "Chimeral Wetlands", "Jungle Ruins"],
                passives=[
                    "Furious Wellspring",
                    "Swift Claw",
                    "Piercing Claw",
                    "Battle Fever",
                    "Hidden Forms",
                    "Radial Force",
                    "Anger Management",
                ],
                skills=[
                    SkillGroup(
                        main_skill="Rampage (Limpieza veloz en carga)",
                        supports=["Magnified Area", "Melee Physical Damage", "Brutality"],
                        notes="Consume Rage por segundo mientras arrollas grupos enteros.",
                    ),
                    SkillGroup(
                        main_skill="Furious Slam (Combo y Burst Single-Target)",
                        supports=["Melee Physical Damage", "Heavy Swing / Ruthless", "Magnified Area"],
                    ),
                    SkillGroup(
                        main_skill="Maul",
                        supports=["Rapid Attacks", "Life Leech", "Rage"],
                    ),
                    SkillGroup(
                        main_skill="Ferocious Roar (Warcry)",
                        supports=["Cooldown Recovery"],
                        notes="Rellena tu Rage al instante y potencia tus siguientes slams.",
                    ),
                ],
                gear_notes=[
                    "Stackear Armour alto + Maximum Life en casco, pecho, guantes y escudo/arma",
                    "Mantener Resistencias Elementales altas (penalización por cada Acto)",
                    "Botas con 20-25%+ Movement Speed",
                ],
                unique_items=["Belt of the Deceiver", "Defiance of Destiny"],
                gameplay_notes="En Chimeral Wetlands derrota a Xyclucian para tu 2da Ascendencia (Trial of Chaos) y en The Azak Bog reclama los +30 Spirit de Ignagduk.",
            ),
            BuildStage(
                name="Endgame: Walking Calamity & Tank Bear (Nivel 56 - 100)",
                min_level=56,
                max_level=100,
                act_or_zones=["Interlude", "Endgame"],
                passives=[
                    "Furious Wellspring",
                    "Reactive Growth",
                    "Avatar of Evolution",
                    "Sacred Flow",
                    "Hidden Forms",
                    "Resilient Soul",
                    "Ignore Pain",
                    "Unforgiving",
                ],
                skills=[
                    SkillGroup(
                        main_skill="Rampage (5-6 Sockets)",
                        supports=["Magnified Area", "Brutality", "Melee Physical Damage", "Close Combat"],
                    ),
                    SkillGroup(
                        main_skill="Walking Calamity",
                        supports=["Magnified Area", "Fire Penetration / Elemental Focus"],
                        notes="Lluvia continua de meteoros mientras avanzas con Rampage.",
                    ),
                    SkillGroup(
                        main_skill="Herald of Ash + Ferocious Roar",
                        supports=["Magnified Area"],
                    ),
                ],
                gear_notes=[
                    "Capear Resistencias Elementales al 75%+ y subir Chaos Resistance",
                    "Pecho y joyería con gran Armour, Maximum Life y Regeneración/Recoup",
                    "Amuleto Defiance of Destiny ideal para ser casi inmortal en mapas altos",
                ],
                unique_items=["Defiance of Destiny", "Ingenuity", "Morior Invictus", "Headhunter"],
                gameplay_notes="Puedes abrir el link original con '🌐 Capturar desde URL Fuente' en Mis Builds para sincronizar cualquier cambio reciente del autor.",
            ),
        ],
    )

    shadow_eclipse = BuildGuide(
        title="SiahZ's Perma Eclipse Shadow (Assassin)",
        source_url="https://mobalytics.gg/poe-2/profile/siahz/builds/siahz-s-perma-eclipse-shadow-league-starter",
        author="SiahZ",
        class_name="Shadow",
        ascendancy="Assassin",
        assigned_character=shadow_char,
        combo_rotation=[
            "🌑 Bucle Perma-Eclipse (100% Uptime): Usa Blade of Night + Grim Bargain para soltar y recoger Remnants de Darkness → activa Eclipse en cuanto tengas Darkness (mientras Eclipse está activo, TODOS tus golpes cuentan como Ambush con crítico explosivo).",
            "🧹 Limpieza en Cadena (Shatter AoE): Con Eclipse activo + Herald of Ice + Crescent Daggers (conversión a Cold), entra con Conceal/ataque rápido: el primer crítico congela y Herald of Ice hace explotar toda la pantalla.",
            "👹 Burst contra Jefes: Pre-carga Darkness → activa Assassin's Mark (Marked for Death) → entra en Eclipse y descarga ataques rápidos para disparar Bloodstalker continuamente.",
        ],
        quest_choices=[
            "🏺 Acto 2 — Valley of the Titans (Altar de Reliquias): Elige '+30% increased Charm Charges gained' (vital para activar talismanes defensivos automáticos contra congelación y sangrado).",
            "🧪 Acto 3 — The Venom Crypts (Poción de Servi — ¡PERMANENTE!): Elige '+25% increased Stun Threshold' o '+30% Elemental Ailment Threshold' (como Shadow de vida/ES moderada evita que te encadenen micro-stuns; si vas justo de maná antes de endgame, Mana Regen ayuda pero en endgame el robo/recarga lo cubre).",
            "⚖️ Acto 4 — Abandoned Prison (Goddess of Justice): Elige '+30% increased Life Recovery from Flasks' para recuperarte al instante entre esquivas.",
            "🗿 Acto 4 — Halls of the Dead (3 Tatuajes Ancestrales): Prioriza Resistencias Elementales faltantes (+5% Res) o '+5 Dexterity / Intelligence' para cumplir requisitos altos de dagas y gemas.",
        ],
        ascendancy_order=[
            "1ra Prueba (Acto 2 — Trial of the Sekhemas): First Blood (otorga Bloodstalker, tu proc principal de daño desde temprano).",
            "2da Prueba (Acto 3 — The Temple of Chaos): Marked for Death (otorga Assassin's Mark sin coste para reventar raros y jefes con crítico).",
            "3ra Prueba (Acto 4 / Interludio): Prospero's Blade o Dark Fortune (generación extra de Darkness por segundo para sostener Eclipse sin huecos).",
            "4ta Prueba (Endgame): Completa Dark Fortune + Prospero's Blade para máximo confort de Darkness y recompensas de jefes.",
        ],
        key_mechanics=[
            "🌒 ¿Por qué 'Perma Eclipse'?: Normalmente Ambush solo potencia tu primer golpe desde sigilo. Eclipse hace que TODOS tus golpes cuenten como Ambush y que tus sombras no expiren; con Cooldown Recovery + generación de Darkness logras mantener Eclipse prácticamente permanente.",
            "❄️ Transición a Crescent Daggers (Cold): En cuanto caigan Crescent Daggers (Acto 2/3+), convierten tu daño físico a Cold; sumado a tu altísimo Critical Hit Chance de Assassin, congelas todo y activas las explosiones en cadena de Herald of Ice.",
            "🛡️ Defensa Recomendada por SiahZ: No vayas a Evasion pura en campaña (un golpe que pase te mata); usa bases híbridas Armour/Energy Shield o Evasion/Energy Shield con Vida y 75% Resistencias.",
        ],
        stages=[
            BuildStage(
                name="Acto 1 - Inicio Campaña (Niveles 1 - 21)",
                min_level=1,
                max_level=21,
                act_or_zones=["Act 1", "Act 2", "Clearfell"],
                passives=[
                    "Agile Succession",
                    "Crashing Wave",
                    "Essence of the Mountain",
                    "Defensa temprana: Nodos híbridos de Armour / Energy Shield o Evasion + Life",
                ],
                skills=[
                    SkillGroup(
                        main_skill="Viper Strike / Ethereal Knives (Leveling temprano)",
                        supports=["Rapid Attacks / Faster Projectiles", "Added Cold / Physical"],
                        notes="Habilidades puente hasta activar el bucle completo de Darkness y Eclipse.",
                    ),
                    SkillGroup(
                        main_skill="Conceal / Shroud",
                        supports=["Cooldown Recovery"],
                        notes="Movilidad defensiva y preparación de golpes Ambush.",
                    ),
                ],
                gear_notes=[
                    "Dagas rápidas con buen daño base físico/frío",
                    "Priorizar equipo híbrido Armour / Energy Shield en niveles bajos (evasión pura se siente frágil al inicio)",
                    "Botas con Movement Speed y anillos de resistencias",
                ],
                unique_items=["Goldrim", "Wanderlust"],
                gameplay_notes="Consigue tu 1ra Ascendencia (Assassin) en Acto 2 (Traitor's Passage -> Trial of the Sekhemas) para tomar First Blood (Bloodstalker).",
            ),
            BuildStage(
                name="Transición a Perma Eclipse & Assassin (Niveles 22 - 54)",
                min_level=22,
                max_level=54,
                act_or_zones=["Act 2", "Act 3", "Act 4", "Mawdun Quarry"],
                passives=[
                    "First Blood",
                    "Marked for Death",
                    "Essence of the Mountain",
                    "Crashing Wave",
                    "Moment of Truth",
                    "Storm Surge",
                    "Immortal Thirst",
                ],
                skills=[
                    SkillGroup(
                        main_skill="Blade of Night + Grim Bargain (Motor de Darkness)",
                        supports=["Cooldown Recovery", "Inner Rage"],
                        notes="Recoge remnants para mantener Darkness alto y casi 100% uptime de Eclipse.",
                    ),
                    SkillGroup(
                        main_skill="Eclipse (Buff central: todos tus golpes cuentan como Ambush)",
                        supports=["Cooldown Recovery"],
                        notes="Mientras Eclipse está activo tus sombras no expiran y el daño explosivo se multiplica.",
                    ),
                    SkillGroup(
                        main_skill="Bloodstalker (Trigger de Ascendencia)",
                        supports=["Biting Frost", "Critical Damage"],
                    ),
                    SkillGroup(
                        main_skill="Conceal",
                        supports=["Cooldown Recovery"],
                    ),
                ],
                gear_notes=[
                    "Buscar Crescent Daggers (convierten daño físico a Cold para activar shatters)",
                    "Aumentar Critical Strike Chance base en ambas dagas",
                    "Mantener defensas híbridas + Resistencias al día en Actos 2 y 3",
                ],
                unique_items=["Berek's Grip", "Beacon of Azis"],
                gameplay_notes="Con Crescent Daggers ya puedes integrar conversión a frío para preparar explosiones en área con Herald of Ice.",
            ),
            BuildStage(
                name="Endgame: Cold Conversion & Herald of Ice Shatter (Nivel 55 - 100)",
                min_level=55,
                max_level=100,
                act_or_zones=["Interlude", "Endgame"],
                passives=[
                    "First Blood",
                    "Marked for Death",
                    "Prospero's Blade",
                    "Dark Fortune",
                    "The Power Within",
                    "Moment of Truth",
                    "Spell Haste",
                    "Distracted Target",
                ],
                skills=[
                    SkillGroup(
                        main_skill="Blade of Night + Eclipse (100% Uptime Perma-Ambush)",
                        supports=["Cooldown Recovery", "Inner Rage", "Biting Frost"],
                    ),
                    SkillGroup(
                        main_skill="Bloodstalker",
                        supports=["Biting Frost", "Critical Damage", "Cold Penetration"],
                    ),
                    SkillGroup(
                        main_skill="Herald of Ice (Explosiones AoE en cadena)",
                        supports=["Magnified Area", "Deadly Herald", "Cold Mastery"],
                        notes="Limpia pantallas enteras al congelar con Crescent Daggers.",
                    ),
                ],
                gear_notes=[
                    "Doble Crescent Dagger de alto DPS físico/frío + Critical Chance + Attack Speed",
                    "Guantes, anillos y amuleto con Flat Cold/Physical Damage, Crit Bonus y Resistencias",
                    "Asegurar Spirit suficiente (100 Spirit de campaña) para sostener Herald of Ice y reservas",
                ],
                unique_items=["Astramentis", "Ingenuity", "Headhunter", "Pandemonius"],
                gameplay_notes="Usa '🌐 Capturar desde URL Fuente' en la pestaña Mis Builds si quieres traer variantes exactas adicionales del perfil de SiahZ en Mobalytics.",
            ),
        ],
    )

    return [bear_druid, shadow_eclipse]


def load_builds(
    default_char: str = "", default_asc: str = "", known_char_names: Optional[set[str]] = None
) -> list[BuildGuide]:
    ensure_data_dir()

    def _parse_builds_file(path: Path) -> list[BuildGuide]:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        return [BuildGuide.from_dict(b) for b in raw if isinstance(b, dict)]

    builds: list[BuildGuide] = []
    loaded_from_backup = False
    parse_failed = False
    if BUILDS_FILE.is_file():
        try:
            builds = _parse_builds_file(BUILDS_FILE)
        except Exception:
            parse_failed = True
            # Intentar backup automático solo si el archivo principal se corrompió.
            bak = BUILDS_FILE.with_suffix(".json.bak")
            if bak.is_file():
                try:
                    builds = _parse_builds_file(bak)
                    loaded_from_backup = bool(builds)
                except Exception:
                    builds = []

    if builds:
        # Si recuperamos desde .bak, restaurar el archivo principal sin pisar el .bak bueno.
        if loaded_from_backup:
            try:
                _atomic_write_json(BUILDS_FILE, [b.to_dict() for b in builds], create_backup=False)
            except Exception:
                pass
        defaults_by_slug = {
            "bear-druid": create_default_user_builds(known_char_names)[0],
            "perma-eclipse-shadow": create_default_user_builds(known_char_names)[1],
        }
        enriched = False
        for b in builds:
            u_low = (b.source_url + " " + b.title).lower()
            ref = (
                defaults_by_slug["bear-druid"]
                if ("bear-druid" in u_low or "bear druid" in u_low)
                else (
                    defaults_by_slug["perma-eclipse-shadow"]
                    if ("perma-eclipse" in u_low or "perma eclipse" in u_low)
                    else None
                )
            )
            if ref is not None:
                if not b.combo_rotation:
                    b.combo_rotation = list(ref.combo_rotation)
                    enriched = True
                if not b.quest_choices:
                    b.quest_choices = list(ref.quest_choices)
                    enriched = True
                if not b.ascendancy_order:
                    b.ascendancy_order = list(ref.ascendancy_order)
                    enriched = True
                if not b.key_mechanics:
                    b.key_mechanics = list(ref.key_mechanics)
                    enriched = True
        if enriched:
            save_builds(builds)
        return builds

    # Si existe un builds.json válido pero vacío (ej. usuario borró todas sus builds), NO resucitar desde .bak ni defaults.
    if BUILDS_FILE.is_file():
        if parse_failed:
            bak = BUILDS_FILE.with_suffix(".json.bak")
            if bak.is_file():
                try:
                    recovered = _parse_builds_file(bak)
                    if recovered:
                        _atomic_write_json(BUILDS_FILE, [b.to_dict() for b in recovered], create_backup=False)
                        return recovered
                except Exception:
                    pass
        return []

    defaults = create_default_user_builds(known_char_names=known_char_names)
    save_builds(defaults)
    return defaults


import threading
_WRITE_LOCK = threading.Lock()


def _atomic_write_json(path: Path, payload: Any, create_backup: bool = True, indent: Optional[int] = 2) -> None:
    ensure_data_dir()
    data = json.dumps(payload, indent=indent, ensure_ascii=False)
    bak = path.with_suffix(path.suffix + ".bak")
    with _WRITE_LOCK:
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(data, encoding="utf-8")
        if create_backup and path.is_file():
            try:
                shutil.copy2(path, bak)
            except Exception:
                pass
        tmp.replace(path)


def save_builds(builds: list[BuildGuide]) -> None:
    _atomic_write_json(BUILDS_FILE, [b.to_dict() for b in builds])


def load_characters() -> dict[str, CharacterState]:
    ensure_data_dir()
    out: dict[str, CharacterState] = {}
    parse_failed = False
    if CHARACTERS_FILE.is_file():
        try:
            raw = json.loads(CHARACTERS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if isinstance(v, dict):
                        out[k] = CharacterState.from_dict(v)
        except Exception:
            parse_failed = True
    if parse_failed:
        bak = CHARACTERS_FILE.with_suffix(".json.bak")
        if bak.is_file():
            try:
                raw = json.loads(bak.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        if isinstance(v, dict):
                            out[k] = CharacterState.from_dict(v)
            except Exception:
                pass
    return out


def save_characters(characters: dict[str, CharacterState]) -> None:
    _atomic_write_json(CHARACTERS_FILE, {k: v.to_dict() for k, v in characters.items()})


def load_catalog_cache() -> Optional[dict[str, Any]]:
    if CATALOG_CACHE_FILE.is_file():
        try:
            data = json.loads(CATALOG_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return None


def save_catalog_cache(data: dict[str, Any]) -> None:
    _atomic_write_json(CATALOG_CACHE_FILE, data, create_backup=False, indent=None)


def load_crafting_projects() -> list[dict[str, Any]]:
    ensure_data_dir()
    if CRAFTING_PROJECTS_FILE.is_file():
        try:
            raw = json.loads(CRAFTING_PROJECTS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [
                    entry
                    for entry in raw
                    if isinstance(entry, dict) and isinstance(entry.get("item"), dict)
                ][:25]
        except Exception:
            pass
    return []


def save_crafting_projects(projects: list[dict[str, Any]]) -> None:
    ensure_data_dir()
    cleaned = [
        entry
        for entry in (projects or [])
        if isinstance(entry, dict) and isinstance(entry.get("item"), dict)
    ][:25]
    _atomic_write_json(CRAFTING_PROJECTS_FILE, cleaned)


def load_session_history() -> dict[str, Any]:
    ensure_data_dir()
    if SESSION_HISTORY_FILE.is_file():
        try:
            raw = json.loads(SESSION_HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except Exception:
            pass
    return {}


def save_session_history(data: dict[str, Any]) -> None:
    ensure_data_dir()
    if isinstance(data, dict):
        _atomic_write_json(SESSION_HISTORY_FILE, data)


def load_filter_config(character_name: str = "") -> dict[str, Any]:
    ensure_data_dir()
    if FILTER_CONFIG_FILE.is_file():
        try:
            raw = json.loads(FILTER_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cname = (character_name or "").strip().lower()
                profiles = raw.get("profiles")
                if cname and isinstance(profiles, dict) and isinstance(profiles.get(cname), dict):
                    return dict(profiles[cname])
                base = {k: v for k, v in raw.items() if k != "profiles"}
                return base
        except Exception:
            pass
    return {}


def save_filter_config(data: dict[str, Any], character_name: str = "") -> None:
    ensure_data_dir()
    if not isinstance(data, dict):
        return
    clean_data = {k: v for k, v in data.items() if k != "profiles"}
    cname = (character_name or "").strip().lower()
    existing_raw: dict[str, Any] = {}
    if FILTER_CONFIG_FILE.is_file():
        try:
            parsed = json.loads(FILTER_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                existing_raw = parsed
        except Exception:
            existing_raw = {}
    profiles = existing_raw.get("profiles")
    if not isinstance(profiles, dict):
        profiles = {}
    if cname:
        profiles[cname] = dict(clean_data)
    payload = dict(clean_data)
    if profiles:
        payload["profiles"] = profiles
    _atomic_write_json(FILTER_CONFIG_FILE, payload)


BACKUP_SAFE_FILES: tuple[str, ...] = (
    "builds.json",
    "characters.json",
    "filter_config.json",
    "session_history.json",
    "settings.json",
)


def export_personal_backup_zip(dest_zip_path: Path | str, data_dir: Optional[Path] = None) -> list[str]:
    """Exporta tus datos personales (sin credenciales POESESSID) en un único archivo .zip."""
    import zipfile

    src_dir = Path(data_dir) if data_dir is not None else DATA_DIR
    dest = Path(dest_zip_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    exported: list[str] = []
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in BACKUP_SAFE_FILES:
            fp = src_dir / fname
            if not fp.is_file():
                continue
            if fname == "settings.json":
                try:
                    raw = json.loads(fp.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        raw.pop("poesessid", None)
                        raw.pop("poesessid_protected", None)
                        zf.writestr(fname, json.dumps(raw, ensure_ascii=False, indent=2))
                        exported.append(fname)
                        continue
                except Exception:
                    continue
            zf.write(fp, arcname=fname)
            exported.append(fname)
    return exported


def import_personal_backup_zip(src_zip_path: Path | str, data_dir: Optional[Path] = None) -> list[str]:
    """Restaura un backup .zip personal de forma segura, preservando POESESSID local y rechazando rutas inseguras."""
    import zipfile

    dst_dir = Path(data_dir) if data_dir is not None else DATA_DIR
    dst_dir.mkdir(parents=True, exist_ok=True)
    src = Path(src_zip_path)
    allowed = set(BACKUP_SAFE_FILES)
    restored: list[str] = []
    local_settings_fp = dst_dir / "settings.json"
    preserved_protected = ""
    if local_settings_fp.is_file():
        try:
            cur_s = json.loads(local_settings_fp.read_text(encoding="utf-8"))
            if isinstance(cur_s, dict):
                preserved_protected = str(cur_s.get("poesessid_protected") or "").strip()
        except Exception:
            preserved_protected = ""

    with zipfile.ZipFile(src, "r") as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if ".." in name or name.startswith("/") or name not in allowed:
                continue
            if int(info.file_size or 0) > 10 * 1024 * 1024:
                continue
            payload = zf.read(info.filename)
            if name == "settings.json":
                try:
                    parsed = json.loads(payload.decode("utf-8"))
                    if isinstance(parsed, dict):
                        parsed.pop("poesessid", None)
                        parsed.pop("poesessid_protected", None)
                        if preserved_protected:
                            parsed["poesessid_protected"] = preserved_protected
                        _atomic_write_json(dst_dir / name, parsed)
                        restored.append(name)
                except Exception:
                    continue
            else:
                try:
                    parsed_other = json.loads(payload.decode("utf-8"))
                    _atomic_write_json(dst_dir / name, parsed_other)
                    restored.append(name)
                except Exception:
                    continue
    return restored
