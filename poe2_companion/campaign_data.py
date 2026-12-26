from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ZoneTip:
    zone_name: str
    act: str
    reward_type: str  # "PASSIVES", "SPIRIT", "ASCENDANCY", "RESIST", "STAT", "UTILITY"
    reward_summary: str
    how_to_get: str


# Checklists ligeros por hito, complementarios a los bonos permanentes por zona.
# Se usan en la pestaña de campaña y en recordatorios por nivel; no sustituyen
# a la guía web, solo traen lo accionable al juego.
CAMPAIGN_MILESTONES: list[dict[str, str]] = [
    {"key": "act1:skill_gem", "act": "Act 1", "level": "1-5", "label": "Recoge tu primera gema de habilidad del campamento", "hint": "Habla con los NPC del campamento y equipa la gema principal de la build."},
    {"key": "act1:passive_point", "act": "Act 1", "level": "2", "label": "Gasta tu primer punto pasivo", "hint": "Pulsa /passives y sigue el nodo 'Siguiente paso' del visor 1:1."},
    {"key": "act1:cold_resist", "act": "Act 1", "level": "8-12", "label": "Sube Cold Resistance antes de Geonor", "hint": "Anillos de zafaro y bonus de Clearfell; objetivo 40%+ en Acto 1."},
    {"key": "act2:resist_penalty", "act": "Act 2", "level": "20-30", "label": "Compensa la penalización de resistencias del Acto 2", "hint": "Prioriza Lightning/Fire Resistance antes de Jamanra."},
    {"key": "ascendancy:first_points", "act": "Ascendencia", "level": "22+", "label": "Consigue tus primeros puntos de ascendencia", "hint": "Completa la prueba de ascendencia y elige la ruta indicada en la build."},
    {"key": "maps:resist_cap", "act": "Mapas", "level": "60+", "label": "Resistencias capadas en mapas", "hint": "75% Fire/Cold/Lightning y caos positivo antes de entrar a mapas altos."},
]


# Base de datos de bonos permanentes clave de campaña en Path of Exile 2 (Nombres de zona en inglés como en Client.txt)
CAMPAIGN_ZONE_TIPS: dict[str, ZoneTip] = {
    # ACT 1
    "clearfell": ZoneTip(
        zone_name="Clearfell",
        act="Act 1",
        reward_type="RESIST",
        reward_summary="+10% Cold Resistance (Permanente)",
        how_to_get="Derrota a Beira of the Rotten Pack en el campamento helado al norte/centro de Clearfell.",
    ),
    "hunting grounds": ZoneTip(
        zone_name="Hunting Grounds",
        act="Act 1",
        reward_type="PASSIVES",
        reward_summary="+2 Weapon Set Passive Skill Points",
        how_to_get="Derrota a The Crowbell en Hunting Grounds para obtener el Book of Specialisation.",
    ),
    "freythorn": ZoneTip(
        zone_name="Freythorn",
        act="Act 1",
        reward_type="SPIRIT",
        reward_summary="+30 Maximum Spirit (Permanente)",
        how_to_get="Completa los altares de Ritual y derrota a The King in the Mists (usa Gembloom Skull).",
    ),
    "ogham farmlands": ZoneTip(
        zone_name="Ogham Farmlands",
        act="Act 1",
        reward_type="PASSIVES",
        reward_summary="+2 Weapon Set Passive Skill Points",
        how_to_get="Encuentra el laúd de Una (Una's Lute) en una choza rodeada de cultivos y entrégaselo en el pueblo.",
    ),
    "ogham village": ZoneTip(
        zone_name="Ogham Village",
        act="Act 1",
        reward_type="UTILITY",
        reward_summary="Desbloquea Salvaging Bench",
        how_to_get="Busca las Smithing Tools de Renly en el taller del pueblo.",
    ),
    "ogham manor": ZoneTip(
        zone_name="Ogham Manor",
        act="Act 1",
        reward_type="STAT",
        reward_summary="+20 Maximum Life (Permanente)",
        how_to_get="Derrota al subjefe opcional Candlemass, the Living Rite en el primer piso de Ogham Manor.",
    ),
    # ACT 2
    "traitor's passage": ZoneTip(
        zone_name="Traitor's Passage",
        act="Act 2",
        reward_type="ASCENDANCY",
        reward_summary="Desbloquea 1ra Ascendencia (Trial of the Sekhemas)",
        how_to_get="Derrota a Balbala, the Traitor para conseguir Balbala's Barya.",
    ),
    "trial of the sekhemas": ZoneTip(
        zone_name="Trial of the Sekhemas",
        act="Act 2",
        reward_type="ASCENDANCY",
        reward_summary="+2 Puntos de Ascendencia",
        how_to_get="Completa la prueba de honor y elige o sube tu clase de Ascendencia al final.",
    ),
    "keth": ZoneTip(
        zone_name="Keth",
        act="Act 2",
        reward_type="PASSIVES",
        reward_summary="+2 Weapon Set Passive Skill Points",
        how_to_get="Derrota a Kabala, Constrictor Queen en Keth.",
    ),
    "valley of the titans": ZoneTip(
        zone_name="Valley of the Titans",
        act="Act 2",
        reward_type="STAT",
        reward_summary="Bono Permanente de Reliquia (Charm / Mana)",
        how_to_get="Coloca las dos reliquias (Keth + Bone Pits) en el altar del medallón.",
    ),
    "deshar": ZoneTip(
        zone_name="Deshar",
        act="Act 2",
        reward_type="PASSIVES",
        reward_summary="+2 Weapon Set Passive Skill Points",
        how_to_get="Busca el cuerpo del guerrero caído con la Final Letter y entrégasela a Shambrin en la caravana.",
    ),
    "the spires of deshar": ZoneTip(
        zone_name="The Spires of Deshar",
        act="Act 2",
        reward_type="RESIST",
        reward_summary="+10% Lightning Resistance (Permanente)",
        how_to_get="Interactúa con el santuario de Sisters of Garukhan.",
    ),
    # ACT 3
    "jungle ruins": ZoneTip(
        zone_name="Jungle Ruins",
        act="Act 3",
        reward_type="PASSIVES",
        reward_summary="+2 Weapon Set Passive Skill Points",
        how_to_get="Derrota al gorila gigante Mighty Silverfist en Jungle Ruins.",
    ),
    "the venom crypts": ZoneTip(
        zone_name="The Venom Crypts",
        act="Act 3",
        reward_type="STAT",
        reward_summary="Poción Permanente de Servi (Stun / Ailment / Mana Regen)",
        how_to_get="Consigue Corpse Snake Venom y entrégalo a Servi (¡atención: la elección es permanente!).",
    ),
    "chimeral wetlands": ZoneTip(
        zone_name="Chimeral Wetlands",
        act="Act 3",
        reward_type="ASCENDANCY",
        reward_summary="Desbloquea 2da Ascendencia (Trial of Chaos)",
        how_to_get="Derrota a Xyclucian, the Chimera para obtener el Chimeral Inscribed Ultimatum.",
    ),
    "the temple of chaos": ZoneTip(
        zone_name="The Temple of Chaos",
        act="Act 3",
        reward_type="ASCENDANCY",
        reward_summary="+2 Puntos de Ascendencia",
        how_to_get="Completa las salas del Trial of Chaos para desbloquear tu 3er y 4to punto de Ascendencia.",
    ),
    "jiquani's machinarium": ZoneTip(
        zone_name="Jiquani's Machinarium",
        act="Act 3",
        reward_type="RESIST",
        reward_summary="+10% Fire Resistance (Permanente)",
        how_to_get="Usa un Small Soul Core para abrir la sala lateral y derrota a Blackjaw, the Remnant.",
    ),
    "the azak bog": ZoneTip(
        zone_name="The Azak Bog",
        act="Act 3",
        reward_type="SPIRIT",
        reward_summary="+30 Maximum Spirit (Permanente)",
        how_to_get="Enciende las fogatas alrededor y derrota a Ignagduk, the Bog Witch.",
    ),
    "aggorat": ZoneTip(
        zone_name="Aggorat",
        act="Act 3",
        reward_type="PASSIVES",
        reward_summary="+2 Weapon Set Passive Skill Points",
        how_to_get="Consigue el Sacrificial Heart y úsalo con la daga ritual en el altar de Aggorat.",
    ),
    # ACT 4 & INTERLUDES
    "journey's end": ZoneTip(
        zone_name="Journey's End",
        act="Act 4",
        reward_type="PASSIVES",
        reward_summary="+2 Weapon Set Passive Skill Points",
        how_to_get="Derrota al encuentro de Omniphobia para obtener el Book of Specialisation.",
    ),
    "trial of the ancestors": ZoneTip(
        zone_name="Trial of the Ancestors",
        act="Act 4",
        reward_type="PASSIVES",
        reward_summary="+2 Weapon Set Passive Skill Points",
        how_to_get="Derrota a Yama the White y habla con Hinekora.",
    ),
    "abandoned prison": ZoneTip(
        zone_name="Abandoned Prison",
        act="Act 4",
        reward_type="STAT",
        reward_summary="+30% Life o Mana Recovery de Frascos",
        how_to_get="Interactúa con el santuario de Goddess of Justice (se puede cambiar volviendo aquí).",
    ),
    "eye of hinekora": ZoneTip(
        zone_name="Eye of Hinekora",
        act="Act 4",
        reward_type="STAT",
        reward_summary="+5% Maximum Mana (Permanente)",
        how_to_get="Completa el objetivo de Navali's Rest en Eye of Hinekora.",
    ),
    "halls of the dead": ZoneTip(
        zone_name="Halls of the Dead",
        act="Act 4",
        reward_type="RESIST",
        reward_summary="3 Ancestral Tattoos Permanentes (Atributos o Resistencias)",
        how_to_get="Completa las pruebas de Ngamahu, Tasalio y Tawhoa.",
    ),
    "kriar village": ZoneTip(
        zone_name="Kriar Village",
        act="Interlude",
        reward_type="SPIRIT",
        reward_summary="+40 Maximum Spirit (Permanente)",
        how_to_get="Derrota a Lythara, the Wayward Spear en Kriar Village.",
    ),
}


def get_zone_tip(zone_name: str) -> Optional[ZoneTip]:
    if not zone_name:
        return None
    key = zone_name.strip().lower()
    if key in CAMPAIGN_ZONE_TIPS:
        return CAMPAIGN_ZONE_TIPS[key]
    # Búsqueda flexible (ej. "The Aggorat" vs "Aggorat")
    key_no_the = key[4:] if key.startswith("the ") else key
    for k, tip in CAMPAIGN_ZONE_TIPS.items():
        k_no_the = k[4:] if k.startswith("the ") else k
        if key_no_the == k_no_the:
            return tip
    return None


def find_pending_campaign_bonuses_for_zone(
    zone_name: str, completed_keys: set[str]
) -> list[dict[str, str]]:
    """
    Devuelve los bonos permanentes pendientes para la zona indicada.
    Coincide tanto contra CAMPAIGN_ZONE_TIPS como contra las claves guardadas en campaign_completed_keys.
    """
    z = (zone_name or "").strip().lower()
    if not z:
        return []
    z_no_the = z[4:] if z.startswith("the ") else z
    done_low = {str(k or "").strip().lower() for k in (completed_keys or set()) if str(k or "").strip()}
    results: list[dict[str, str]] = []
    for key, tip in CAMPAIGN_ZONE_TIPS.items():
        k_no_the = key[4:] if key.startswith("the ") else key
        if k_no_the in z_no_the or z_no_the == k_no_the:
            if (
                key in done_low
                or k_no_the in done_low
                or tip.zone_name.lower() in done_low
                or any(k_no_the in dk for dk in done_low if len(dk) >= 4)
            ):
                continue
            results.append(
                {
                    "key": key,
                    "zone": tip.zone_name,
                    "act": tip.act,
                    "reward_type": tip.reward_type,
                    "reward_summary": tip.reward_summary,
                    "how_to_get": tip.how_to_get,
                }
            )
    return results
