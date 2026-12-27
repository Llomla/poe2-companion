"""
Motor de simulación fiel de Crafteo, Reforjas (3→1) y Desguace (Salvage) de Path of Exile 2.
Sin dependencias de UI para facilitar pruebas unitarias y reutilización.
"""
from __future__ import annotations

import copy
import random
import re
from dataclasses import dataclass, field
from typing import Any, Optional


# ==============================================================================
# 1. DEFINICIÓN DE MATERIALES DE CRAFTEO, ESENCIAS, OMENS Y RUNAS (PoE 2)
# ==============================================================================
@dataclass(frozen=True)
class CraftingMaterial:
    id: str
    name_en: str
    name_es: str
    category: str  # orb | quality_socket | essence | greater_essence | omen | rune
    color: str
    accent: str
    short_tag: str
    applies_to: str
    what_it_does: str
    poe2_note: str
    cost_ex: float = 1.0
    essence_tag: str = ""


CRAFTING_MATERIALS: dict[str, CraftingMaterial] = {
    # --- ORBES PRINCIPALES ---
    "transmutation": CraftingMaterial(
        id="transmutation",
        name_en="Orb of Transmutation",
        name_es="Orbe de Transmutación",
        category="orb",
        color="#3b82f6",
        accent="#93c5fd",
        short_tag="Transm.",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora un objeto Normal (blanco) a Mágico (azul) con 1 modificador aleatorio.",
        poe2_note="En PoE 2 siempre da 1 solo mod inicial; el 2.º lo pones con Orb of Augmentation.",
        cost_ex=0.05,
    ),
    "augmentation": CraftingMaterial(
        id="augmentation",
        name_en="Orb of Augmentation",
        name_es="Orbe de Aumento",
        category="orb",
        color="#60a5fa",
        accent="#dbeafe",
        short_tag="Augment",
        applies_to="Mágico (1 mod)",
        what_it_does="Añade un 2.º modificador aleatorio a un objeto Mágico (máx. 1 Prefijo + 1 Sufijo).",
        poe2_note="Si el objeto ya tiene 1 Prefijo y 1 Sufijo, usa un Regal Orb para subirlo a Raro.",
        cost_ex=0.05,
    ),
    "regal": CraftingMaterial(
        id="regal",
        name_en="Regal Orb",
        name_es="Orbe Real",
        category="orb",
        color="#eab308",
        accent="#fef08a",
        short_tag="Regal",
        applies_to="Mágico (Azul)",
        what_it_does="Convierte un objeto Mágico en Raro (amarillo), conservando sus mods y añadiendo 1 nuevo.",
        poe2_note="Es el paso seguro cuando lograste 2 buenos mods azules.",
        cost_ex=0.4,
    ),
    "alchemy": CraftingMaterial(
        id="alchemy",
        name_en="Orb of Alchemy",
        name_es="Orbe de Alquimia",
        category="orb",
        color="#f59e0b",
        accent="#fde68a",
        short_tag="Alch",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora un objeto Normal directamente a Raro con 4 modificadores aleatorios.",
        poe2_note="Ideal para probar suerte rápido en bases blancas de alto ilvl o mapas/Waystones.",
        cost_ex=0.8,
    ),
    "exalted": CraftingMaterial(
        id="exalted",
        name_en="Exalted Orb",
        name_es="Orbe Exaltado",
        category="orb",
        color="#fbbf24",
        accent="#fffbeb",
        short_tag="Exalt",
        applies_to="Raro (< 6 mods)",
        what_it_does="Añade 1 modificador aleatorio nuevo a un objeto Raro con espacio libre (hasta 3 Prefijos + 3 Sufijos).",
        poe2_note="Es la moneda principal en PoE 2. Combínalo con Omen of Sinistral/Dextral Exaltation.",
        cost_ex=1.0,
    ),
    "chaos": CraftingMaterial(
        id="chaos",
        name_en="Chaos Orb",
        name_es="Orbe del Caos",
        category="orb",
        color="#a855f7",
        accent="#e9d5ff",
        short_tag="Chaos",
        applies_to="Raro (Amarillo)",
        what_it_does="Elimina 1 modificador aleatorio y lo reemplaza por 1 modificador aleatorio nuevo.",
        poe2_note="¡Clave en PoE 2! Ya NO borra todo el ítem como en PoE 1. Con Omen of Whittling puedes elegir el mod de menor ilvl.",
        cost_ex=6.0,
    ),
    "annulment": CraftingMaterial(
        id="annulment",
        name_en="Orb of Annulment",
        name_es="Orbe de Anulación",
        category="orb",
        color="#94a3b8",
        accent="#f1f5f9",
        short_tag="Annul",
        applies_to="Mágico o Raro",
        what_it_does="Elimina 1 modificador aleatorio sin añadir ninguno nuevo (no toca mods Fracturados).",
        poe2_note="Sirve como bisturí con Omen of Sinistral/Dextral Annulment para limpiar un lado del ítem.",
        cost_ex=10.0,
    ),
    "divine": CraftingMaterial(
        id="divine",
        name_en="Divine Orb",
        name_es="Orbe Divino",
        category="orb",
        color="#fde047",
        accent="#ffffff",
        short_tag="Divine",
        applies_to="Mágico o Raro",
        what_it_does="Re-tira los valores numéricos de todos los mods dentro de su Tier actual (sin cambiar qué mods son).",
        poe2_note="Úsalo solo cuando ya tienes los mods perfectos y buscas valores máximos en su rango.",
        cost_ex=95.0,
    ),
    "fracturing": CraftingMaterial(
        id="fracturing",
        name_en="Fracturing Orb",
        name_es="Orbe de Fractura",
        category="orb",
        color="#d97706",
        accent="#fed7aa",
        short_tag="Fracture",
        applies_to="Raro (≥ 4 mods, sin fractura)",
        what_it_does="Bloquea permanentemente 1 modificador aleatorio (se pone dorado). Nunca podrá ser borrado por Chaos ni Annulment.",
        poe2_note="Se usa sobre bases con 1 mod T1 increíble antes de empezar cirugía con Chaos/Whittling.",
        cost_ex=140.0,
    ),
    "vaal": CraftingMaterial(
        id="vaal",
        name_en="Vaal Orb",
        name_es="Orbe Vaal",
        category="orb",
        color="#ef4444",
        accent="#fca5a5",
        short_tag="Vaal",
        applies_to="Cualquiera no Corrupto",
        what_it_does="CORROMPE el ítem para siempre: sin cambios, añade implícito corrupto, abre 1 engarce extra o re-tira mods.",
        poe2_note="Siempre es el ÚLTIMO paso. Un ítem corrupto no acepta más orbes, calidad ni engarces (sí puedes cambiar runas).",
        cost_ex=3.0,
    ),
    # --- CALIDAD Y ENGARCES ---
    "artificer": CraftingMaterial(
        id="artificer",
        name_en="Artificer's Orb",
        name_es="Orbe de Artífice",
        category="quality_socket",
        color="#38bdf8",
        accent="#e0f2fe",
        short_tag="Socket",
        applies_to="Armas y Armaduras",
        what_it_does="Añade 1 engarce vacío para Runas o Soul Cores (hasta el máximo de la base).",
        poe2_note="Se obtiene juntando Artificer's Shards en el Banco de Desguace (Salvage Bench).",
        cost_ex=1.2,
    ),
    "whetstone": CraftingMaterial(
        id="whetstone",
        name_en="Blacksmith's Whetstone",
        name_es="Piedra de Afilar",
        category="quality_socket",
        color="#9ca3af",
        accent="#f3f4f6",
        short_tag="Cal. Arma",
        applies_to="Armas marciales (< 20%)",
        what_it_does="Aumenta +5% la calidad de un arma marcial (hasta +20%), multiplicando su daño físico base.",
        poe2_note="Puedes obtenerlas desguazando armas con calidad en el Salvage Bench.",
        cost_ex=0.3,
    ),
    "scrap": CraftingMaterial(
        id="scrap",
        name_en="Armourer's Scrap",
        name_es="Chatarra de Armero",
        category="quality_socket",
        color="#78716c",
        accent="#e7e5e4",
        short_tag="Cal. Arm.",
        applies_to="Armaduras (< 20%)",
        what_it_does="Aumenta +5% la calidad de una armadura (hasta +20%), mejorando su Armour/Evasion/ES base.",
        poe2_note="Siempre sube la calidad a 20% antes de tirar Vaal Orb.",
        cost_ex=0.25,
    ),
    "etcher": CraftingMaterial(
        id="etcher",
        name_en="Arcanist's Etcher",
        name_es="Grabador Arcanista",
        category="quality_socket",
        color="#6366f1",
        accent="#c7d2fe",
        short_tag="Cal. Hech.",
        applies_to="Varitas / Cetros (< 20%)",
        what_it_does="Aumenta +5% la calidad de una varita, cetro o foco (hasta +20%).",
        poe2_note="Mejora la calidad de armas de lanzador de hechizos (también se recupera desguazando).",
        cost_ex=0.8,
    ),
    # --- ESENCIAS NORMALES (Normal -> Mágico con mod garantizado) ---
    "essence_body": CraftingMaterial(
        id="essence_body", name_en="Essence of the Body", name_es="Esencia del Cuerpo",
        category="essence", color="#dc2626", accent="#fecaca", short_tag="Es. Vida",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora Normal → Mágico garantizando un modificador de Vida Máxima.",
        poe2_note="Forma determinista de empezar un base blanca con Vida sin depender de la suerte.",
        cost_ex=1.0, essence_tag="life",
    ),
    "essence_abrasion": CraftingMaterial(
        id="essence_abrasion", name_en="Essence of Abrasion", name_es="Esencia de Abrasión",
        category="essence", color="#b45309", accent="#fed7aa", short_tag="Es. Fís.",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora Normal → Mágico garantizando un modificador de Daño Físico.",
        poe2_note="Excelente para arrancar armas cuerpo a cuerpo o arcos de campaña/endgame.",
        cost_ex=1.5, essence_tag="physical",
    ),
    "essence_flames": CraftingMaterial(
        id="essence_flames", name_en="Essence of Flames", name_es="Esencia de Llamas",
        category="essence", color="#ea580c", accent="#ffedd5", short_tag="Es. Fuego",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora Normal → Mágico garantizando Daño de Fuego o Resistencia al Fuego.",
        poe2_note="En armadura/joyería garantiza Res. Fuego; en arma garantiza Daño de Fuego.",
        cost_ex=1.0, essence_tag="fire",
    ),
    "essence_ice": CraftingMaterial(
        id="essence_ice", name_en="Essence of Ice", name_es="Esencia de Hielo",
        category="essence", color="#0284c7", accent="#bae6fd", short_tag="Es. Frío",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora Normal → Mágico garantizando Daño de Frío o Resistencia al Frío.",
        poe2_note="Muy útil en Acto 1-3 para capear frío o armas elementales.",
        cost_ex=1.0, essence_tag="cold",
    ),
    "essence_electricity": CraftingMaterial(
        id="essence_electricity", name_en="Essence of Electricity", name_es="Esencia Eléctrica",
        category="essence", color="#2563eb", accent="#bfdbfe", short_tag="Es. Rayo",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora Normal → Mágico garantizando Daño de Rayo o Resistencia al Rayo.",
        poe2_note="Ideal para builds de rayo o para parchear resistencia eléctrica en joyería.",
        cost_ex=1.2, essence_tag="lightning",
    ),
    "essence_haste": CraftingMaterial(
        id="essence_haste", name_en="Essence of Haste", name_es="Esencia de Celeridad",
        category="essence", color="#16a34a", accent="#bbf7d0", short_tag="Es. Vel.",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora Normal → Mágico garantizando Velocidad (Movimiento / Ataque / Lanzamiento).",
        poe2_note="De las esencias más buscadas para botas, armas y anillos.",
        cost_ex=3.0, essence_tag="speed",
    ),
    "essence_sorcery": CraftingMaterial(
        id="essence_sorcery", name_en="Essence of Sorcery", name_es="Esencia de Hechicería",
        category="essence", color="#7c3aed", accent="#ddd6fe", short_tag="Es. Hech.",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora Normal → Mágico garantizando un mod de Hechizos o Maná.",
        poe2_note="Perfecta para varitas, cetros y amuletos de caster.",
        cost_ex=2.5, essence_tag="caster",
    ),
    # --- ESENCIAS MAYORES (Mágico -> Raro con mod garantizado) ---
    "greater_body": CraftingMaterial(
        id="greater_body", name_en="Greater Essence of the Body", name_es="Esencia Mayor del Cuerpo",
        category="greater_essence", color="#ef4444", accent="#fef2f2", short_tag="M. Vida",
        applies_to="Mágico (Azul)",
        what_it_does="Mejora Mágico → Raro conservando sus mods y GARANTIZANDO un mod de Vida Máxima.",
        poe2_note="Combínala con un ítem azul que ya tenga buen Sufijo/Prefijo.",
        cost_ex=18.0, essence_tag="life",
    ),
    "greater_abrasion": CraftingMaterial(
        id="greater_abrasion", name_en="Greater Essence of Abrasion", name_es="Esencia Mayor de Abrasión",
        category="greater_essence", color="#d97706", accent="#fffbeb", short_tag="M. Fís.",
        applies_to="Mágico (Azul)",
        what_it_does="Mejora Mágico → Raro GARANTIZANDO un modificador de Daño Físico.",
        poe2_note="Salto enorme en armas marciales tras lograr un buen mod azul.",
        cost_ex=25.0, essence_tag="physical",
    ),
    "greater_flames": CraftingMaterial(
        id="greater_flames", name_en="Greater Essence of Flames", name_es="Esencia Mayor de Llamas",
        category="greater_essence", color="#f97316", accent="#fff7ed", short_tag="M. Fuego",
        applies_to="Mágico (Azul)",
        what_it_does="Mejora Mágico → Raro GARANTIZANDO Daño o Resistencia de Fuego.",
        poe2_note="Evita la aleatoriedad del Regal Orb cuando buscas Fuego específico.",
        cost_ex=16.0, essence_tag="fire",
    ),
    "greater_haste": CraftingMaterial(
        id="greater_haste", name_en="Greater Essence of Haste", name_es="Esencia Mayor de Celeridad",
        category="greater_essence", color="#22c55e", accent="#f0fdf4", short_tag="M. Vel.",
        applies_to="Mágico (Azul)",
        what_it_does="Mejora Mágico → Raro GARANTIZANDO Velocidad (Movimiento / Ataque / Lanzamiento).",
        poe2_note="Excelente para forzar Velocidad de Movimiento en botas mágicas con buena Vida.",
        cost_ex=32.0, essence_tag="speed",
    ),
    "greater_sorcery": CraftingMaterial(
        id="greater_sorcery", name_en="Greater Essence of Sorcery", name_es="Esencia Mayor de Hechicería",
        category="greater_essence", color="#8b5cf6", accent="#f5f3ff", short_tag="M. Hech.",
        applies_to="Mágico (Azul)",
        what_it_does="Mejora Mágico → Raro GARANTIZANDO un modificador de Hechizos o Maná.",
        poe2_note="Muy rentable en varitas/amuletos azules con +Nivel de Habilidades.",
        cost_ex=28.0, essence_tag="caster",
    ),
    # --- PRESAGIOS (OMENS - Se activan en rojo y se consumen con el próximo orbe) ---
    "omen_whittling": CraftingMaterial(
        id="omen_whittling", name_en="Omen of Whittling", name_es="Presagio de Tallado",
        category="omen", color="#be123c", accent="#fda4af", short_tag="Whittling",
        applies_to="Pasivo → Chaos Orb",
        what_it_does="Al activarlo, tu próximo Chaos Orb elimina el mod con MENOR nivel requerido (ilvl) en lugar de uno aleatorio.",
        poe2_note="¡Pruébalo aquí! Actívalo y pasa el ratón por el Chaos Orb para ver en NARANJA qué mod será borrado.",
        cost_ex=85.0,
    ),
    "omen_sinistral_erasure": CraftingMaterial(
        id="omen_sinistral_erasure", name_en="Omen of Sinistral Erasure", name_es="Borrado Siniestro (Pref.)",
        category="omen", color="#9f1239", accent="#fecdd3", short_tag="Ch. Pref",
        applies_to="Pasivo → Chaos Orb",
        what_it_does="Tu próximo Chaos Orb SOLO puede eliminar un PREFIJO.",
        poe2_note="'Sinistral' = siempre PREFIJOS. Úsalo para proteger tus sufijos perfectos.",
        cost_ex=45.0,
    ),
    "omen_dextral_erasure": CraftingMaterial(
        id="omen_dextral_erasure", name_en="Omen of Dextral Erasure", name_es="Borrado Diestro (Suf.)",
        category="omen", color="#9f1239", accent="#fecdd3", short_tag="Ch. Suf",
        applies_to="Pasivo → Chaos Orb",
        what_it_does="Tu próximo Chaos Orb SOLO puede eliminar un SUFIJO.",
        poe2_note="'Dextral' = siempre SUFIJOS. Úsalo para proteger tus prefijos.",
        cost_ex=45.0,
    ),
    "omen_sinistral_exaltation": CraftingMaterial(
        id="omen_sinistral_exaltation", name_en="Omen of Sinistral Exaltation", name_es="Exaltación Siniestra (Pref.)",
        category="omen", color="#b45309", accent="#fde68a", short_tag="Ex. Pref",
        applies_to="Pasivo → Exalted Orb",
        what_it_does="Tu próximo Exalted Orb SOLO añade un PREFIJO.",
        poe2_note="Muy útil si ya llenaste resistencias/velocidad y necesitas Vida o Daño plano.",
        cost_ex=22.0,
    ),
    "omen_dextral_exaltation": CraftingMaterial(
        id="omen_dextral_exaltation", name_en="Omen of Dextral Exaltation", name_es="Exaltación Diestra (Suf.)",
        category="omen", color="#b45309", accent="#fde68a", short_tag="Ex. Suf",
        applies_to="Pasivo → Exalted Orb",
        what_it_does="Tu próximo Exalted Orb SOLO añade un SUFIJO.",
        poe2_note="Ideal para buscar Resistencias, Crítico o Velocidad de Ataque.",
        cost_ex=22.0,
    ),
    "omen_sinistral_annulment": CraftingMaterial(
        id="omen_sinistral_annulment", name_en="Omen of Sinistral Annulment", name_es="Anulación Siniestra (Pref.)",
        category="omen", color="#475569", accent="#e2e8f0", short_tag="An. Pref",
        applies_to="Pasivo → Annulment",
        what_it_does="Tu próximo Orb of Annulment SOLO puede eliminar un PREFIJO.",
        poe2_note="Combinación quirúrgica de endgame para despejar un prefijo malo.",
        cost_ex=40.0,
    ),
    "omen_dextral_annulment": CraftingMaterial(
        id="omen_dextral_annulment", name_en="Omen of Dextral Annulment", name_es="Anulación Diestra (Suf.)",
        category="omen", color="#475569", accent="#e2e8f0", short_tag="An. Suf",
        applies_to="Pasivo → Annulment",
        what_it_does="Tu próximo Orb of Annulment SOLO puede eliminar un SUFIJO.",
        poe2_note="Limpia resistencias basura o atributos bajos sin tocar el daño principal.",
        cost_ex=40.0,
    ),
    "omen_corruption": CraftingMaterial(
        id="omen_corruption", name_en="Omen of Corruption", name_es="Presagio de Corrupción",
        category="omen", color="#7f1d1d", accent="#fca5a5", short_tag="O. Vaal",
        applies_to="Pasivo → Vaal Orb",
        what_it_does="Tu próximo Vaal Orb NO puede resultar en 'sin cambios'; fuerza un efecto real.",
        poe2_note="Aumenta las probabilidades de implícito corrupto o engarce extra (¡y el riesgo!).",
        cost_ex=15.0,
    ),
    # --- RUNAS Y SOUL CORES ---
    "rune_iron": CraftingMaterial(
        id="rune_iron", name_en="Iron Rune", name_es="Runa de Hierro",
        category="rune", color="#94a3b8", accent="#ffffff", short_tag="R. Hierro",
        applies_to="Engarce abierto",
        what_it_does="Arma: +20% Daño Físico aumentado | Armadura: +20% Armadura/Evasión/ES.",
        poe2_note="En PoE 2 puedes sobrescribir runas en engarces, ¡incluso en ítems corruptos!",
        cost_ex=0.3,
    ),
    "rune_desert": CraftingMaterial(
        id="rune_desert", name_en="Desert Rune", name_es="Runa del Desierto",
        category="rune", color="#f97316", accent="#ffedd5", short_tag="R. Fuego",
        applies_to="Engarce abierto",
        what_it_does="Arma: añade 7-11 Daño de Fuego | Armadura: +12% Resistencia al Fuego.",
        poe2_note="La forma más barata de arreglar tus resistencias al entrar en un nuevo Acto.",
        cost_ex=0.2,
    ),
    "rune_glacial": CraftingMaterial(
        id="rune_glacial", name_en="Glacial Rune", name_es="Runa Glacial",
        category="rune", color="#0ea5e9", accent="#e0f2fe", short_tag="R. Frío",
        applies_to="Engarce abierto",
        what_it_does="Arma: añade 6-10 Daño de Frío | Armadura: +12% Resistencia al Frío.",
        poe2_note="Imprescindible contra el jefe final del Acto 1 (Count Geonor).",
        cost_ex=0.2,
    ),
    "rune_storm": CraftingMaterial(
        id="rune_storm", name_en="Storm Rune", name_es="Runa de Tormenta",
        category="rune", color="#3b82f6", accent="#dbeafe", short_tag="R. Rayo",
        applies_to="Engarce abierto",
        what_it_does="Arma: añade 1-20 Daño de Rayo | Armadura: +12% Resistencia al Rayo.",
        poe2_note="Excelente en armas rápidas y arcos para escalar Shock.",
        cost_ex=0.2,
    ),
    "soul_azcapa": CraftingMaterial(
        id="soul_azcapa", name_en="Soul Core of Azcapa", name_es="Núcleo de Azcapa",
        category="rune", color="#14b8a6", accent="#ccfbf1", short_tag="N. Azcapa",
        applies_to="Engarce abierto",
        what_it_does="Arma marcial: +15 Spirit | Armadura: +10% Rareza de Objetos encontrados.",
        poe2_note="Los Soul Cores se consiguen en el Trial of Chaos y valen mucho en Endgame.",
        cost_ex=22.0,
    ),
    "soul_tacati": CraftingMaterial(
        id="soul_tacati", name_en="Soul Core of Tacati", name_es="Núcleo de Tacati",
        category="rune", color="#9333ea", accent="#f3e8ff", short_tag="N. Caos",
        applies_to="Engarce abierto",
        what_it_does="Arma: +15% Daño de Caos | Armadura: +7% Resistencia al Caos.",
        poe2_note="Uno de los trucos más usados para capear Chaos Resistance en mapas altos.",
        cost_ex=12.0,
    ),
    # --- CATALYSTS (Calidad especializada para Anillos y Amuletos) ---
    "catalyst_flesh": CraftingMaterial(
        id="catalyst_flesh", name_en="Flesh Catalyst", name_es="Catalizador de Vida",
        category="catalyst", color="#dc2626", accent="#fecaca", short_tag="Cat. Vida",
        applies_to="Anillos y Amuletos",
        what_it_does="+5% Calidad de Vida (máx. 20%), potenciando los mods de Vida en la joya.",
        poe2_note="Cambiar de Catalyst reemplaza el tipo de calidad actual.",
        cost_ex=1.2,
    ),
    "catalyst_neural": CraftingMaterial(
        id="catalyst_neural", name_en="Neural Catalyst", name_es="Catalizador Neural",
        category="catalyst", color="#6366f1", accent="#e0e7ff", short_tag="Cat. Maná",
        applies_to="Anillos y Amuletos",
        what_it_does="+5% Calidad de Maná (máx. 20%), potenciando mods de Maná y Regeneración.",
        poe2_note="Muy usado en builds de Archimago / Energy Shield / Maná alto.",
        cost_ex=1.5,
    ),
    "catalyst_xoph": CraftingMaterial(
        id="catalyst_xoph", name_en="Xoph's Catalyst", name_es="Catalizador de Fuego",
        category="catalyst", color="#ea580c", accent="#ffedd5", short_tag="Cat. Fuego",
        applies_to="Anillos y Amuletos",
        what_it_does="+5% Calidad de Fuego (máx. 20%), potenciando daño y resistencia al Fuego.",
        poe2_note="Ideal para anillos de rubí o builds de fuego.",
        cost_ex=1.0,
    ),
    "catalyst_tul": CraftingMaterial(
        id="catalyst_tul", name_en="Tul's Catalyst", name_es="Catalizador de Frío",
        category="catalyst", color="#0284c7", accent="#e0f2fe", short_tag="Cat. Frío",
        applies_to="Anillos y Amuletos",
        what_it_does="+5% Calidad de Frío (máx. 20%), potenciando daño y resistencia al Frío.",
        poe2_note="Excelente en builds de conversión a Frío o Herald of Ice.",
        cost_ex=1.0,
    ),
    "catalyst_esh": CraftingMaterial(
        id="catalyst_esh", name_en="Esh's Catalyst", name_es="Catalizador de Rayo",
        category="catalyst", color="#2563eb", accent="#dbeafe", short_tag="Cat. Rayo",
        applies_to="Anillos y Amuletos",
        what_it_does="+5% Calidad de Rayo (máx. 20%), potenciando daño y resistencia al Rayo.",
        poe2_note="Muy buscado en Deadeye y casters de Shock/Rayo.",
        cost_ex=1.0,
    ),
    "catalyst_reaver": CraftingMaterial(
        id="catalyst_reaver", name_en="Reaver Catalyst", name_es="Catalizador de Ataque",
        category="catalyst", color="#b91c1c", accent="#fca5a5", short_tag="Cat. Ataq.",
        applies_to="Anillos y Amuletos",
        what_it_does="+5% Calidad de Ataque (máx. 20%), potenciando daño plano a ataques y velocidad.",
        poe2_note="Un clásico para exprimir el DPS de anillos en melee/arcos.",
        cost_ex=2.5,
    ),
    "catalyst_adaptive": CraftingMaterial(
        id="catalyst_adaptive", name_en="Adaptive Catalyst", name_es="Catalizador de Atributos",
        category="catalyst", color="#a16207", accent="#fef08a", short_tag="Cat. Attr.",
        applies_to="Anillos y Amuletos",
        what_it_does="+5% Calidad de Atributos (máx. 20%), potenciando Fuerza, Destreza, Int y All Attr.",
        poe2_note="El más caro y versátil si tu build escala por atributos.",
        cost_ex=3.5,
    ),
    # --- EMOCIONES DESTILADAS (Delirium / Instill en Amuletos) ---
    "distilled_ire": CraftingMaterial(
        id="distilled_ire", name_en="Distilled Ire", name_es="Emoción Destilada: Ira",
        category="distilled", color="#991b1b", accent="#fca5a5", short_tag="L. Ire",
        applies_to="Amuleto (receta de 3)",
        what_it_does="Se combina en grupos de 3 en el menú de Delirium para Instillar (anoint) un Notable en tu Amuleto.",
        poe2_note="En PoE 2 1.0 también aparece como 'Diluted Liquid Ire'.",
        cost_ex=0.5,
    ),
    "distilled_guilt": CraftingMaterial(
        id="distilled_guilt", name_en="Distilled Guilt", name_es="Emoción Destilada: Culpa",
        category="distilled", color="#475569", accent="#cbd5e1", short_tag="L. Guilt",
        applies_to="Amuleto (receta de 3)",
        what_it_does="Componente básico de Instill para Notables defensivos o de campaña en Amuletos.",
        poe2_note="Se consigue limpiando encuentros de Delirium en el Atlas.",
        cost_ex=0.6,
    ),
    "distilled_greed": CraftingMaterial(
        id="distilled_greed", name_en="Distilled Greed", name_es="Emoción Destilada: Codicia",
        category="distilled", color="#b45309", accent="#fde68a", short_tag="L. Greed",
        applies_to="Amuleto (receta de 3)",
        what_it_does="Componente de Instill para Notables de rareza, utilidad o velocidad.",
        poe2_note="También puedes reciclar 3 iguales en el Banco de Reforjas para subir de tier.",
        cost_ex=1.0,
    ),
    "distilled_paranoia": CraftingMaterial(
        id="distilled_paranoia", name_en="Distilled Paranoia", name_es="Emoción Destilada: Paranoia",
        category="distilled", color="#6d28d9", accent="#ddd6fe", short_tag="L. Paran.",
        applies_to="Amuleto (receta de 3)",
        what_it_does="Usada en muchos Notables clave de daño de midgame/endgame en Amuletos.",
        poe2_note="También potencia Waystones con Delirium.",
        cost_ex=2.5,
    ),
    "distilled_envy": CraftingMaterial(
        id="distilled_envy", name_en="Distilled Envy", name_es="Emoción Destilada: Envidia",
        category="distilled", color="#15803d", accent="#bbf7d0", short_tag="L. Envy",
        applies_to="Amuleto (receta de 3)",
        what_it_does="Componente raro de Instill para Notables fuertes de crítico/velocidad/escala.",
        poe2_note="Verifica la combinación exacta antes de instillar porque consume las 3 emociones.",
        cost_ex=5.0,
    ),
    "distilled_isolation": CraftingMaterial(
        id="distilled_isolation", name_en="Distilled Isolation", name_es="Emoción Destilada: Aislamiento",
        category="distilled", color="#0f172a", accent="#94a3b8", short_tag="L. Isol.",
        applies_to="Amuleto (receta de 3)",
        what_it_does="Emoción destilada de máximo tier para los Notables más codiciados del árbol.",
        poe2_note="Guarda tus amuletos finales antes de gastar emociones raras.",
        cost_ex=65.0,
    ),
    # --- ORBES GREATER Y PERFECT (Tiers mínimos garantizados) ---
    "greater_transmutation": CraftingMaterial(
        id="greater_transmutation", name_en="Greater Orb of Transmutation", name_es="Transmutación Mayor",
        category="tiered_orb", color="#2563eb", accent="#dbeafe", short_tag="G. Trans.",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora Normal → Mágico garantizando un mod de Tier 3 o mejor.",
        poe2_note="Evita perder tiempo con mods basura de campaña en bases de alto iLvl.",
        cost_ex=1.5,
    ),
    "perfect_transmutation": CraftingMaterial(
        id="perfect_transmutation", name_en="Perfect Orb of Transmutation", name_es="Transmutación Perfecta",
        category="tiered_orb", color="#1d4ed8", accent="#fef08a", short_tag="P. Trans.",
        applies_to="Normal (Blanco)",
        what_it_does="Mejora Normal → Mágico garantizando un mod de Tier 1 o Tier 2.",
        poe2_note="Ideal para empezar un crafteo endgame sobre una base limpia iLvl 78+.",
        cost_ex=12.0,
    ),
    "greater_augmentation": CraftingMaterial(
        id="greater_augmentation", name_en="Greater Orb of Augmentation", name_es="Aumento Mayor",
        category="tiered_orb", color="#3b82f6", accent="#dbeafe", short_tag="G. Augm.",
        applies_to="Mágico (1 mod)",
        what_it_does="Añade el 2.º mod mágico garantizando Tier 3 o mejor.",
        poe2_note="Excelente combo junto a Perfect Transmutation antes del Regal.",
        cost_ex=2.0,
    ),
    "perfect_augmentation": CraftingMaterial(
        id="perfect_augmentation", name_en="Perfect Orb of Augmentation", name_es="Aumento Perfecto",
        category="tiered_orb", color="#1e40af", accent="#fef08a", short_tag="P. Augm.",
        applies_to="Mágico (1 mod)",
        what_it_does="Añade el 2.º mod mágico garantizando Tier 1 o Tier 2.",
        poe2_note="De las herramientas más potentes para armas/botas azules bis.",
        cost_ex=18.0,
    ),
    "greater_regal": CraftingMaterial(
        id="greater_regal", name_en="Greater Regal Orb", name_es="Orbe Real Mayor",
        category="tiered_orb", color="#ca8a04", accent="#fef9c3", short_tag="G. Regal",
        applies_to="Mágico (Azul)",
        what_it_does="Sube Mágico → Raro garantizando un mod añadido de Tier 3 o mejor.",
        poe2_note="Mucho más seguro que el Regal normal en bases de mapas altos.",
        cost_ex=8.0,
    ),
    "perfect_regal": CraftingMaterial(
        id="perfect_regal", name_en="Perfect Regal Orb", name_es="Orbe Real Perfecto",
        category="tiered_orb", color="#a16207", accent="#fef08a", short_tag="P. Regal",
        applies_to="Mágico (Azul)",
        what_it_does="Sube Mágico → Raro garantizando un mod añadido de Tier 1 o Tier 2.",
        poe2_note="Reserva este orbe para ítems azules con dos mods T1.",
        cost_ex=45.0,
    ),
    "greater_exalted": CraftingMaterial(
        id="greater_exalted", name_en="Greater Exalted Orb", name_es="Exaltado Mayor",
        category="tiered_orb", color="#d97706", accent="#fffbeb", short_tag="G. Exalt",
        applies_to="Raro (< 6 mods)",
        what_it_does="Añade un modificador nuevo de Tier 3 o mejor (compatible con Omens).",
        poe2_note="Excelente inversión en armas/joyería que ya tienen 3–4 buenos mods.",
        cost_ex=14.0,
    ),
    "perfect_exalted": CraftingMaterial(
        id="perfect_exalted", name_en="Perfect Exalted Orb", name_es="Exaltado Perfecto",
        category="tiered_orb", color="#b45309", accent="#fef08a", short_tag="P. Exalt",
        applies_to="Raro (< 6 mods)",
        what_it_does="Añade un modificador nuevo de Tier 1 o Tier 2 (compatible con Omens).",
        poe2_note="Combínalo con Sinistral/Dextral Exaltation para rematar piezas Mirror.",
        cost_ex=110.0,
    ),
    "greater_chaos": CraftingMaterial(
        id="greater_chaos", name_en="Greater Chaos Orb", name_es="Caos Mayor",
        category="tiered_orb", color="#9333ea", accent="#f3e8ff", short_tag="G. Chaos",
        applies_to="Raro (Amarillo)",
        what_it_does="Reemplaza 1 mod (compatible con Whittling) por uno nuevo de Tier 3 o mejor.",
        poe2_note="Reduce drásticamente los intentos necesarios al limpiar mods bajos.",
        cost_ex=28.0,
    ),
    "perfect_chaos": CraftingMaterial(
        id="perfect_chaos", name_en="Perfect Chaos Orb", name_es="Caos Perfecto",
        category="tiered_orb", color="#7e22ce", accent="#fef08a", short_tag="P. Chaos",
        applies_to="Raro (Amarillo)",
        what_it_does="Reemplaza 1 mod (compatible con Whittling) por uno nuevo de Tier 1 o Tier 2.",
        poe2_note="La herramienta suprema para cirugía de endgame junto a Omen of Whittling.",
        cost_ex=160.0,
    ),
}

RUNE_EFFECTS: dict[str, dict[str, str]] = {
    "rune_iron": {
        "weapon": "20% increased Physical Damage",
        "armour": "20% increased Armour, Evasion and Energy Shield",
    },
    "rune_desert": {
        "weapon": "Adds 7 to 11 Fire Damage",
        "armour": "+12% to Fire Resistance",
    },
    "rune_glacial": {
        "weapon": "Adds 6 to 10 Cold Damage",
        "armour": "+12% to Cold Resistance",
    },
    "rune_storm": {
        "weapon": "Adds 1 to 20 Lightning Damage",
        "armour": "+12% to Lightning Resistance",
    },
    "soul_azcapa": {
        "weapon": "+15 to Spirit",
        "armour": "10% increased Rarity of Items found",
    },
    "soul_tacati": {
        "weapon": "15% increased Chaos Damage",
        "armour": "+7% to Chaos Resistance",
    },
}


# ==============================================================================
# 2. BASES DE EJEMPLO (ARMAS, ARMADURAS Y JOYERÍA)
# ==============================================================================
@dataclass(frozen=True)
class ItemBaseSpec:
    id: str
    name: str
    label_es: str
    item_class: str
    slot_family: str  # weapon_melee | weapon_bow | weapon_caster | armour | boots | helmet | ring | amulet
    quality_kind: str  # whetstone | scrap | etcher | none
    max_sockets: int
    implicit: str = ""
    base_phys_min: int = 0
    base_phys_max: int = 0
    base_aps: float = 0.0
    base_crit: float = 0.0
    base_armour: int = 0
    base_evasion: int = 0
    base_es: int = 0


ITEM_BASES: dict[str, ItemBaseSpec] = {
    "gothic_dagger": ItemBaseSpec(
        id="gothic_dagger", name="Midnight Dirk", label_es="Daga Endgame (Midnight Dirk / Shadow)",
        item_class="Dagger", slot_family="weapon_melee", quality_kind="whetstone",
        max_sockets=2, implicit="Ambushing Hits with this weapon inflict Bleeding",
        base_phys_min=16, base_phys_max=49, base_aps=1.80, base_crit=17.0,
    ),
    "crumbling_maul": ItemBaseSpec(
        id="crumbling_maul", name="Ruination Maul", label_es="Maza 2M (Druida/Oso)",
        item_class="Two Hand Mace", slot_family="weapon_melee", quality_kind="whetstone",
        max_sockets=2, implicit="Causes Enemies to Explode on Slammed Kill",
        base_phys_min=86, base_phys_max=138, base_aps=1.05, base_crit=5.0,
    ),
    "dualstring_bow": ItemBaseSpec(
        id="dualstring_bow", name="Gemini Bow", label_es="Arco (Ranger/Deadeye)",
        item_class="Bow", slot_family="weapon_bow", quality_kind="whetstone",
        max_sockets=2, implicit="Bow Attacks fire an additional Arrow",
        base_phys_min=44, base_phys_max=82, base_aps=1.25, base_crit=7.0,
    ),
    "attuned_wand": ItemBaseSpec(
        id="attuned_wand", name="Attuned Wand", label_es="Varita (Hechizos)",
        item_class="Wand", slot_family="weapon_caster", quality_kind="etcher",
        max_sockets=1, implicit="Grants Skill: Level 12 Mana Drain",
    ),
    "omen_sceptre": ItemBaseSpec(
        id="omen_sceptre", name="Omen Sceptre", label_es="Cetro (+Spirit)",
        item_class="Sceptre", slot_family="weapon_caster", quality_kind="etcher",
        max_sockets=1, implicit="+100 to Spirit",
    ),
    "vaal_cuirass": ItemBaseSpec(
        id="vaal_cuirass", name="Utzaal Cuirass", label_es="Pechera (Armour)",
        item_class="Body Armour", slot_family="armour", quality_kind="scrap",
        max_sockets=2, base_armour=640,
    ),
    "hexer_robe": ItemBaseSpec(
        id="hexer_robe", name="Vile Robe", label_es="Pechera (Energy Shield)",
        item_class="Body Armour", slot_family="armour", quality_kind="scrap",
        max_sockets=2, base_es=295,
    ),
    "lizardscale_boots": ItemBaseSpec(
        id="lizardscale_boots", name="Dragonscale Boots", label_es="Botas (Vel. Mov.)",
        item_class="Boots", slot_family="boots", quality_kind="scrap",
        max_sockets=1, base_armour=120, base_evasion=145,
    ),
    "hunter_hood": ItemBaseSpec(
        id="hunter_hood", name="Viper Cap", label_es="Casco (Eva/ES)",
        item_class="Helmet", slot_family="helmet", quality_kind="scrap",
        max_sockets=1, base_evasion=190, base_es=75,
    ),
    "ruby_ring": ItemBaseSpec(
        id="ruby_ring", name="Ruby Ring", label_es="Anillo de Rubí",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="+28% to Fire Resistance",
    ),
    "solar_amulet": ItemBaseSpec(
        id="solar_amulet", name="Solar Amulet", label_es="Amuleto Solar (+Spirit)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="+14 to Spirit",
    ),
    # --- AMULETOS ADICIONALES ---
    "lunar_amulet": ItemBaseSpec(
        id="lunar_amulet", name="Lunar Amulet", label_es="Amuleto Lunar (+ES)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="+25 to maximum Energy Shield",
    ),
    "stellar_amulet": ItemBaseSpec(
        id="stellar_amulet", name="Stellar Amulet", label_es="Amuleto Estelar (+All Attr)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="+7 to all Attributes",
    ),
    "gold_amulet": ItemBaseSpec(
        id="gold_amulet", name="Gold Amulet", label_es="Amuleto de Oro (+Rareza)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="15% increased Rarity of Items found",
    ),
    "amber_amulet": ItemBaseSpec(
        id="amber_amulet", name="Amber Amulet", label_es="Amuleto de Ámbar (+Fuerza)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="+15 to Strength",
    ),
    "jade_amulet": ItemBaseSpec(
        id="jade_amulet", name="Jade Amulet", label_es="Amuleto de Jade (+Destreza)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="+15 to Dexterity",
    ),
    "lapis_amulet": ItemBaseSpec(
        id="lapis_amulet", name="Lapis Amulet", label_es="Amuleto de Lapislázuli (+Inteligencia)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="+15 to Intelligence",
    ),
    "crimson_amulet": ItemBaseSpec(
        id="crimson_amulet", name="Crimson Amulet", label_es="Amuleto Carmesí (+Regen. Vida)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="Regenerate 3 Life per second",
    ),
    "azure_amulet": ItemBaseSpec(
        id="azure_amulet", name="Azure Amulet", label_es="Amuleto Azur (+Regen. Maná)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="25% increased Mana Regeneration Rate",
    ),
    "bloodstone_amulet": ItemBaseSpec(
        id="bloodstone_amulet", name="Bloodstone Amulet", label_es="Amuleto Piedra de Sangre (+Vida)",
        item_class="Amulet", slot_family="amulet", quality_kind="none",
        max_sockets=0, implicit="+45 to maximum Life",
    ),
    # --- ANILLOS ADICIONALES ---
    "sapphire_ring": ItemBaseSpec(
        id="sapphire_ring", name="Sapphire Ring", label_es="Anillo de Zafiro (+Res. Frío)",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="+28% to Cold Resistance",
    ),
    "topaz_ring": ItemBaseSpec(
        id="topaz_ring", name="Topaz Ring", label_es="Anillo de Topacio (+Res. Rayo)",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="+28% to Lightning Resistance",
    ),
    "amethyst_ring": ItemBaseSpec(
        id="amethyst_ring", name="Amethyst Ring", label_es="Anillo de Amatista (+Res. Caos)",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="+12% to Chaos Resistance",
    ),
    "prismatic_ring": ItemBaseSpec(
        id="prismatic_ring", name="Prismatic Ring", label_es="Anillo Prismático (+All Ele Res)",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="+10% to all Elemental Resistances",
    ),
    "breach_ring": ItemBaseSpec(
        id="breach_ring", name="Breach Ring", label_es="Anillo de Brecha (Calidad 40%)",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="Maximum Quality is 40%",
    ),
    "iron_ring": ItemBaseSpec(
        id="iron_ring", name="Iron Ring", label_es="Anillo de Hierro (+Daño Fís.)",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="Adds 1 to 4 Physical Damage to Attacks",
    ),
    "emerald_ring": ItemBaseSpec(
        id="emerald_ring", name="Emerald Ring", label_es="Anillo de Esmeralda (+Precisión)",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="+140 to Accuracy Rating",
    ),
    "gold_ring": ItemBaseSpec(
        id="gold_ring", name="Gold Ring", label_es="Anillo de Oro (+Rareza)",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="12% increased Rarity of Items found",
    ),
    "unset_ring": ItemBaseSpec(
        id="unset_ring", name="Unset Ring", label_es="Anillo Engastable (+1 Skill Slot)",
        item_class="Ring", slot_family="ring", quality_kind="none",
        max_sockets=0, implicit="Grants 1 additional Skill Slot",
    ),
    # --- GUANTES ---
    "titan_gauntlets": ItemBaseSpec(
        id="titan_gauntlets", name="Titan Gauntlets", label_es="Guantes (Armour)",
        item_class="Gloves", slot_family="gloves", quality_kind="scrap",
        max_sockets=1, base_armour=150,
    ),
    "gauze_wraps": ItemBaseSpec(
        id="gauze_wraps", name="Gauze Wraps", label_es="Guantes (Evasion)",
        item_class="Gloves", slot_family="gloves", quality_kind="scrap",
        max_sockets=1, base_evasion=155,
    ),
    "silk_gloves": ItemBaseSpec(
        id="silk_gloves", name="Silk Gloves", label_es="Guantes (Energy Shield)",
        item_class="Gloves", slot_family="gloves", quality_kind="scrap",
        max_sockets=1, base_es=75,
    ),
    "spined_bracers": ItemBaseSpec(
        id="spined_bracers", name="Spined Bracers", label_es="Guantes (Arm/Eva)",
        item_class="Gloves", slot_family="gloves", quality_kind="scrap",
        max_sockets=1, base_armour=88, base_evasion=88,
    ),
    # --- CINTURONES ---
    "heavy_belt": ItemBaseSpec(
        id="heavy_belt", name="Heavy Belt", label_es="Cinturón Pesado (+Fuerza)",
        item_class="Belt", slot_family="belt", quality_kind="none",
        max_sockets=0, implicit="+25 to Strength",
    ),
    "fine_belt": ItemBaseSpec(
        id="fine_belt", name="Fine Belt", label_es="Cinturón Fino (+Flask Charges)",
        item_class="Belt", slot_family="belt", quality_kind="none",
        max_sockets=0, implicit="Flasks gain 20% increased Charges",
    ),
    "utility_belt": ItemBaseSpec(
        id="utility_belt", name="Utility Belt", label_es="Cinturón Utilitario (Flask instant)",
        item_class="Belt", slot_family="belt", quality_kind="none",
        max_sockets=0, implicit="20% of Flask Recovery applied Instantly",
    ),
    "double_belt": ItemBaseSpec(
        id="double_belt", name="Double Belt", label_es="Cinturón Doble (+Charm Slot)",
        item_class="Belt", slot_family="belt", quality_kind="none",
        max_sockets=0, implicit="+1 Charm Slot",
    ),
    "mail_belt": ItemBaseSpec(
        id="mail_belt", name="Mail Belt", label_es="Cinturón de Malla (+Armadura)",
        item_class="Belt", slot_family="belt", quality_kind="none",
        max_sockets=0, implicit="+15% reduced Flask Charges used",
    ),
    # --- ARMAS Y OFFHANDS ADICIONALES ---
    "ritual_dagger": ItemBaseSpec(
        id="ritual_dagger", name="Ritual Dagger", label_es="Daga Ritual (Crít. / Fís.)",
        item_class="Dagger", slot_family="weapon_melee", quality_kind="whetstone",
        max_sockets=2, implicit="25% increased Critical Hit Chance",
        base_phys_min=22, base_phys_max=58, base_aps=1.60, base_crit=15.0,
    ),
    "bombard_crossbow": ItemBaseSpec(
        id="bombard_crossbow", name="Bombard Crossbow", label_es="Ballesta (Bombard / Mercenario)",
        item_class="Crossbow", slot_family="weapon_bow", quality_kind="whetstone",
        max_sockets=2, implicit="Loads an additional Bolt",
        base_phys_min=48, base_phys_max=96, base_aps=1.55, base_crit=5.0,
    ),
    "gothic_quarterstaff": ItemBaseSpec(
        id="gothic_quarterstaff", name="Gothic Quarterstaff", label_es="Bastón de Guerra (Monje)",
        item_class="Quarterstaff", slot_family="weapon_melee", quality_kind="whetstone",
        max_sockets=2, implicit="+4% to Critical Hit Chance",
        base_phys_min=52, base_phys_max=88, base_aps=1.40, base_crit=11.5,
    ),
    "seaglass_spear": ItemBaseSpec(
        id="seaglass_spear", name="Seaglass Spear", label_es="Lanza (Huntress)",
        item_class="Spear", slot_family="weapon_melee", quality_kind="whetstone",
        max_sockets=2, implicit="+2% to Critical Hit Chance",
        base_phys_min=36, base_phys_max=68, base_aps=1.50, base_crit=10.0,
    ),
    "broadhead_quiver": ItemBaseSpec(
        id="broadhead_quiver", name="Broadhead Quiver", label_es="Carcaj / Quiver (Arcos)",
        item_class="Quiver", slot_family="quiver", quality_kind="none",
        max_sockets=0, implicit="Adds 1 to 3 Physical Damage to Attacks",
    ),
    "tasseled_focus": ItemBaseSpec(
        id="tasseled_focus", name="Tasseled Focus", label_es="Foco Arcano (Hechizos / ES)",
        item_class="Focus", slot_family="focus", quality_kind="etcher",
        max_sockets=1, base_es=145,
    ),
    "tower_shield": ItemBaseSpec(
        id="tower_shield", name="Tower Shield", label_es="Escudo Torre (Armour)",
        item_class="Shield", slot_family="armour", quality_kind="scrap",
        max_sockets=1, base_armour=410,
    ),
    # --- PECHERAS / CASCOS / BOTAS ADICIONALES ---
    "falconer_jacket": ItemBaseSpec(
        id="falconer_jacket", name="Falconer Jacket", label_es="Pechera (Evasion)",
        item_class="Body Armour", slot_family="armour", quality_kind="scrap",
        max_sockets=2, base_evasion=620,
    ),
    "reckoner_jacket": ItemBaseSpec(
        id="reckoner_jacket", name="Reckoner Jacket", label_es="Pechera (Eva/ES)",
        item_class="Body Armour", slot_family="armour", quality_kind="scrap",
        max_sockets=2, base_evasion=340, base_es=130,
    ),
    "bladed_shoes": ItemBaseSpec(
        id="bladed_shoes", name="Bladed Shoes", label_es="Botas (Eva/ES)",
        item_class="Boots", slot_family="boots", quality_kind="scrap",
        max_sockets=1, base_evasion=160, base_es=62,
    ),
    "expert_sandals": ItemBaseSpec(
        id="expert_sandals", name="Wrapped Sandals", label_es="Botas (Energy Shield)",
        item_class="Boots", slot_family="boots", quality_kind="scrap",
        max_sockets=1, base_es=130,
    ),
    "faridun_mask": ItemBaseSpec(
        id="faridun_mask", name="Faridun Mask", label_es="Casco (Evasion)",
        item_class="Helmet", slot_family="helmet", quality_kind="scrap",
        max_sockets=1, base_evasion=260,
    ),
    "tiara_helmet": ItemBaseSpec(
        id="tiara_helmet", name="Kamasa Tiara", label_es="Casco (Energy Shield)",
        item_class="Helmet", slot_family="helmet", quality_kind="scrap",
        max_sockets=1, base_es=145,
    ),
    "greathelm_armour": ItemBaseSpec(
        id="greathelm_armour", name="Soldier Greathelm", label_es="Casco (Armour)",
        item_class="Helmet", slot_family="helmet", quality_kind="scrap",
        max_sockets=1, base_armour=310,
    ),
    "waystone_t15": ItemBaseSpec(
        id="waystone_t15", name="Waystone (Tier 15)", label_es="Mapa / Waystone T15",
        item_class="Waystone", slot_family="waystone", quality_kind="none",
        max_sockets=0, implicit="Area Level 79 · Atlas Map",
    ),
}


# ==============================================================================
# 3. POOL DE MODIFICADORES REALISTAS DE PoE 2 (PREFIJOS Y SUFIJOS CON TIER E iLvl)
# ==============================================================================
@dataclass(frozen=True)
class ModDef:
    group: str
    kind: str  # prefix | suffix
    template: str  # ej. "+{v} to maximum Life"
    tiers: tuple[tuple[int, int, int, int], ...]  # (tier_num, req_ilvl, min_v, max_v)
    tags: tuple[str, ...]
    families: tuple[str, ...]


MOD_DEFS: tuple[ModDef, ...] = (
    # --- ARMAS MARCIALES / ARCOS ---
    ModDef(
        "phys_pct", "prefix", "{v}% increased Physical Damage",
        ((1, 75, 130, 154), (2, 60, 100, 129), (3, 46, 75, 99), (4, 30, 50, 74), (5, 1, 25, 49)),
        ("physical", "damage"), ("weapon_melee", "weapon_bow"),
    ),
    ModDef(
        "flat_phys", "prefix", "Adds {v} to Physical Damage (promedio)",
        ((1, 77, 26, 36), (2, 60, 19, 25), (3, 44, 13, 18), (4, 24, 8, 12), (5, 1, 3, 7)),
        ("physical", "damage"), ("weapon_melee", "weapon_bow"),
    ),
    ModDef(
        "flat_fire_w", "prefix", "Adds {v} to Fire Damage (promedio)",
        ((1, 74, 42, 58), (2, 56, 28, 41), (3, 36, 17, 27), (4, 1, 6, 16)),
        ("fire", "elemental"), ("weapon_melee", "weapon_bow"),
    ),
    ModDef(
        "flat_cold_w", "prefix", "Adds {v} to Cold Damage (promedio)",
        ((1, 74, 38, 52), (2, 56, 25, 37), (3, 36, 15, 24), (4, 1, 5, 14)),
        ("cold", "elemental"), ("weapon_melee", "weapon_bow"),
    ),
    ModDef(
        "flat_light_w", "prefix", "Adds {v} to Lightning Damage (promedio)",
        ((1, 74, 44, 62), (2, 56, 29, 43), (3, 36, 18, 28), (4, 1, 7, 17)),
        ("lightning", "elemental"), ("weapon_melee", "weapon_bow"),
    ),
    ModDef(
        "accuracy", "prefix", "+{v} to Accuracy Rating",
        ((1, 70, 260, 340), (2, 48, 170, 259), (3, 24, 90, 169), (4, 1, 25, 89)),
        ("attack",), ("weapon_melee", "weapon_bow"),
    ),
    ModDef(
        "attack_speed", "suffix", "{v}% increased Attack Speed",
        ((1, 72, 22, 27), (2, 52, 16, 21), (3, 30, 11, 15), (4, 1, 5, 10)),
        ("speed", "attack"), ("weapon_melee", "weapon_bow"),
    ),
    ModDef(
        "crit_chance_w", "suffix", "+{v}% to Critical Hit Chance",
        ((1, 72, 4, 5), (2, 48, 3, 3), (3, 20, 2, 2), (4, 1, 1, 1)),
        ("crit",), ("weapon_melee", "weapon_bow"),
    ),
    ModDef(
        "crit_bonus_w", "suffix", "+{v}% to Critical Damage Bonus",
        ((1, 73, 32, 39), (2, 54, 24, 31), (3, 32, 16, 23), (4, 1, 8, 15)),
        ("crit",), ("weapon_melee", "weapon_bow"),
    ),
    ModDef(
        "level_melee", "suffix", "+{v} to Level of all Melee Skills",
        ((1, 78, 4, 5), (2, 58, 3, 3), (3, 34, 2, 2), (4, 1, 1, 1)),
        ("gem_level", "physical"), ("weapon_melee",),
    ),
    ModDef(
        "level_proj", "suffix", "+{v} to Level of all Projectile Skills",
        ((1, 78, 4, 4), (2, 55, 3, 3), (3, 30, 2, 2), (4, 1, 1, 1)),
        ("gem_level",), ("weapon_bow",),
    ),
    ModDef(
        "light_radius_w", "suffix", "{v}% increased Light Radius",
        ((1, 1, 5, 10),), ("utility",), ("weapon_melee", "weapon_bow", "weapon_caster"),
    ),
    # --- ARMAS DE HECHIZOS ---
    ModDef(
        "spell_dmg", "prefix", "{v}% increased Spell Damage",
        ((1, 74, 85, 104), (2, 55, 62, 84), (3, 35, 40, 61), (4, 1, 18, 39)),
        ("caster", "damage"), ("weapon_caster",),
    ),
    ModDef(
        "max_mana_c", "prefix", "+{v} to maximum Mana",
        ((1, 72, 120, 150), (2, 52, 85, 119), (3, 28, 50, 84), (4, 1, 20, 49)),
        ("caster", "mana"), ("weapon_caster",),
    ),
    ModDef(
        "gain_cold_c", "prefix", "Gain {v}% of Damage as Extra Cold Damage",
        ((1, 76, 22, 28), (2, 50, 14, 21), (3, 20, 7, 13)),
        ("cold", "caster"), ("weapon_caster",),
    ),
    ModDef(
        "gain_light_c", "prefix", "Gain {v}% of Damage as Extra Lightning Damage",
        ((1, 76, 22, 28), (2, 50, 14, 21), (3, 20, 7, 13)),
        ("lightning", "caster"), ("weapon_caster",),
    ),
    ModDef(
        "gain_fire_c", "prefix", "Gain {v}% of Damage as Extra Fire Damage",
        ((1, 76, 22, 28), (2, 50, 14, 21), (3, 20, 7, 13)),
        ("fire", "caster"), ("weapon_caster",),
    ),
    ModDef(
        "cast_speed", "suffix", "{v}% increased Cast Speed",
        ((1, 72, 25, 32), (2, 52, 18, 24), (3, 30, 12, 17), (4, 1, 6, 11)),
        ("speed", "caster"), ("weapon_caster",),
    ),
    ModDef(
        "level_spell", "suffix", "+{v} to Level of all Spell Skills",
        ((1, 79, 4, 5), (2, 58, 3, 3), (3, 34, 2, 2), (4, 1, 1, 1)),
        ("gem_level", "caster"), ("weapon_caster",),
    ),
    ModDef(
        "crit_spell", "suffix", "{v}% increased Critical Hit Chance for Spells",
        ((1, 70, 55, 72), (2, 48, 36, 54), (3, 22, 18, 35), (4, 1, 8, 17)),
        ("crit", "caster"), ("weapon_caster",),
    ),
    ModDef(
        "mana_regen_c", "suffix", "{v}% increased Mana Regeneration Rate",
        ((1, 68, 45, 60), (2, 42, 28, 44), (3, 1, 12, 27)),
        ("mana", "caster"), ("weapon_caster",),
    ),
    # --- ARMADURAS / BOTAS / CASCO ---
    ModDef(
        "life_arm", "prefix", "+{v} to maximum Life",
        ((1, 74, 105, 130), (2, 56, 80, 104), (3, 38, 55, 79), (4, 20, 32, 54), (5, 1, 12, 31)),
        ("life",), ("armour", "boots", "helmet", "gloves"),
    ),
    ModDef(
        "def_pct", "prefix", "{v}% increased Armour, Evasion and Energy Shield",
        ((1, 75, 85, 105), (2, 56, 62, 84), (3, 36, 40, 61), (4, 1, 18, 39)),
        ("defence",), ("armour", "boots", "helmet", "gloves", "focus"),
    ),
    ModDef(
        "def_flat", "prefix", "+{v} to Armour / Evasion / ES",
        ((1, 70, 85, 120), (2, 48, 55, 84), (3, 24, 30, 54), (4, 1, 10, 29)),
        ("defence",), ("armour", "boots", "helmet", "gloves", "focus"),
    ),
    ModDef(
        "move_speed", "prefix", "{v}% increased Movement Speed",
        ((1, 75, 30, 35), (2, 55, 25, 29), (3, 32, 20, 24), (4, 12, 15, 19), (5, 1, 10, 14)),
        ("speed",), ("boots",),
    ),
    ModDef(
        "spirit_arm", "prefix", "+{v} to Spirit",
        ((1, 72, 45, 58), (2, 50, 30, 44), (3, 24, 18, 29)),
        ("spirit", "caster"), ("armour", "helmet"),
    ),
    ModDef(
        "mana_arm", "prefix", "+{v} to maximum Mana",
        ((1, 68, 70, 95), (2, 44, 45, 69), (3, 1, 18, 44)),
        ("mana",), ("armour", "boots", "helmet", "gloves", "belt", "focus"),
    ),
    ModDef(
        "res_fire", "suffix", "+{v}% to Fire Resistance",
        ((1, 72, 36, 45), (2, 54, 28, 35), (3, 34, 20, 27), (4, 16, 12, 19), (5, 1, 6, 11)),
        ("fire", "resistance"), ("armour", "boots", "helmet", "gloves", "belt", "ring", "amulet", "focus"),
    ),
    ModDef(
        "res_cold", "suffix", "+{v}% to Cold Resistance",
        ((1, 72, 36, 45), (2, 54, 28, 35), (3, 34, 20, 27), (4, 16, 12, 19), (5, 1, 6, 11)),
        ("cold", "resistance"), ("armour", "boots", "helmet", "gloves", "belt", "ring", "amulet", "focus"),
    ),
    ModDef(
        "res_light", "suffix", "+{v}% to Lightning Resistance",
        ((1, 72, 36, 45), (2, 54, 28, 35), (3, 34, 20, 27), (4, 16, 12, 19), (5, 1, 6, 11)),
        ("lightning", "resistance"), ("armour", "boots", "helmet", "gloves", "belt", "ring", "amulet", "focus"),
    ),
    ModDef(
        "res_chaos", "suffix", "+{v}% to Chaos Resistance",
        ((1, 76, 22, 27), (2, 55, 16, 21), (3, 32, 10, 15)),
        ("chaos", "resistance"), ("armour", "boots", "helmet", "gloves", "belt", "ring", "amulet", "focus"),
    ),
    ModDef(
        "all_ele_res", "suffix", "+{v}% to all Elemental Resistances",
        ((1, 75, 14, 16), (2, 55, 11, 13), (3, 32, 8, 10), (4, 1, 5, 7)),
        ("elemental", "resistance"), ("armour", "boots", "helmet", "gloves", "belt", "ring", "amulet", "focus"),
    ),
    ModDef(
        "attr_str", "suffix", "+{v} to Strength",
        ((1, 68, 28, 35), (2, 46, 20, 27), (3, 22, 12, 19), (4, 1, 6, 11)),
        ("attribute", "physical"), ("armour", "boots", "helmet", "gloves", "belt", "ring", "amulet"),
    ),
    ModDef(
        "attr_dex", "suffix", "+{v} to Dexterity",
        ((1, 68, 28, 35), (2, 46, 20, 27), (3, 22, 12, 19), (4, 1, 6, 11)),
        ("attribute", "speed"), ("armour", "boots", "helmet", "gloves", "quiver", "ring", "amulet"),
    ),
    ModDef(
        "attr_int", "suffix", "+{v} to Intelligence",
        ((1, 68, 28, 35), (2, 46, 20, 27), (3, 22, 12, 19), (4, 1, 6, 11)),
        ("attribute", "caster"), ("armour", "boots", "helmet", "gloves", "ring", "amulet", "focus"),
    ),
    ModDef(
        "rarity_low", "suffix", "{v}% increased Rarity of Items found",
        ((1, 65, 18, 24), (2, 35, 11, 17), (3, 4, 5, 10)),
        ("utility",), ("armour", "boots", "helmet", "gloves", "belt", "ring", "amulet"),
    ),
    ModDef(
        "life_regen_low", "suffix", "Regenerate {v} Life per second",
        ((1, 55, 18, 28), (2, 1, 3, 9)),
        ("life", "utility"), ("armour", "boots", "helmet", "gloves", "belt", "ring"),
    ),
    # --- JOYERÍA / GUANTES / CINTURÓN / CARCAJ / FOCO ---
    ModDef(
        "life_jew", "prefix", "+{v} to maximum Life",
        ((1, 70, 70, 89), (2, 50, 50, 69), (3, 30, 32, 49), (4, 1, 14, 31)),
        ("life",), ("ring", "amulet"),
    ),
    ModDef(
        "life_belt", "prefix", "+{v} to maximum Life",
        ((1, 74, 105, 139), (2, 56, 80, 104), (3, 36, 52, 79), (4, 1, 20, 51)),
        ("life",), ("belt", "quiver"),
    ),
    ModDef(
        "mana_jew", "prefix", "+{v} to maximum Mana",
        ((1, 68, 75, 99), (2, 46, 50, 74), (3, 24, 28, 49), (4, 1, 12, 27)),
        ("mana", "caster"), ("ring", "amulet"),
    ),
    ModDef(
        "es_flat_jew", "prefix", "+{v} to maximum Energy Shield",
        ((1, 74, 55, 72), (2, 54, 38, 54), (3, 30, 22, 37), (4, 1, 8, 21)),
        ("defence", "caster"), ("amulet", "ring", "belt", "focus"),
    ),
    ModDef(
        "es_pct_amu", "prefix", "{v}% increased maximum Energy Shield",
        ((1, 76, 38, 48), (2, 54, 26, 37), (3, 28, 14, 25)),
        ("defence", "caster"), ("amulet", "focus"),
    ),
    ModDef(
        "global_def_amu", "prefix", "{v}% increased Armour and Evasion",
        ((1, 74, 36, 48), (2, 50, 24, 35), (3, 20, 12, 23)),
        ("defence",), ("amulet",),
    ),
    ModDef(
        "spell_dmg_amu", "prefix", "{v}% increased Spell Damage",
        ((1, 74, 48, 62), (2, 52, 32, 47), (3, 24, 16, 31)),
        ("caster", "damage"), ("amulet", "focus"),
    ),
    ModDef(
        "rarity_prefix_jew", "prefix", "{v}% increased Rarity of Items found",
        ((1, 70, 20, 26), (2, 45, 13, 19), (3, 12, 6, 12)),
        ("utility",), ("amulet", "ring", "helmet"),
    ),
    ModDef(
        "flat_phys_jew", "prefix", "Adds {v} to Physical Damage to Attacks",
        ((1, 72, 12, 16), (2, 48, 8, 11), (3, 20, 4, 7)),
        ("physical", "damage"), ("ring", "amulet", "gloves", "quiver"),
    ),
    ModDef(
        "flat_fire_jew", "prefix", "Adds {v} to Fire Damage to Attacks",
        ((1, 70, 16, 23), (2, 46, 10, 15), (3, 18, 4, 9)),
        ("fire", "elemental"), ("ring", "gloves", "quiver"),
    ),
    ModDef(
        "flat_cold_jew", "prefix", "Adds {v} to Cold Damage to Attacks",
        ((1, 70, 14, 21), (2, 46, 9, 13), (3, 18, 4, 8)),
        ("cold", "elemental"), ("ring", "gloves", "quiver"),
    ),
    ModDef(
        "flat_light_jew", "prefix", "Adds {v} to Lightning Damage to Attacks",
        ((1, 70, 18, 26), (2, 46, 11, 17), (3, 18, 4, 10)),
        ("lightning", "elemental"), ("ring", "gloves", "quiver"),
    ),
    ModDef(
        "bow_dmg_quiver", "prefix", "{v}% increased Damage with Bow Skills",
        ((1, 74, 34, 42), (2, 52, 24, 33), (3, 24, 12, 23)),
        ("damage", "attack"), ("quiver",),
    ),
    ModDef(
        "spirit_amu", "prefix", "+{v} to Spirit",
        ((1, 76, 40, 50), (2, 54, 28, 39), (3, 28, 16, 27)),
        ("spirit", "caster"), ("amulet",),
    ),
    ModDef(
        "all_attr_amu", "suffix", "+{v} to all Attributes",
        ((1, 74, 14, 18), (2, 50, 9, 13), (3, 20, 4, 8)),
        ("attribute",), ("amulet", "ring", "belt"),
    ),
    ModDef(
        "level_all_amu", "suffix", "+{v} to Level of all Spell Skills",
        ((1, 78, 3, 3), (2, 52, 2, 2), (3, 26, 1, 1)),
        ("gem_level", "caster"), ("amulet", "focus"),
    ),
    ModDef(
        "level_proj_amu", "suffix", "+{v} to Level of all Projectile Skills",
        ((1, 75, 3, 3), (2, 52, 2, 2), (3, 26, 1, 1)),
        ("gem_level", "attack"), ("amulet",),
    ),
    ModDef(
        "level_melee_amu", "suffix", "+{v} to Level of all Melee Skills",
        ((1, 75, 3, 3), (2, 52, 2, 2), (3, 26, 1, 1)),
        ("gem_level", "physical"), ("amulet",),
    ),
    ModDef(
        "level_minion_amu", "suffix", "+{v} to Level of all Minion Skills",
        ((1, 75, 3, 3), (2, 52, 2, 2), (3, 26, 1, 1)),
        ("gem_level", "caster"), ("amulet", "helmet"),
    ),
    ModDef(
        "level_all_skills_amu", "suffix", "+{v} to Level of all Skill Gems",
        ((1, 81, 3, 3), (2, 60, 2, 2), (3, 35, 1, 1)),
        ("gem_level",), ("amulet",),
    ),
    ModDef(
        "level_melee_gloves", "suffix", "+{v} to Level of all Melee Skills",
        ((1, 72, 2, 2), (2, 36, 1, 1)),
        ("gem_level", "physical"), ("gloves",),
    ),
    ModDef(
        "level_proj_quiver", "suffix", "+{v} to Level of all Projectile Skills",
        ((1, 75, 2, 2), (2, 36, 1, 1)),
        ("gem_level", "attack"), ("quiver",),
    ),
    ModDef(
        "cast_speed_amu", "suffix", "{v}% increased Cast Speed",
        ((1, 68, 16, 22), (2, 42, 10, 15), (3, 1, 5, 9)),
        ("speed", "caster"), ("amulet", "ring", "focus"),
    ),
    ModDef(
        "attack_speed_gloves", "suffix", "{v}% increased Attack Speed",
        ((1, 72, 12, 16), (2, 46, 8, 11), (3, 18, 4, 7)),
        ("speed", "attack"), ("gloves", "quiver", "ring"),
    ),
    ModDef(
        "crit_chance_jew", "suffix", "{v}% increased Critical Hit Chance",
        ((1, 72, 28, 36), (2, 48, 18, 27), (3, 20, 10, 17)),
        ("crit",), ("amulet", "quiver", "focus", "helmet"),
    ),
    ModDef(
        "crit_bonus_jew", "suffix", "+{v}% to Critical Damage Bonus",
        ((1, 73, 24, 32), (2, 50, 16, 23), (3, 24, 8, 15)),
        ("crit",), ("amulet", "quiver", "gloves", "focus"),
    ),
    ModDef(
        "mana_regen_jew", "suffix", "{v}% increased Mana Regeneration Rate",
        ((1, 68, 45, 60), (2, 42, 28, 44), (3, 1, 12, 27)),
        ("mana", "caster"), ("amulet", "ring", "focus"),
    ),
    ModDef(
        "proj_speed_quiver", "suffix", "{v}% increased Projectile Speed",
        ((1, 72, 28, 36), (2, 46, 18, 27), (3, 16, 8, 17)),
        ("speed", "attack"), ("quiver",),
    ),
    ModDef(
        "charm_slots_belt", "suffix", "+{v} Charm Slot",
        ((1, 78, 2, 2), (2, 35, 1, 1)),
        ("utility",), ("belt",),
    ),
    ModDef(
        "flask_charges_belt", "suffix", "{v}% increased Flask Charges gained",
        ((1, 68, 24, 32), (2, 42, 15, 23), (3, 1, 8, 14)),
        ("utility",), ("belt",),
    ),
    # --- WAYSTONES (MAPAS DEL ATLAS: Prefijos = Recompensa / Sufijos = Peligro) ---
    ModDef(
        "ws_drop_pct", "prefix", "{v}% increased Waystones found in Area",
        ((1, 70, 50, 75), (2, 50, 30, 49), (3, 1, 15, 29)),
        ("reward",), ("waystone",),
    ),
    ModDef(
        "ws_rarity", "prefix", "{v}% increased Rarity of Items found in Area",
        ((1, 70, 40, 60), (2, 50, 22, 39), (3, 1, 10, 21)),
        ("reward",), ("waystone",),
    ),
    ModDef(
        "ws_pack_size", "prefix", "{v}% increased Monster Pack Size",
        ((1, 70, 20, 30), (2, 50, 12, 19), (3, 1, 6, 11)),
        ("reward",), ("waystone",),
    ),
    ModDef(
        "ws_rare_monsters", "prefix", "{v}% increased number of Rare Monsters",
        ((1, 70, 28, 42), (2, 50, 16, 27), (3, 1, 8, 15)),
        ("reward",), ("waystone",),
    ),
    ModDef(
        "ws_extra_ele", "suffix", "Monsters deal {v}% of Damage as Extra Elemental",
        ((1, 70, 30, 45), (2, 50, 18, 29), (3, 1, 10, 17)),
        ("danger", "elemental"), ("waystone",),
    ),
    ModDef(
        "ws_minus_max_res", "suffix", "Players have -{v}% to all maximum Resistances",
        ((1, 75, 10, 14), (2, 60, 6, 9)),
        ("danger", "deadly"), ("waystone",),
    ),
    ModDef(
        "ws_ele_pen", "suffix", "Monsters penetrate {v}% Elemental Resistances",
        ((1, 72, 20, 28), (2, 55, 12, 19)),
        ("danger", "elemental"), ("waystone",),
    ),
    ModDef(
        "ws_less_recovery", "suffix", "Players have {v}% less Recovery Rate of Life and ES",
        ((1, 72, 40, 55), (2, 55, 25, 39)),
        ("danger", "deadly"), ("waystone",),
    ),
    ModDef(
        "ws_monster_crit", "suffix", "Monsters have {v}% increased Critical Hit Chance",
        ((1, 70, 200, 300), (2, 45, 100, 199)),
        ("danger", "crit"), ("waystone",),
    ),
    ModDef(
        "ws_ele_weakness", "suffix", "Players are Cursed with Elemental Weakness ({v}%)",
        ((1, 65, 20, 30), (2, 1, 10, 19)),
        ("danger", "curse"), ("waystone",),
    ),
)

CORRUPTED_IMPLICITS: dict[str, tuple[str, ...]] = {
    "weapon_melee": ("+15% to Critical Damage Bonus", "12% increased Attack Speed", "Adds 10 to 18 Physical Damage"),
    "weapon_bow": ("+15% to Critical Damage Bonus", "10% increased Attack Speed", "+1 to Level of all Projectile Skills"),
    "weapon_caster": ("+1 to Level of all Spell Skills", "12% increased Cast Speed", "Gain 8% of Damage as Extra Lightning Damage"),
    "armour": ("+1% to all maximum Elemental Resistances", "+15 to Spirit", "+10% to Chaos Resistance"),
    "boots": ("+6% increased Movement Speed", "+12% to all Elemental Resistances", "Unaffected by Chilled Ground"),
    "helmet": ("+1 to Level of all Minion Skills", "+12% to Chaos Resistance", "+20 to Spirit"),
    "ring": ("+10% to all Elemental Resistances", "+10 to all Attributes", "10% increased Rarity of Items found"),
    "amulet": ("+12 to Spirit", "+12 to all Attributes", "+10% to all Elemental Resistances"),
    "gloves": ("+1 to Level of all Melee Skills", "+10% to all Elemental Resistances", "8% increased Attack Speed"),
    "belt": ("+1 Charm Slot", "+12% to all Elemental Resistances", "+10% to Chaos Resistance"),
    "quiver": ("+1 to Level of all Projectile Skills", "+15% to Critical Damage Bonus", "10% increased Attack Speed"),
    "focus": ("+1 to Level of all Spell Skills", "12% increased Cast Speed", "+10% to all Elemental Resistances"),
    "waystone": ("+1 to Waystone Tier", "Area contains an additional Breach", "20% increased Pack Size"),
}

_RARE_PREFIX_WORDS = ("Agony", "Brimstone", "Viper", "Storm", "Grim", "Soul", "Iron", "Blood", "Phoenix", "Glyph", "Spirit", "Dread")
_RARE_SUFFIX_WORDS = ("Bane", "Edge", "Bite", "Song", "Ward", "Grasp", "Tread", "Crown", "Loop", "Charm", "Spire", "Mantle")


@dataclass
class CraftedMod:
    mod_id: str
    kind: str  # prefix | suffix
    group: str
    template: str
    tier: int
    req_ilvl: int
    min_val: int
    max_val: int
    value: int
    tags: tuple[str, ...] = ()
    fractured: bool = False

    def render_text(self) -> str:
        # Emitir rangos realistas min-max para mods de daño plano (compatible con parse_detailed_clipboard_item)
        if "{v}" in self.template and self.group in (
            "flat_phys", "flat_fire_w", "flat_cold_w", "flat_light_w",
            "flat_phys_jew", "flat_fire_jew", "flat_cold_jew", "flat_light_jew",
        ):
            lo = max(1, int(round(self.value * 0.7)))
            hi = max(lo + 1, int(round(self.value * 1.3)))
            clean_tpl = self.template.replace(" (promedio)", "").replace("Adds {v} to ", f"Adds {lo} to {hi} ")
            return clean_tpl
        return self.template.replace("{v}", str(self.value))

    def to_dict(self) -> dict[str, Any]:
        return {
            "mod_id": self.mod_id,
            "kind": self.kind,
            "group": self.group,
            "template": self.template,
            "tier": int(self.tier),
            "req_ilvl": int(self.req_ilvl),
            "min_val": int(self.min_val),
            "max_val": int(self.max_val),
            "value": int(self.value),
            "tags": list(self.tags),
            "fractured": bool(self.fractured),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CraftedMod:
        raw_tags = data.get("tags") or ()
        return cls(
            mod_id=str(data.get("mod_id") or _next_mod_id()),
            kind=str(data.get("kind") or "prefix"),
            group=str(data.get("group") or ""),
            template=str(data.get("template") or ""),
            tier=int(data.get("tier") or 1),
            req_ilvl=int(data.get("req_ilvl") or 1),
            min_val=int(data.get("min_val") or 0),
            max_val=int(data.get("max_val") or 0),
            value=int(data.get("value") or 0),
            tags=tuple(str(t) for t in raw_tags),
            fractured=bool(data.get("fractured", False)),
        )


@dataclass
class CraftedItem:
    base_id: str
    name: str
    base_name: str
    item_class: str
    slot_family: str
    ilvl: int = 80
    rarity: str = "Normal"  # Normal | Magic | Rare
    quality: int = 0
    max_sockets: int = 0
    sockets: int = 0
    runes: list[str] = field(default_factory=list)
    implicit: str = ""
    corrupted_implicit: str = ""
    mods: list[CraftedMod] = field(default_factory=list)
    corrupted: bool = False
    catalyst_type: str = ""
    instilled_notable: str = ""

    def prefixes(self) -> list[CraftedMod]:
        return [m for m in self.mods if m.kind == "prefix"]

    def suffixes(self) -> list[CraftedMod]:
        return [m for m in self.mods if m.kind == "suffix"]

    def max_per_side(self) -> int:
        if self.rarity == "Normal":
            return 0
        if self.rarity == "Magic":
            return 1
        return 3

    def has_fractured(self) -> bool:
        return any(m.fractured for m in self.mods)

    def copy(self) -> CraftedItem:
        return copy.deepcopy(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_id": self.base_id,
            "name": self.name,
            "base_name": self.base_name,
            "item_class": self.item_class,
            "slot_family": self.slot_family,
            "ilvl": int(self.ilvl),
            "rarity": self.rarity,
            "quality": int(self.quality),
            "max_sockets": int(self.max_sockets),
            "sockets": int(self.sockets),
            "runes": list(self.runes),
            "implicit": self.implicit,
            "corrupted_implicit": self.corrupted_implicit,
            "mods": [m.to_dict() for m in self.mods],
            "corrupted": bool(self.corrupted),
            "catalyst_type": self.catalyst_type,
            "instilled_notable": self.instilled_notable,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CraftedItem:
        mods_raw = data.get("mods") or []
        return cls(
            base_id=str(data.get("base_id") or "gothic_dagger"),
            name=str(data.get("name") or data.get("base_name") or "Item"),
            base_name=str(data.get("base_name") or data.get("name") or "Item"),
            item_class=str(data.get("item_class") or ""),
            slot_family=str(data.get("slot_family") or ""),
            ilvl=max(1, min(84, int(data.get("ilvl") or 80))),
            rarity=str(data.get("rarity") or "Normal"),
            quality=int(data.get("quality") or 0),
            max_sockets=int(data.get("max_sockets") or 0),
            sockets=int(data.get("sockets") or 0),
            runes=[str(r) for r in (data.get("runes") or [])],
            implicit=str(data.get("implicit") or ""),
            corrupted_implicit=str(data.get("corrupted_implicit") or ""),
            mods=[CraftedMod.from_dict(m) for m in mods_raw if isinstance(m, dict)],
            corrupted=bool(data.get("corrupted", False)),
            catalyst_type=str(data.get("catalyst_type") or ""),
            instilled_notable=str(data.get("instilled_notable") or ""),
        )

    def compute_stats_summary(self) -> str:
        base = ITEM_BASES.get(self.base_id)
        if base is None:
            return ""
        if base.base_phys_max > 0:
            inc_phys = self.quality
            flat_avg = 0.0
            inc_aps = 0.0
            add_crit = 0.0
            ele_avg = 0.0
            for m in self.mods:
                if m.group == "phys_pct":
                    inc_phys += m.value
                elif m.group == "flat_phys":
                    flat_avg += m.value
                elif m.group == "attack_speed":
                    inc_aps += m.value
                elif m.group == "crit_chance_w":
                    add_crit += m.value
                elif m.group in ("flat_fire_w", "flat_cold_w", "flat_light_w"):
                    ele_avg += m.value
            for rid in self.runes:
                if rid == "rune_iron":
                    inc_phys += 20
                elif rid == "rune_desert":
                    ele_avg += 9
                elif rid == "rune_glacial":
                    ele_avg += 8
                elif rid == "rune_storm":
                    ele_avg += 10.5
            phys_avg = ((base.base_phys_min + base.base_phys_max) * 0.5 + flat_avg) * (1.0 + inc_phys / 100.0)
            aps = base.base_aps * (1.0 + inc_aps / 100.0)
            crit = base.base_crit + add_crit
            pdps = phys_avg * aps
            edps = ele_avg * aps
            return f"DPS Fís: {pdps:.1f}  |  DPS Ele: {edps:.1f}  |  Total: {pdps + edps:.1f}  |  Vel: {aps:.2f}  |  Crít: {crit:.1f}%"
        if base.base_armour or base.base_evasion or base.base_es:
            inc_def = self.quality
            flat_def = 0
            for m in self.mods:
                if m.group == "def_pct":
                    inc_def += m.value
                elif m.group == "def_flat":
                    flat_def += m.value
            for rid in self.runes:
                if rid == "rune_iron":
                    inc_def += 20
            mult = 1.0 + inc_def / 100.0
            parts = []
            if base.base_armour:
                parts.append(f"Armour: {int(round((base.base_armour + flat_def) * mult))}")
            if base.base_evasion:
                parts.append(f"Evasion: {int(round((base.base_evasion + flat_def) * mult))}")
            if base.base_es:
                parts.append(f"ES: {int(round((base.base_es + flat_def) * mult))}")
            return "  |  ".join(parts)
        return ""


@dataclass
class CraftActionResult:
    ok: bool
    message: str
    new_item: CraftedItem
    consumed_omens: list[str] = field(default_factory=list)
    highlighted_mod_id: str = ""


_MOD_SEQ = 0


def _next_mod_id() -> str:
    global _MOD_SEQ
    _MOD_SEQ += 1
    return f"m{_MOD_SEQ}"


def _random_rare_name(rng: random.Random) -> str:
    return f"{rng.choice(_RARE_PREFIX_WORDS)} {rng.choice(_RARE_SUFFIX_WORDS)}"


def new_base_item(base_id: str = "gothic_dagger", ilvl: int = 80) -> CraftedItem:
    base = ITEM_BASES.get(base_id) or next(iter(ITEM_BASES.values()))
    return CraftedItem(
        base_id=base.id,
        name=base.name,
        base_name=base.name,
        item_class=base.item_class,
        slot_family=base.slot_family,
        ilvl=max(1, min(84, int(ilvl))),
        rarity="Normal",
        quality=0,
        max_sockets=base.max_sockets,
        sockets=0,
        runes=[],
        implicit=base.implicit,
        mods=[],
        corrupted=False,
    )


def _eligible_mod_defs(
    item: CraftedItem,
    forced_kind: Optional[str] = None,
    required_tag: str = "",
) -> list[ModDef]:
    existing_groups = {m.group for m in item.mods}
    pref_cnt = len(item.prefixes())
    suf_cnt = len(item.suffixes())
    cap = item.max_per_side()
    if item.rarity == "Normal":
        cap = 1
    out: list[ModDef] = []
    for md in MOD_DEFS:
        if item.slot_family not in md.families:
            continue
        if md.group in existing_groups:
            continue
        if forced_kind and md.kind != forced_kind:
            continue
        if md.kind == "prefix" and pref_cnt >= cap:
            continue
        if md.kind == "suffix" and suf_cnt >= cap:
            continue
        if required_tag and required_tag not in md.tags:
            continue
        if any(req_ilvl <= item.ilvl for (_t, req_ilvl, _mn, _mx) in md.tiers):
            out.append(md)
    return out


def _roll_mod_from_def(
    md: ModDef,
    ilvl: int,
    rng: random.Random,
    max_tier_num: Optional[int] = None,
) -> CraftedMod:
    avail = [t for t in md.tiers if t[1] <= ilvl]
    if not avail:
        avail = [md.tiers[-1]]
    if max_tier_num is not None:
        tiered = [t for t in avail if t[0] <= max_tier_num]
        if tiered:
            avail = tiered
        else:
            avail = [min(avail, key=lambda t: t[0])]
    tier_num, req_ilvl, mn, mx = rng.choice(avail)
    val = rng.randint(mn, mx)
    return CraftedMod(
        mod_id=_next_mod_id(),
        kind=md.kind,
        group=md.group,
        template=md.template,
        tier=tier_num,
        req_ilvl=req_ilvl,
        min_val=mn,
        max_val=mx,
        value=val,
        tags=md.tags,
    )


def _add_random_mod(
    item: CraftedItem,
    rng: random.Random,
    forced_kind: Optional[str] = None,
    required_tag: str = "",
    max_tier_num: Optional[int] = None,
) -> Optional[CraftedMod]:
    pool = _eligible_mod_defs(item, forced_kind=forced_kind, required_tag=required_tag)
    if not pool and required_tag:
        # Si la esencia no tiene mod específico de esa familia (ej. físico en pechera), permitimos fallback explícito
        return None
    if not pool:
        return None
    chosen = rng.choice(pool)
    mod = _roll_mod_from_def(chosen, item.ilvl, rng, max_tier_num=max_tier_num)
    item.mods.append(mod)
    return mod


def get_whittling_target_index(item: CraftedItem) -> Optional[int]:
    """Devuelve el índice del mod que eliminaría Omen of Whittling (menor req_ilvl no fracturado)."""
    candidates = [(i, m) for i, m in enumerate(item.mods) if not m.fractured]
    if not candidates:
        return None
    idx, _m = min(candidates, key=lambda pair: (pair[1].req_ilvl, -pair[1].tier))
    return idx


def generate_random_rare_item(base_id: str, ilvl: int = 80, rng: Optional[random.Random] = None) -> CraftedItem:
    r = rng or random.Random()
    it = new_base_item(base_id, ilvl)
    it.rarity = "Rare"
    it.name = _random_rare_name(r)
    target_mods = r.randint(4, 6)
    for _ in range(target_mods):
        _add_random_mod(it, r)
    return it


def _rune_kind_for_item(item: CraftedItem) -> str:
    return "weapon" if item.slot_family.startswith("weapon") else "armour"


def apply_material(
    item: CraftedItem,
    material_id: str,
    active_omens: Optional[set[str]] = None,
    rng: Optional[random.Random] = None,
) -> CraftActionResult:
    """Aplica un material (orbe, calidad, esencia o runa) a una copia del ítem."""
    r = rng or random.Random()
    omens = set(active_omens or ())
    mat = CRAFTING_MATERIALS.get(material_id)
    if mat is None:
        return CraftActionResult(False, f"Material desconocido: {material_id}", item.copy())

    out = item.copy()
    consumed: list[str] = []

    if mat.category == "omen":
        return CraftActionResult(False, "Los Presagios (Omens) se activan/desactivan con clic y se consumen al usar su orbe.", out)

    # Runas sí se pueden sobrescribir incluso en ítems corruptos en PoE 2
    if mat.category == "rune":
        if out.sockets <= 0:
            return CraftActionResult(False, "Este objeto no tiene engarces. Usa primero un Artificer's Orb.", out)
        if len(out.runes) < out.sockets:
            out.runes.append(material_id)
            return CraftActionResult(True, f"Insertada {mat.name_es} en engarce vacío.", out)
        out.runes[-1] = material_id
        return CraftActionResult(True, f"Sobrescrita la última runa por {mat.name_es}.", out)

    if mat.category == "distilled":
        return CraftActionResult(False, "Usa el panel 'Instillar Notable (Delirium)' debajo del Amuleto para aplicar 3 Emociones.", out)

    if out.corrupted:
        return CraftActionResult(False, "Objeto CORRUPTO: ya no acepta orbes, calidad ni engarces (solo runas).", out)

    # --- CATALYSTS (Joyería) ---
    if mat.category == "catalyst":
        if out.slot_family not in ("ring", "amulet"):
            return CraftActionResult(False, f"{mat.name_es} solo se aplica a Anillos o Amuletos.", out)
        if out.catalyst_type and out.catalyst_type != mat.name_es:
            out.catalyst_type = mat.name_es
            out.quality = 5
            return CraftActionResult(True, f"Cambiado a {mat.name_es} (Calidad +5%).", out)
        if out.quality >= 20:
            return CraftActionResult(False, "La joya ya tiene Calidad +20% (máximo).", out)
        out.catalyst_type = mat.name_es
        out.quality = min(20, out.quality + 5)
        return CraftActionResult(True, f"{mat.name_es} aplicado: Calidad +{out.quality}%.", out)

    # --- CALIDAD Y ENGARCES ---
    if material_id == "artificer":
        if out.max_sockets <= 0:
            return CraftActionResult(False, "La joyería no admite engarces con Artificer's Orb.", out)
        if out.sockets >= out.max_sockets:
            return CraftActionResult(False, f"Ya tiene el máximo de engarces ({out.max_sockets}).", out)
        out.sockets += 1
        return CraftActionResult(True, f"Añadido +1 engarce ({out.sockets}/{out.max_sockets}).", out)

    if material_id in ("whetstone", "scrap", "etcher"):
        base = ITEM_BASES.get(out.base_id)
        if base is None or base.quality_kind != material_id:
            return CraftActionResult(False, f"{mat.name_es} no aplica a {out.item_class}.", out)
        if out.quality >= 20:
            return CraftActionResult(False, "El objeto ya tiene Calidad +20% (máximo normal).", out)
        out.quality = min(20, out.quality + 5)
        return CraftActionResult(True, f"Calidad aumentada a +{out.quality}%.", out)

    # --- ORBES BÁSICOS + GREATER / PERFECT ---
    tier_cap: Optional[int] = None
    eff_mat_id = material_id
    if material_id.startswith("greater_") and material_id.replace("greater_", "") in ("transmutation", "augmentation", "regal", "exalted", "chaos"):
        tier_cap = 3
        eff_mat_id = material_id.replace("greater_", "", 1)
    elif material_id.startswith("perfect_") and material_id.replace("perfect_", "") in ("transmutation", "augmentation", "regal", "exalted", "chaos"):
        tier_cap = 2
        eff_mat_id = material_id.replace("perfect_", "", 1)
    tier_tag = f" [T1-T{tier_cap}]" if tier_cap is not None else ""

    if eff_mat_id == "transmutation":
        if out.rarity != "Normal":
            return CraftActionResult(False, f"{mat.name_es} solo funciona en objetos Normales (blancos).", out)
        out.rarity = "Magic"
        mod = _add_random_mod(out, r, max_tier_num=tier_cap)
        if mod is None:
            return CraftActionResult(False, "No hay modificadores disponibles para este ilvl.", item.copy())
        return CraftActionResult(True, f"Normal → Mágico{tier_tag}. Añadido: {mod.render_text()} (T{mod.tier})", out, highlighted_mod_id=mod.mod_id)

    if eff_mat_id == "augmentation":
        if out.rarity != "Magic":
            return CraftActionResult(False, f"{mat.name_es} solo funciona en objetos Mágicos (azules).", out)
        if len(out.mods) >= 2:
            return CraftActionResult(False, "El objeto Mágico ya tiene 2 mods (1 Prefijo + 1 Sufijo). Usa Regal Orb.", out)
        mod = _add_random_mod(out, r, max_tier_num=tier_cap)
        if mod is None:
            return CraftActionResult(False, "No queda espacio compatible en el objeto mágico.", out)
        return CraftActionResult(True, f"Añadido 2.º mod mágico{tier_tag}: {mod.render_text()} (T{mod.tier})", out, highlighted_mod_id=mod.mod_id)

    if eff_mat_id == "regal":
        if out.rarity != "Magic":
            return CraftActionResult(False, f"{mat.name_es} solo funciona en objetos Mágicos (azules).", out)
        out.rarity = "Rare"
        out.name = _random_rare_name(r)
        mod = _add_random_mod(out, r, max_tier_num=tier_cap)
        txt = f"{mod.render_text()} (T{mod.tier})" if mod else "sin mod adicional"
        return CraftActionResult(True, f"Mágico → Raro '{out.name}'{tier_tag}. Añadido: {txt}", out, highlighted_mod_id=mod.mod_id if mod else "")

    if eff_mat_id == "alchemy":
        if out.rarity != "Normal":
            return CraftActionResult(False, "Orb of Alchemy solo funciona en objetos Normales (blancos).", out)
        out.rarity = "Rare"
        out.name = _random_rare_name(r)
        added = 0
        for _ in range(4):
            if _add_random_mod(out, r):
                added += 1
        return CraftActionResult(True, f"Normal → Raro '{out.name}' con {added} mods aleatorios.", out)

    if eff_mat_id == "exalted":
        if out.rarity != "Rare":
            return CraftActionResult(False, f"{mat.name_es} solo funciona en objetos Raros (amarillos).", out)
        if len(out.mods) >= 6:
            return CraftActionResult(False, "El objeto Raro ya está lleno (3 Prefijos + 3 Sufijos).", out)
        forced_kind: Optional[str] = None
        if "omen_sinistral_exaltation" in omens:
            forced_kind = "prefix"
            consumed.append("omen_sinistral_exaltation")
        elif "omen_dextral_exaltation" in omens:
            forced_kind = "suffix"
            consumed.append("omen_dextral_exaltation")
        mod = _add_random_mod(out, r, forced_kind=forced_kind, max_tier_num=tier_cap)
        if mod is None:
            side_txt = "prefijos" if forced_kind == "prefix" else ("sufijos" if forced_kind == "suffix" else "mods")
            return CraftActionResult(False, f"No hay espacio libre en {side_txt}.", item.copy())
        omen_note = f" (usando {CRAFTING_MATERIALS[consumed[0]].name_es})" if consumed else ""
        return CraftActionResult(True, f"Añadido {mod.kind}{tier_tag}: {mod.render_text()} (T{mod.tier}){omen_note}", out, consumed, mod.mod_id)

    if eff_mat_id == "chaos":
        if out.rarity != "Rare":
            return CraftActionResult(False, f"{mat.name_es} solo funciona en objetos Raros (amarillos).", out)
        removable = [i for i, m in enumerate(out.mods) if not m.fractured]
        if not removable:
            return CraftActionResult(False, "No hay modificadores eliminables (¿todos fracturados?).", out)

        target_idx: Optional[int] = None
        if "omen_whittling" in omens:
            target_idx = get_whittling_target_index(out)
            consumed.append("omen_whittling")
        elif "omen_sinistral_erasure" in omens:
            pref_idxs = [i for i in removable if out.mods[i].kind == "prefix"]
            if not pref_idxs:
                return CraftActionResult(False, "No hay Prefijos eliminables para Sinistral Erasure.", item.copy())
            target_idx = r.choice(pref_idxs)
            consumed.append("omen_sinistral_erasure")
        elif "omen_dextral_erasure" in omens:
            suf_idxs = [i for i in removable if out.mods[i].kind == "suffix"]
            if not suf_idxs:
                return CraftActionResult(False, "No hay Sufijos eliminables para Dextral Erasure.", item.copy())
            target_idx = r.choice(suf_idxs)
            consumed.append("omen_dextral_erasure")
        else:
            target_idx = r.choice(removable)

        removed = out.mods.pop(target_idx)
        new_mod = _add_random_mod(out, r, max_tier_num=tier_cap)
        omen_note = f" [{CRAFTING_MATERIALS[consumed[0]].name_es}]" if consumed else ""
        added_txt = f"{new_mod.render_text()} (T{new_mod.tier})" if new_mod else "ninguno"
        return CraftActionResult(
            True,
            f"{mat.name_es}{tier_tag}{omen_note}: quitó «{removed.render_text()}» (iLvl {removed.req_ilvl}) → añadió «{added_txt}».",
            out,
            consumed,
            new_mod.mod_id if new_mod else "",
        )

    if material_id == "annulment":
        if out.rarity not in ("Magic", "Rare"):
            return CraftActionResult(False, "Orb of Annulment funciona en objetos Mágicos o Raros.", out)
        removable = [i for i, m in enumerate(out.mods) if not m.fractured]
        if not removable:
            return CraftActionResult(False, "No hay modificadores eliminables.", out)
        if "omen_sinistral_annulment" in omens:
            pref_idxs = [i for i in removable if out.mods[i].kind == "prefix"]
            if not pref_idxs:
                return CraftActionResult(False, "No hay Prefijos eliminables para Sinistral Annulment.", item.copy())
            target_idx = r.choice(pref_idxs)
            consumed.append("omen_sinistral_annulment")
        elif "omen_dextral_annulment" in omens:
            suf_idxs = [i for i in removable if out.mods[i].kind == "suffix"]
            if not suf_idxs:
                return CraftActionResult(False, "No hay Sufijos eliminables para Dextral Annulment.", item.copy())
            target_idx = r.choice(suf_idxs)
            consumed.append("omen_dextral_annulment")
        else:
            target_idx = r.choice(removable)
        removed = out.mods.pop(target_idx)
        omen_note = f" [{CRAFTING_MATERIALS[consumed[0]].name_es}]" if consumed else ""
        return CraftActionResult(True, f"Annulment{omen_note}: eliminó «{removed.render_text()}».", out, consumed)

    if material_id == "divine":
        if not out.mods:
            return CraftActionResult(False, "No hay modificadores numéricos que re-tirar.", out)
        for m in out.mods:
            m.value = r.randint(m.min_val, m.max_val)
        return CraftActionResult(True, f"Divine Orb: re-tiró los valores de {len(out.mods)} modificadores dentro de su Tier.", out)

    if material_id == "fracturing":
        if out.rarity != "Rare" or len(out.mods) < 4:
            return CraftActionResult(False, "Fracturing Orb requiere un objeto Raro con al menos 4 mods.", out)
        if out.has_fractured():
            return CraftActionResult(False, "Este objeto ya tiene un modificador Fracturado.", out)
        chosen = r.choice(out.mods)
        chosen.fractured = True
        return CraftActionResult(
            True,
            f"¡FRACTURADO! «{chosen.render_text()}» quedó bloqueado permanentemente en dorado.",
            out,
            highlighted_mod_id=chosen.mod_id,
        )

    if material_id == "vaal":
        out.corrupted = True
        outcomes = ["implicit", "socket", "reroll", "nothing"]
        if "omen_corruption" in omens:
            outcomes = ["implicit", "socket", "reroll"]
            consumed.append("omen_corruption")
        choice = r.choice(outcomes)
        if choice == "implicit":
            imps = CORRUPTED_IMPLICITS.get(out.slot_family, ("+8% to all Elemental Resistances",))
            out.corrupted_implicit = r.choice(imps)
            msg = f"CORRUPCIÓN → ¡Éxito! Nuevo implícito corrupto: {out.corrupted_implicit}"
        elif choice == "socket" and out.max_sockets > 0:
            out.sockets = min(out.max_sockets + 1, out.sockets + 1)
            msg = f"CORRUPCIÓN → ¡Engarce extra! Ahora tiene {out.sockets} engarce(s)."
        elif choice == "reroll" and out.rarity == "Rare":
            kept = [m for m in out.mods if m.fractured]
            out.mods = kept
            out.name = _random_rare_name(r)
            for _ in range(max(0, 4 - len(kept))):
                _add_random_mod(out, r)
            msg = "CORRUPCIÓN → ¡Ladrillo/Reroll! El Vaal Orb re-tiró los mods aleatoriamente."
        elif choice == "nothing":
            msg = "CORRUPCIÓN → Sin cambios adicionales (solo quedó Corrupto)."
        else:
            imps = CORRUPTED_IMPLICITS.get(out.slot_family, ("+8% to all Elemental Resistances",))
            out.corrupted_implicit = r.choice(imps)
            msg = f"CORRUPCIÓN → Nuevo implícito corrupto: {out.corrupted_implicit}"
        return CraftActionResult(True, msg, out, consumed)

    # --- ESENCIAS NORMALES ---
    if mat.category == "essence":
        if out.rarity != "Normal":
            return CraftActionResult(False, f"{mat.name_es} requiere un objeto Normal (blanco).", out)
        out.rarity = "Magic"
        mod = _add_random_mod(out, r, required_tag=mat.essence_tag)
        if mod is None:
            return CraftActionResult(False, f"{mat.name_es} no tiene mod compatible con {out.item_class}.", item.copy())
        return CraftActionResult(
            True,
            f"Esencia aplicada: Normal → Mágico con «{mod.render_text()}» (T{mod.tier}) garantizado.",
            out,
            highlighted_mod_id=mod.mod_id,
        )

    # --- ESENCIAS MAYORES ---
    if mat.category == "greater_essence":
        if out.rarity != "Magic":
            return CraftActionResult(False, f"{mat.name_es} requiere un objeto Mágico (azul).", out)
        out.rarity = "Rare"
        out.name = _random_rare_name(r)
        mod = _add_random_mod(out, r, required_tag=mat.essence_tag)
        if mod is None:
            return CraftActionResult(False, f"No queda hueco compatible para {mat.name_es} en este ítem.", item.copy())
        return CraftActionResult(
            True,
            f"Esencia Mayor: Mágico → Raro '{out.name}' garantizando «{mod.render_text()}» (T{mod.tier}).",
            out,
            highlighted_mod_id=mod.mod_id,
        )

    return CraftActionResult(False, f"Operación no soportada para {mat.name_es}.", out)


# ==============================================================================
# 4. CONVERSIÓN A / DESDE TEXTO DE PORTAPAPELES (COMPATIBLE CON EVALUADOR)
# ==============================================================================
def to_clipboard_text(item: CraftedItem) -> str:
    """Genera texto estilo Ctrl+C de PoE 2 compatible con parse_detailed_clipboard_item()."""
    lines = [
        f"Item Class: {item.item_class}s" if not item.item_class.endswith("s") else f"Item Class: {item.item_class}",
        f"Rarity: {item.rarity}",
        item.name,
    ]
    if item.rarity == "Rare":
        lines.append(item.base_name)
    lines.append("--------")
    if item.quality > 0:
        q_extra = f" ({item.catalyst_type})" if item.catalyst_type else " (augmented)"
        lines.append(f"Quality: +{item.quality}%{q_extra}")
    stats_line = item.compute_stats_summary()
    if "Armour:" in stats_line:
        m = re.search(r"Armour:\s*(\d+)", stats_line)
        if m:
            lines.append(f"Armour: {m.group(1)}")
    if "Evasion:" in stats_line:
        m = re.search(r"Evasion:\s*(\d+)", stats_line)
        if m:
            lines.append(f"Evasion Rating: {m.group(1)}")
    if "ES:" in stats_line:
        m = re.search(r"ES:\s*(\d+)", stats_line)
        if m:
            lines.append(f"Energy Shield: {m.group(1)}")
    if "DPS Fís:" in stats_line:
        base = ITEM_BASES.get(item.base_id)
        if base:
            inc_phys = item.quality
            flat_avg = 0.0
            flat_fire = 0.0
            flat_cold = 0.0
            flat_light = 0.0
            inc_aps = 0.0
            add_crit = 0.0
            for m in item.mods:
                if m.group == "phys_pct":
                    inc_phys += m.value
                elif m.group == "flat_phys":
                    flat_avg += m.value
                elif m.group == "flat_fire_w":
                    flat_fire += m.value
                elif m.group == "flat_cold_w":
                    flat_cold += m.value
                elif m.group == "flat_light_w":
                    flat_light += m.value
                elif m.group == "attack_speed":
                    inc_aps += m.value
                elif m.group == "crit_chance_w":
                    add_crit += m.value
            for rid in item.runes:
                if rid == "rune_iron":
                    inc_phys += 20
                elif rid == "rune_desert":
                    flat_fire += 10
                elif rid == "rune_glacial":
                    flat_cold += 8.5
                elif rid == "rune_storm":
                    flat_light += 10.5
            mult_phys = 1.0 + inc_phys / 100.0
            pmin = int(round((base.base_phys_min + flat_avg) * mult_phys))
            pmax = int(round((base.base_phys_max + flat_avg) * mult_phys))
            aps = base.base_aps * (1.0 + inc_aps / 100.0)
            crit = base.base_crit + add_crit
            lines.append(f"Physical Damage: {pmin}-{pmax}")
            ele_parts = []
            for ev in (flat_fire, flat_cold, flat_light):
                if ev > 0:
                    lo_e = max(1, int(round(ev * 0.7)))
                    hi_e = max(lo_e + 1, int(round(ev * 1.3)))
                    ele_parts.append(f"{lo_e}-{hi_e}")
            if ele_parts:
                lines.append(f"Elemental Damage: {', '.join(ele_parts)}")
            lines.append(f"Attacks per Second: {aps:.2f}")
            lines.append(f"Critical Hit Chance: {crit:.2f}%")
    if item.sockets > 0:
        lines.append("Sockets: " + " ".join(["S"] * item.sockets))
    lines.append("--------")
    lines.append(f"Item Level: {item.ilvl}")
    if item.corrupted_implicit:
        lines.append("--------")
        lines.append(f"{item.corrupted_implicit} (implicit)")
    if item.instilled_notable:
        lines.append("--------")
        lines.append(f"Allocates {item.instilled_notable} (enchant)")
    if item.implicit:
        lines.append("--------")
        lines.append(f"{item.implicit} (implicit)")
    if item.runes:
        rkind = _rune_kind_for_item(item)
        lines.append("--------")
        for rid in item.runes:
            eff = RUNE_EFFECTS.get(rid, {}).get(rkind, "")
            if eff:
                lines.append(f"{eff} (rune)")
    if item.mods:
        lines.append("--------")
        for m in item.mods:
            suffix = " (fractured)" if m.fractured else ""
            lines.append(f"{m.render_text()}{suffix}")
    if item.corrupted:
        lines.append("--------")
        lines.append("Corrupted")
    return "\n".join(lines)


def from_detailed_item(det: Any) -> CraftedItem:
    """Importa un DetailedItem copiado desde PoE 2 como base editable en el simulador."""
    ic_low = str(getattr(det, "item_class", "") or "").lower()
    base_id = "ruby_ring"
    if "dagger" in ic_low or "claw" in ic_low or "sword" in ic_low or "spear" in ic_low:
        base_id = "gothic_dagger"
    elif "mace" in ic_low or "axe" in ic_low or "quarterstaff" in ic_low:
        base_id = "crumbling_maul"
    elif "bow" in ic_low or "crossbow" in ic_low:
        base_id = "dualstring_bow"
    elif "wand" in ic_low or "staff" in ic_low:
        base_id = "attuned_wand"
    elif "sceptre" in ic_low:
        base_id = "omen_sceptre"
    elif "boot" in ic_low:
        base_id = "lizardscale_boots"
    elif "helmet" in ic_low:
        base_id = "hunter_hood"
    elif "body" in ic_low:
        base_id = "hexer_robe" if getattr(det, "energy_shield", 0) > getattr(det, "armour", 0) else "vaal_cuirass"
    elif "amulet" in ic_low:
        base_id = "solar_amulet"
    elif "ring" in ic_low:
        base_id = "ruby_ring"

    it = new_base_item(base_id, ilvl=int(getattr(det, "ilvl", 80) or 80))
    it.name = str(getattr(det, "name", "") or it.name)
    it.base_name = str(getattr(det, "base_type", "") or it.base_name)
    rar = str(getattr(det, "rarity", "Rare") or "Rare").title()
    it.rarity = rar if rar in ("Normal", "Magic", "Rare") else "Rare"
    it.corrupted = bool(getattr(det, "corrupted", False))

    raw_mods = list(getattr(det, "mod_lines", None) or getattr(det, "explicit_mods", None) or [])
    max_side = it.max_per_side()
    p_cnt = 0
    s_cnt = 0
    for idx, rm in enumerate(raw_mods[: max_side * 2]):
        m_num = re.search(r"(\d+)", str(rm))
        val = int(m_num.group(1)) if m_num else 10
        tpl = re.sub(r"\d+", "{v}", str(rm), count=1) if m_num else str(rm)
        if p_cnt < max_side:
            kind = "prefix"
            p_cnt += 1
        elif s_cnt < max_side:
            kind = "suffix"
            s_cnt += 1
        else:
            break
        it.mods.append(
            CraftedMod(
                mod_id=_next_mod_id(),
                kind=kind,
                group=f"imp_{idx}",
                template=tpl,
                tier=3,
                req_ilvl=max(1, min(it.ilvl, 40)),
                min_val=max(1, int(val * 0.7)),
                max_val=max(val, int(val * 1.25)),
                value=val,
            )
        )
    return it


# ==============================================================================
# 5. BANCO DE REFORJAS (3 → 1) Y BANCO DE DESGUACE (SALVAGE BENCH)
# ==============================================================================
@dataclass
class ReforgeResult:
    ok: bool
    title: str
    explanation: str
    output_ilvl: int = 0
    item_result: Optional[CraftedItem] = None


def reforge_three_to_one(
    recipe_type: str,
    ilvls: tuple[int, int, int],
    base_id: str = "gothic_dagger",
    waystone_tier: int = 5,
    essence_id: str = "essence_body",
    rune_id: str = "rune_desert",
    unique_name: str = "Defiance of Destiny",
    rng: Optional[random.Random] = None,
) -> ReforgeResult:
    """Simula fielmente el Banco de Reforjas 3→1 de PoE 2 (Acto 3+)."""
    r = rng or random.Random()
    min_ilvl = max(1, min(int(x) for x in ilvls))

    if recipe_type == "rare_gear":
        new_it = generate_random_rare_item(base_id, ilvl=min_ilvl, rng=r)
        return ReforgeResult(
            True,
            f"1x {new_it.name} ({new_it.base_name})",
            f"3 Raros iguales → 1 Raro nuevo con todos los mods re-tirados. "
            f"Regla PoE 2: el ilvl del resultado es el MÍNIMO de los 3 (ilvl {min_ilvl}).",
            output_ilvl=min_ilvl,
            item_result=new_it,
        )

    if recipe_type == "waystones":
        next_t = min(16, max(1, int(waystone_tier) + 1))
        return ReforgeResult(
            True,
            f"1x Waystone Tier {next_t}",
            f"3 Waystones Tier {waystone_tier} → 1 Waystone Tier {next_t}. "
            "Ideal para subir rápido en Atlas sin quedarte sin mapas.",
            output_ilvl=64 + next_t,
        )

    if recipe_type == "essences":
        pool = [m for m in CRAFTING_MATERIALS.values() if m.category == "essence" and m.id != essence_id]
        chosen = r.choice(pool) if pool else CRAFTING_MATERIALS["essence_haste"]
        return ReforgeResult(
            True,
            f"1x {chosen.name_es} ({chosen.name_en})",
            "3 Esencias iguales → 1 Esencia aleatoria distinta del mismo nivel. Sirve para reciclar las que no usas.",
            output_ilvl=min_ilvl,
        )

    if recipe_type == "runes":
        pool = [m for m in CRAFTING_MATERIALS.values() if m.category == "rune" and m.id != rune_id]
        chosen = r.choice(pool) if pool else CRAFTING_MATERIALS["rune_iron"]
        return ReforgeResult(
            True,
            f"1x {chosen.name_es} ({chosen.name_en})",
            "3 Runas/Soul Cores → 1 Runa aleatoria equivalente.",
            output_ilvl=min_ilvl,
        )

    if recipe_type == "uniques":
        roll_pct = r.randint(1, 100)
        return ReforgeResult(
            True,
            f"1x {unique_name} (Rolls nuevos: ~{roll_pct}% calidad)",
            "3 copias del MISMO Único → 1 copia fresca con sus valores numéricos re-tirados (efecto pseudo-Divine).",
            output_ilvl=min_ilvl,
        )

    return ReforgeResult(False, "Receta no reconocida", "Elige una de las recetas 3→1 disponibles.")


def salvage_item_preview(item: CraftedItem) -> list[str]:
    """Calcula qué fragmentos obtienes al desguazar el ítem en el Salvage Bench (Acto 1)."""
    out: list[str] = []
    if item.sockets > 0:
        qty = 2 if item.slot_family in ("armour", "weapon_melee", "weapon_bow") and item.sockets >= 2 else 1
        out.append(f"🔩 {qty}x Artificer's Shard (por {item.sockets} engarce(s))")
    if item.quality > 0:
        base = ITEM_BASES.get(item.base_id)
        if base and base.quality_kind == "whetstone":
            out.append(f"🗡️ {max(1, item.quality // 5)}x Blacksmith's Whetstone (+{item.quality}% calidad)")
        elif base and base.quality_kind == "scrap":
            out.append(f"🛡️ {max(1, item.quality // 5)}x Armourer's Scrap (+{item.quality}% calidad)")
        elif base and base.quality_kind == "etcher":
            out.append(f"✨ {max(1, item.quality // 5)}x Arcanist's Etcher (+{item.quality}% calidad)")
    if not out:
        out.append("ℹ️ Este ítem no tiene engarces ni calidad: mejor venderlo por oro o reciclarlo 3→1 en Reforja.")
    return out


# ==============================================================================
# 6. PRÁCTICAS GUIADAS OPCIONALES (PASO A PASO INTERACTIVO)
# ==============================================================================
GUIDED_RECIPES: list[dict[str, Any]] = [
    {
        "id": "campaign_basic",
        "title": "1. Campaña: Base Blanca → Raro útil",
        "steps": [
            ("transmutation", "Aplica Orb of Transmutation para pasar la base blanca a Mágica (1 mod)."),
            ("augmentation", "Aplica Orb of Augmentation para sumar el 2.º mod azul."),
            ("regal", "Si te gustan ambos mods, usa Regal Orb para convertirla en Rara (3 mods)."),
            ("exalted", "Remata con Exalted Orb para llenar un hueco adicional."),
        ],
    },
    {
        "id": "essence_targeted",
        "title": "2. Crafteo dirigido con Esencia",
        "steps": [
            ("essence_body", "Empieza con Esencia del Cuerpo: garantiza Vida Máxima desde la base blanca."),
            ("augmentation", "Añade un 2.º mod azul con Orb of Augmentation."),
            ("greater_haste", "Súbelo a Raro con Esencia Mayor de Celeridad (garantiza Velocidad)."),
            ("exalted", "Completa con Exalted Orb para buscar resistencias o daño extra."),
        ],
    },
    {
        "id": "whittling_surgery",
        "title": "3. Cirugía Endgame: Omen of Whittling + Chaos",
        "steps": [
            ("alchemy", "Convierte la base en Raro con Orb of Alchemy (4 mods)."),
            ("fracturing", "Bloquea 1 mod al azar en dorado con Fracturing Orb."),
            ("omen_whittling", "ACTIVA Omen of Whittling (borde rojo). Pasa el mouse sobre Chaos Orb para ver qué mod borrará."),
            ("chaos", "Pulsa Chaos Orb: reemplazará exactamente el mod de menor ilvl sin tocar el Fracturado."),
        ],
    },
    {
        "id": "finish_sockets_vaal",
        "title": "4. Remate Final: Calidad, Engarces, Runas y Vaal",
        "steps": [
            ("alchemy", "Primero arma un objeto Raro con Orb of Alchemy."),
            ("artificer", "Abre un engarce con Artificer's Orb."),
            ("rune_desert", "Inserta una Runa (ej. Runa del Desierto) en el engarce."),
            ("omen_corruption", "Opcional: activa Omen of Corruption para evitar resultado 'sin cambios'."),
            ("vaal", "Último paso: aplica Vaal Orb para corromper el ítem (no admite más orbes después)."),
        ],
    },
]


# ==============================================================================
# 7. INSTILL (DELIRIUM), GUÍA POR BUILD, POOL DE MODS, SIMULACIÓN Y MERCADO
# ==============================================================================
def apply_amulet_instill(
    item: CraftedItem,
    notable_name: str,
    recipe_emotions: tuple[str, str, str] = ("distilled_ire", "distilled_paranoia", "distilled_envy"),
) -> CraftActionResult:
    """Simula la aplicación de 3 Emociones Destiladas para Instillar un Notable en un Amuleto."""
    out = item.copy()
    if out.slot_family != "amulet":
        return CraftActionResult(False, "Solo puedes Instillar Notables en un Amuleto.", out)
    if out.corrupted:
        return CraftActionResult(False, "El Amuleto está Corrupto: no admite Instill nuevo.", out)
    clean_nm = (notable_name or "").strip()
    if not clean_nm:
        return CraftActionResult(False, "Elige un Notable para Instillar.", out)
    out.instilled_notable = clean_nm
    emo_names = [
        CRAFTING_MATERIALS[e].name_es.replace("Emoción Destilada: ", "")
        for e in recipe_emotions
        if e in CRAFTING_MATERIALS
    ]
    return CraftActionResult(
        True,
        f"✨ Instillado '{clean_nm}' en el Amuleto ({' + '.join(emo_names)}).",
        out,
    )


def get_available_mods_for_base(base_id: str, ilvl: int) -> dict[str, list[dict[str, Any]]]:
    """Lista todos los Prefijos y Sufijos posibles para una base indicando qué Tiers desbloquea el ilvl."""
    base = ITEM_BASES.get(base_id) or next(iter(ITEM_BASES.values()))
    prefixes: list[dict[str, Any]] = []
    suffixes: list[dict[str, Any]] = []
    for md in MOD_DEFS:
        if base.slot_family not in md.families:
            continue
        entry = {
            "group": md.group,
            "template": md.template.replace("{v}", "#"),
            "tags": list(md.tags),
            "tiers": [
                {
                    "tier": t_num,
                    "req_ilvl": req_ilvl,
                    "min_val": mn,
                    "max_val": mx,
                    "unlocked": req_ilvl <= int(ilvl),
                }
                for (t_num, req_ilvl, mn, mx) in md.tiers
            ],
        }
        if md.kind == "prefix":
            prefixes.append(entry)
        else:
            suffixes.append(entry)
    return {"prefixes": prefixes, "suffixes": suffixes}


@dataclass
class BuildCraftingPlan:
    slot_choice: str  # weapon | chest | boots | helmet | ring | amulet
    slot_label: str
    build_title: str
    recommended_base_id: str
    recommended_ilvl: int
    archetype_summary: str
    target_prefixes: list[str]
    target_suffixes: list[str]
    target_mod_groups: set[str]
    recommended_runes: list[str]
    recommended_catalyst_id: str = ""
    recommended_instill_notables: list[str] = field(default_factory=list)
    budget_plans: dict[str, list[tuple[str, str]]] = field(default_factory=dict)


def _extract_build_blob_and_notables(build: Optional[Any]) -> tuple[str, list[str]]:
    if build is None:
        return "", []
    parts: list[str] = [
        str(getattr(build, "title", "") or ""),
        str(getattr(build, "class_name", "") or ""),
        str(getattr(build, "ascendancy", "") or ""),
        " ".join(str(x) for x in (getattr(build, "key_mechanics", []) or [])),
    ]
    notables: list[str] = []
    for st in getattr(build, "stages", []) or []:
        parts.extend(str(x) for x in (getattr(st, "gear_notes", []) or []))
        for sg in getattr(st, "skills", []) or []:
            parts.append(str(getattr(sg, "main_skill", "") or ""))
            parts.extend(str(x) for x in (getattr(sg, "supports", []) or []))
        for ln in getattr(st, "passives", []) or []:
            s = str(ln).strip()
            if s.startswith("Notables Mobalytics:"):
                for nm in s.split(":", 1)[1].split(","):
                    cn = nm.strip()
                    if cn and cn not in notables:
                        notables.append(cn)
            elif s and "Nodos Árbol IDs" not in s and len(s) <= 36 and ":" not in s:
                if s not in notables:
                    notables.append(s)
    return " ".join(parts).lower(), notables[:8]


def generate_build_crafting_plan(
    build: Optional[Any],
    slot_choice: str = "weapon",
    damage_types_override: Optional[dict[str, float]] = None,
) -> BuildCraftingPlan:
    """Analiza la build activa y arma un plan de crafteo personalizado por ranura y presupuesto."""
    slot = (slot_choice or "weapon").lower()
    slot_labels = {
        "weapon": "⚔️ Arma Principal",
        "chest": "🛡️ Pechera",
        "boots": "👢 Botas",
        "helmet": "🪖 Casco",
        "ring": "💍 Anillo",
        "amulet": "📿 Amuleto",
    }
    blob, notables = _extract_build_blob_and_notables(build)
    title = str(getattr(build, "title", "") or "Build Genérica")

    # Detección simple y transparente de arquetipo
    is_bear_or_slam = any(k in blob for k in ("druid", "shaman", "bear", "maul", "slam", "mace", "warrior", "titan", "warbringer"))
    is_shadow_dagger = any(k in blob for k in ("shadow", "assassin", "infiltrator", "dagger", "eclipse", "blade of night"))
    is_bow = any(k in blob for k in ("bow", "ranger", "deadeye", "huntress", "lightning arrow", "projectile"))
    is_caster = any(k in blob for k in ("witch", "sorceress", "wand", "sceptre", "spell", "minion", "stormweaver", "infernalist"))
    uses_cold = "cold" in blob or "ice" in blob or "frío" in blob
    uses_fire = "fire" in blob or "ash" in blob or "fuego" in blob
    uses_light = "lightning" in blob or "shock" in blob or "rayo" in blob
    if damage_types_override:
        if float(damage_types_override.get("cold", 0) or 0) > 0:
            uses_cold = True
        if float(damage_types_override.get("fire", 0) or 0) > 0:
            uses_fire = True
        if float(damage_types_override.get("lightning", 0) or 0) > 0:
            uses_light = True
    uses_es = "energy shield" in blob or "es " in blob or is_caster or is_shadow_dagger

    if is_bear_or_slam:
        arch = "Melee Pesado / Físico-Slam (escalas con Daño Físico base, +Melee Skills, Fuerza y Armour)"
    elif is_shadow_dagger:
        arch = "Daga / Crítico (escalas con Daño Físico/Elemental, Velocidad de Ataque y Crítico)"
    elif is_bow:
        arch = "Arco / Proyectiles (escalas con Daño Elemental/Físico, +Proj Skills y Velocidad de Ataque)"
    elif is_caster:
        arch = "Lanzador de Hechizos (escalas con +Spell Skills, Spell Damage, Cast Speed y Spirit)"
    else:
        arch = "Equilibrado (prioriza Vida Máxima, Resistencias Elementales y daño acorde a tus habilidades)"

    elem_essence = "essence_ice" if uses_cold else ("essence_flames" if uses_fire else ("essence_electricity" if uses_light else "essence_abrasion"))
    elem_rune = "rune_glacial" if uses_cold else ("rune_desert" if uses_fire else ("rune_storm" if uses_light else "rune_iron"))
    elem_cat = "catalyst_tul" if uses_cold else ("catalyst_xoph" if uses_fire else ("catalyst_esh" if uses_light else "catalyst_reaver"))
    instill_cands = notables[:4] or ["Furious Wellspring", "Moment of Truth", "Devoted Protector"]

    if slot == "weapon":
        if is_bear_or_slam:
            base_id = "crumbling_maul"
            t_pref = ["% increased Physical Damage (T1-T2)", "Adds Physical Damage plano"]
            t_suf = ["+Level of all Melee Skills", "% increased Attack Speed"]
            groups = {"phys_pct", "flat_phys", "attack_speed", "level_melee"}
            runes = ["rune_iron", "rune_iron"]
            ess_start = "essence_abrasion"
            gr_ess = "greater_abrasion"
        elif is_shadow_dagger:
            base_id = "gothic_dagger"
            t_pref = ["% increased Physical Damage", "Adds Cold/Physical Damage" if uses_cold else "Adds Physical Damage plano"]
            t_suf = ["% increased Attack Speed", "+Critical Hit Chance / Bonus"]
            groups = {"phys_pct", "flat_phys", "attack_speed", "crit_chance_w", "crit_bonus_w"}
            if uses_cold:
                groups.add("flat_cold_w")
            runes = ["rune_iron", elem_rune]
            ess_start = "essence_abrasion"
            gr_ess = "greater_abrasion"
        elif is_bow:
            base_id = "dualstring_bow"
            t_pref = ["% increased Physical Damage", "Adds Elemental/Physical Damage"]
            t_suf = ["+Level of all Projectile Skills", "% increased Attack Speed"]
            groups = {"phys_pct", "flat_phys", "flat_light_w", "attack_speed", "level_proj", "crit_chance_w"}
            runes = [elem_rune, "rune_iron"]
            ess_start = elem_essence
            gr_ess = "greater_haste"
        elif is_caster:
            base_id = "attuned_wand"
            t_pref = ["% increased Spell Damage", "Gain % Damage as Extra Elemental", "+Maximum Mana"]
            t_suf = ["+Level of all Spell Skills", "% increased Cast Speed"]
            groups = {"spell_dmg", "gain_cold_c", "gain_light_c", "gain_fire_c", "cast_speed", "level_spell", "crit_spell"}
            runes = [elem_rune]
            ess_start = "essence_sorcery"
            gr_ess = "greater_sorcery"
        else:
            base_id = "gothic_dagger"
            t_pref = ["% increased Physical Damage", "Adds Physical / Elemental Damage"]
            t_suf = ["% increased Attack Speed", "+Critical Hit Chance / Bonus"]
            groups = {"phys_pct", "flat_phys", "attack_speed", "crit_chance_w", "crit_bonus_w"}
            runes = ["rune_iron", elem_rune]
            ess_start = "essence_abrasion"
            gr_ess = "greater_abrasion"

        budgets = {
            "campana": [
                ("transmutation", "Toma una base blanca acorde a tu nivel y usa Transmutation."),
                ("augmentation", "Añade el 2.º mod con Augmentation; busca daño o velocidad."),
                ("regal", "Súbela a Rara con Regal Orb si ya te gusta el combo."),
                ("artificer", "Abre 1 engarce con Artificer's Orb."),
                (runes[0], "Inserta una runa económica para notar el salto de DPS inmediato."),
            ],
            "midgame": [
                (ess_start, "Arranca garantizando el mod principal con Esencia."),
                ("augmentation", "Completa el 2.º mod azul buscando velocidad o crítico."),
                (gr_ess, "Usa Greater Essence para pasar a Raro con un 2.º mod clave garantizado."),
                ("exalted", "Añade un mod extra con Exalted Orb."),
                ("whetstone" if base_id != "attuned_wand" else "etcher", "Sube la calidad al +20%."),
                ("artificer", "Abre los engarces máximos e inserta tus runas."),
            ],
            "endgame": [
                (ess_start, "Usa base iLvl 78+ y garantiza tu prefijo clave con Esencia."),
                ("augmentation", "Añade un 2.º mod azul antes de subir a Raro."),
                ("regal", "Sube a Raro (3 mods)."),
                ("exalted", "Añade un 4.º mod para habilitar el Fracturing Orb."),
                ("fracturing", "Bloquea ese mod T1 en dorado con Fracturing Orb."),
                ("omen_whittling", "Activa Omen of Whittling antes de tirar Chaos."),
                ("chaos", "Limpia el mod de menor iLvl con Chaos Orb (repitiendo hasta buen T1-T2)."),
                ("omen_dextral_exaltation", "Activa Dextral Exaltation si te falta un sufijo clave (+Nivel / Vel.)."),
                ("exalted", "Llena los huecos restantes con Exalted Orb."),
                ("vaal", "Remate opcional (último paso): calidad 20%, engarces y Vaal Orb."),
            ],
        }
        return BuildCraftingPlan(
            slot, slot_labels.get(slot, slot), title, base_id, 78, arch,
            t_pref, t_suf, groups, runes, "", instill_cands, budgets,
        )

    if slot == "chest":
        base_id = "hexer_robe" if uses_es and not is_bear_or_slam else "vaal_cuirass"
        t_pref = ["+Maximum Life (T1-T2)", "% increased Defences (Armour/ES)", "+Spirit (si necesitas reservas)"]
        t_suf = ["+Fire / Cold / Lightning Resistance (T1-T2)", "+Chaos Resistance"]
        groups = {"life_arm", "def_pct", "def_flat", "spirit_arm", "res_fire", "res_cold", "res_light", "res_chaos"}
        runes = ["rune_iron", "soul_tacati"]
        budgets = {
            "campana": [
                ("essence_body", "Garantiza Vida Máxima en base blanca."),
                ("augmentation", "Busca una Resistencia elemental."),
                ("regal", "Sube a Raro con Regal Orb."),
                ("artificer", "Abre engarce y coloca runa de resistencia que te falte."),
            ],
            "midgame": [
                ("essence_body", "Empieza con Esencia de Vida."),
                ("augmentation", "Busca defensa o resistencia."),
                ("greater_flames", "Sube a Raro asegurando una resistencia elemental."),
                ("exalted", "Completa huecos con Exalted Orb."),
                ("scrap", "Sube la calidad al +20% con Armourer's Scrap."),
            ],
            "endgame": [
                ("alchemy", "Arranca sobre base iLvl 76+ buscando Spirit o Vida T1."),
                ("fracturing", "Fractura el mejor prefijo (ej. +Vida T1 o +Spirit T1)."),
                ("omen_whittling", "Activa Whittling y limpia mods bajos con Chaos."),
                ("chaos", "Rerollea únicamente el mod de menor iLvl."),
                ("exalted", "Rellena prefijos/sufijos restantes."),
                ("vaal", "Remate endgame: calidad +20%, 2 engarces y Vaal Orb."),
            ],
        }
        return BuildCraftingPlan(
            slot, slot_labels.get(slot, slot), title, base_id, 76, arch,
            t_pref, t_suf, groups, runes, "", instill_cands, budgets,
        )

    if slot == "boots":
        base_id = "lizardscale_boots"
        t_pref = ["% increased Movement Speed (25–35% ¡PRIORIDAD #1!)", "+Maximum Life"]
        t_suf = ["+2 Resistencias Elementales (T1-T2)", "+Chaos Resistance / Atributo"]
        groups = {"move_speed", "life_arm", "res_fire", "res_cold", "res_light", "res_chaos"}
        runes = [elem_rune]
        budgets = {
            "campana": [
                ("essence_haste", "Garantiza Movement Speed desde el principio."),
                ("augmentation", "Suma Vida o Resistencia."),
                ("regal", "Convierte a Raro si te sirve la velocidad."),
            ],
            "midgame": [
                ("essence_body", "Arranca con Vida garantizada."),
                ("augmentation", "Busca una buena resistencia."),
                ("greater_haste", "Fuerza Movement Speed garantizado al subir a Raro."),
                ("exalted", "Busca resistencias extra con Exalted."),
            ],
            "endgame": [
                ("essence_haste", "Base iLvl 75+ para desbloquear 35% Movement Speed."),
                ("augmentation", "Completa el 2.º mod azul."),
                ("regal", "Sube a Raro (3 mods)."),
                ("exalted", "Añade un 4.º mod para poder usar Fracturing Orb."),
                ("fracturing", "Fractura 30–35% Movement Speed o Vida T1."),
                ("omen_whittling", "Usa Whittling para quitar mods de bajo iLvl."),
                ("chaos", "Refina los sufijos hasta capear resistencias."),
                ("scrap", "Calidad +20% antes del remate."),
            ],
        }
        return BuildCraftingPlan(
            slot, slot_labels.get(slot, slot), title, base_id, 75, arch,
            t_pref, t_suf, groups, runes, "", instill_cands, budgets,
        )

    if slot == "helmet":
        base_id = "hunter_hood"
        t_pref = ["+Maximum Life", "% increased Defences / ES"]
        t_suf = ["+Resistencias Elementales / Caos", "+Atributo que falte (Str/Dex/Int)"]
        groups = {"life_arm", "def_pct", "spirit_arm", "res_fire", "res_cold", "res_light", "res_chaos", "attr_str", "attr_dex", "attr_int"}
        runes = ["rune_glacial"]
        budgets = {
            "campana": [
                ("essence_body", "Garantiza Vida."),
                ("augmentation", "Busca una resistencia."),
                ("regal", "Sube a Raro."),
            ],
            "midgame": [
                ("essence_body", "Vida garantizada."),
                ("augmentation", "Busca Spirit o resistencia."),
                ("greater_flames", "Asegura resistencia al subir a Raro."),
                ("exalted", "Completa mods útiles."),
            ],
            "endgame": [
                ("alchemy", "Base iLvl 75+."),
                ("fracturing", "Fractura tu mejor prefijo."),
                ("omen_whittling", "Cirugía con Whittling."),
                ("chaos", "Limpia mods de tier bajo."),
                ("scrap", "Calidad +20%."),
            ],
        }
        return BuildCraftingPlan(
            slot, slot_labels.get(slot, slot), title, base_id, 75, arch,
            t_pref, t_suf, groups, runes, "", instill_cands, budgets,
        )

    if slot == "ring":
        base_id = "ruby_ring"
        t_pref = ["+Maximum Life", "Adds Physical/Fire Damage to Attacks" if not is_caster else "+Maximum Mana"]
        t_suf = ["+Resistencias Elementales / Caos", "+All Attributes / Cast Speed"]
        groups = {"life_jew", "res_fire", "res_cold", "res_light", "res_chaos", "all_attr_amu"}
        groups.add("mana_jew" if is_caster else "flat_phys_jew")
        budgets = {
            "campana": [
                ("essence_body", "Garantiza Vida en el Anillo."),
                ("augmentation", "Busca resistencia."),
                ("regal", "Sube a Raro."),
            ],
            "midgame": [
                ("essence_body", "Arranca con Vida."),
                ("augmentation", "Busca resistencia o daño."),
                ("greater_flames", "Asegura resistencia extra al subir a Raro."),
                ("exalted", "Completa huecos."),
                (elem_cat, "Potencia la joya al +20% con Catalyst."),
            ],
            "endgame": [
                ("alchemy", "Base iLvl 74+."),
                ("fracturing", "Fractura Vida T1 o +All Attributes."),
                ("omen_whittling", "Activa Whittling."),
                ("chaos", "Pule mods débiles."),
                (elem_cat, "Remata con +20% Catalyst."),
            ],
        }
        return BuildCraftingPlan(
            slot, slot_labels.get(slot, slot), title, base_id, 74, arch,
            t_pref, t_suf, groups, [], elem_cat, instill_cands, budgets,
        )

    # Amuleto
    base_id = "solar_amulet"
    t_pref = ["+Spirit (T1-T2)", "+Maximum Life", "+Maximum Mana" if is_caster else "Adds Physical Damage"]
    t_suf = ["+Level of all Spell Skills" if is_caster else "+All Attributes", "+Resistencias Elementales"]
    groups = {"spirit_amu", "life_jew", "all_attr_amu", "res_fire", "res_cold", "res_light", "res_chaos"}
    if is_caster:
        groups.add("level_all_amu")
        groups.add("cast_speed_amu")
    cat_amu = "catalyst_adaptive" if not is_caster else "catalyst_neural"
    budgets = {
        "campana": [
            ("essence_body", "Garantiza Vida en un Solar Amulet (+Spirit implícito)."),
            ("augmentation", "Busca atributos o resistencia."),
            ("regal", "Sube a Raro."),
        ],
        "midgame": [
            ("essence_sorcery" if is_caster else "essence_body", "Asegura tu mod principal."),
            ("augmentation", "Busca Spirit o resistencia."),
            ("greater_sorcery" if is_caster else "greater_body", "Sube a Raro con mod garantizado."),
            ("exalted", "Rellena con Exalted."),
            (cat_amu, "Aplica Catalyst hasta +20%."),
        ],
        "endgame": [
            ("alchemy", "Base Solar Amulet iLvl 78+."),
            ("fracturing", "Fractura +Spirit T1 o +3 Spell Skills."),
            ("omen_whittling", "Activa Whittling antes de tirar Chaos."),
            ("chaos", "Cirugía sobre el mod de menor iLvl."),
            (cat_amu, "Aplica Catalyst +20% y luego Instilla tu Notable clave abajo."),
        ],
    }
    return BuildCraftingPlan(
        slot, slot_labels.get(slot, slot), title, base_id, 78, arch,
        t_pref, t_suf, groups, [], cat_amu, instill_cands, budgets,
    )


@dataclass
class SimulationSummary:
    material_name: str
    trials: int
    hits: int
    hit_rate_pct: float
    avg_attempts: float
    est_cost_ex: float
    advice: str


def simulate_crafting_trials(
    item: CraftedItem,
    material_id: str,
    target_groups: set[str],
    active_omens: Optional[set[str]] = None,
    trials: int = 50,
    rng: Optional[random.Random] = None,
) -> SimulationSummary:
    """Ejecuta N intentos independientes del material sobre copias del ítem para estimar riesgo/costo."""
    r = rng or random.Random()
    mat = CRAFTING_MATERIALS.get(material_id)
    if mat is None:
        return SimulationSummary("Desconocido", 0, 0, 0.0, 0.0, 0.0, "Material inválido.")
    omens = set(active_omens or ())
    before_hits = sum(1 for m in item.mods if m.group in target_groups)
    n_trials = max(1, min(500, int(trials)))
    hits = 0
    total_cost_spent = 0.0
    for _ in range(n_trials):
        res = apply_material(item, material_id, active_omens=omens, rng=r)
        if not res.ok:
            return SimulationSummary(mat.name_es, 0, 0, 0.0, 0.0, 0.0, res.message)
        total_cost_spent += mat.cost_ex + sum(
            CRAFTING_MATERIALS[o].cost_ex
            for o in (res.consumed_omens or ())
            if o in CRAFTING_MATERIALS
        )
        after_hits = sum(1 for m in res.new_item.mods if m.group in target_groups)
        new_mod_hit = bool(
            res.highlighted_mod_id
            and any(m.mod_id == res.highlighted_mod_id and m.group in target_groups for m in res.new_item.mods)
        )
        if after_hits > before_hits or new_mod_hit or (material_id == "vaal" and res.new_item.corrupted_implicit):
            hits += 1
    cost_per_try = total_cost_spent / max(1, n_trials)

    pct = (hits * 100.0) / n_trials
    avg_tries = (100.0 / pct) if pct > 0 else 0.0
    est_cost = avg_tries * cost_per_try if avg_tries > 0 else 0.0
    if pct >= 35:
        advice = "✅ Buena probabilidad: suele salir rápido en pocos intentos."
    elif pct >= 12:
        advice = "⚠️ Riesgo medio: compara el costo estimado contra el Mercado antes de gastar."
    else:
        advice = "🛑 Probabilidad baja / muy cara: considera Fractura, Esencia o comprar en Mercado."
    return SimulationSummary(mat.name_es, n_trials, hits, round(pct, 1), round(avg_tries, 1), round(est_cost, 1), advice)


def build_market_query_from_crafted(item: CraftedItem) -> str:
    """Convierte los mods clave del ítem crafteado en una búsqueda por atributos de Mercado."""
    group_to_alias = {
        "level_melee": "melee_gems",
        "level_proj": "proj_gems",
        "level_spell": "spell_gems",
        "level_all_amu": "spell_gems",
        "spirit_arm": "spirit",
        "spirit_amu": "spirit",
        "life_arm": "life",
        "life_jew": "life",
        "mana_c": "mana",
        "mana_arm": "mana",
        "mana_jew": "mana",
        "max_mana_c": "mana",
        "attack_speed": "attack_speed",
        "cast_speed": "cast_speed",
        "cast_speed_amu": "cast_speed",
        "move_speed": "move_speed",
        "crit_bonus_w": "crit",
        "all_attr_amu": "all_attr",
        "attr_str": "str",
        "attr_dex": "dex",
        "attr_int": "int",
        "res_chaos": "chaos_res",
    }
    tokens: list[str] = []
    seen_alias: set[str] = set()
    total_ele_res = 0
    for m in item.mods:
        if m.group in ("res_fire", "res_cold", "res_light"):
            total_ele_res += m.value
            continue
        alias = group_to_alias.get(m.group)
        if alias and alias not in seen_alias:
            seen_alias.add(alias)
            min_q = max(1, int(m.value * 0.85)) if m.value >= 5 else m.value
            tokens.append(f"{alias}>={min_q}")
    if total_ele_res >= 15:
        tokens.append(f"res>={int(total_ele_res * 0.85)}")
    return " ".join(tokens[:4]) if tokens else "life>=50 res>=20"


# ==============================================================================
# 8. WAYSTONES (PELIGRO), IMPORTAR F10 EQUIPADO Y COMPARADOR ANTES/DESPUÉS
# ==============================================================================
def analyze_waystone_danger(item: CraftedItem, build: Optional[Any] = None) -> dict[str, Any]:
    """Evalúa recompensas y peligros de un Waystone según sus mods y la build activa."""
    drop_pct = 0
    rarity_pct = 0
    pack_pct = 0
    danger_score = 0
    warnings: list[str] = []

    build_blob = ""
    if build is not None:
        build_blob = (
            f"{getattr(build, 'title', '')} {getattr(build, 'class_name', '')} "
            f"{getattr(build, 'ascendancy', '')}"
        ).lower()

    for m in item.mods:
        if m.group == "ws_drop_pct":
            drop_pct += m.value
        elif m.group == "ws_rarity":
            rarity_pct += m.value
        elif m.group == "ws_pack_size":
            pack_pct += m.value
        elif m.group == "ws_minus_max_res":
            danger_score += 3
            warnings.append(f"⛔ -{m.value}% resistencias máximas: riesgo muy alto de one-shot elemental.")
        elif m.group == "ws_less_recovery":
            danger_score += 3
            if "druid" in build_blob or "bear" in build_blob:
                warnings.append(f"⛔ {m.value}% menos recuperación: castiga duro tu sustain melee/Vida.")
            else:
                warnings.append(f"⛔ {m.value}% menos recuperación de Vida y ES.")
        elif m.group == "ws_ele_pen":
            danger_score += 2
            warnings.append(f"⚠️ Penetración elemental ({m.value}%): cuidado con golpes de jefes.")
        elif m.group == "ws_extra_ele":
            danger_score += 2 if m.value >= 30 else 1
            warnings.append(f"⚠️ Monstruos +{m.value}% daño elemental extra.")
        elif m.group == "ws_monster_crit":
            danger_score += 2 if m.value >= 200 else 1
            warnings.append(f"⚠️ Críticos enemigos +{m.value}%: riesgo de picos de daño.")
        elif m.group == "ws_ele_weakness":
            danger_score += 1
            warnings.append(f"⚠️ Maldición Elemental Weakness ({m.value}%): lleva sobre-cap de resistencias.")

    if danger_score >= 5:
        level = "¡PELIGROSO!"
        color = "#f87171"
    elif danger_score >= 2:
        level = "Precaución"
        color = "#fbbf24"
    else:
        level = "Seguro"
        color = "#4ade80"

    return {
        "drop_pct": drop_pct,
        "rarity_pct": rarity_pct,
        "pack_pct": pack_pct,
        "danger_score": danger_score,
        "danger_level": level,
        "danger_color": color,
        "warnings": warnings,
    }


def from_equipped_entry(slot_key: str, entry: dict[str, Any]) -> CraftedItem:
    """Reconstruye un CraftedItem editable a partir de una pieza fijada con F10."""
    sk = (slot_key or "").lower()
    ic_low = str(entry.get("item_class", "") or "").lower()
    fam = str(entry.get("slot_family", "") or "").lower()
    base_id = "ruby_ring"
    if "dagger" in ic_low or "claw" in ic_low:
        base_id = "gothic_dagger"
    elif "mace" in ic_low or "axe" in ic_low or "quarterstaff" in ic_low:
        base_id = "crumbling_maul"
    elif "bow" in ic_low or "crossbow" in ic_low:
        base_id = "dualstring_bow"
    elif "wand" in ic_low or "staff" in ic_low:
        base_id = "attuned_wand"
    elif "sceptre" in ic_low:
        base_id = "omen_sceptre"
    elif fam == "boots" or "boot" in ic_low or sk == "boots":
        base_id = "lizardscale_boots"
    elif fam == "helmet" or "helm" in ic_low or sk == "helmet":
        base_id = "hunter_hood"
    elif fam == "chest" or "body" in ic_low or sk == "chest":
        base_id = "hexer_robe" if float(entry.get("energy_shield", 0) or 0) > float(entry.get("armour", 0) or 0) else "vaal_cuirass"
    elif fam == "amulet" or sk == "amulet":
        base_id = "solar_amulet"
    elif fam == "ring" or "ring" in sk:
        base_id = "ruby_ring"
    elif sk == "weapon":
        base_id = "gothic_dagger"

    it = new_base_item(base_id, ilvl=80)
    it.name = str(entry.get("name") or entry.get("base_type") or it.name)
    it.base_name = str(entry.get("base_type") or it.base_name)
    rar = str(entry.get("rarity") or "Rare").title()
    it.rarity = rar if rar in ("Normal", "Magic", "Rare") else "Rare"

    stat_aliases: list[tuple[tuple[str, ...], str, str, str]] = [
        (("phys_pct",), "prefix", "phys_pct", "{v}% increased Physical Damage"),
        (("flat_phys",), "prefix", "flat_phys", "Adds {v} to Physical Damage"),
        (("flat_cold",), "prefix", "flat_cold_w", "Adds {v} to Cold Damage"),
        (("flat_fire",), "prefix", "flat_fire_w", "Adds {v} to Fire Damage"),
        (("flat_lightning",), "prefix", "flat_light_w", "Adds {v} to Lightning Damage"),
        (("life_total", "life"), "prefix", "life_arm" if base_id in ("vaal_cuirass", "hexer_robe", "lizardscale_boots", "hunter_hood") else "life_jew", "+{v} to maximum Life"),
        (("mana_total", "mana"), "prefix", "mana_jew", "+{v} to maximum Mana"),
        (("spirit",), "prefix", "spirit_amu" if base_id == "solar_amulet" else "spirit_arm", "+{v} to Spirit"),
        (("move_speed_pct", "move_speed"), "prefix", "move_speed", "{v}% increased Movement Speed"),
        (("all_ele_res",), "suffix", "all_res", "+{v}% to all Elemental Resistances"),
        (("fire_res",), "suffix", "res_fire", "+{v}% to Fire Resistance"),
        (("cold_res",), "suffix", "res_cold", "+{v}% to Cold Resistance"),
        (("lightning_res",), "suffix", "res_light", "+{v}% to Lightning Resistance"),
        (("chaos_res",), "suffix", "res_chaos", "+{v}% to Chaos Resistance"),
        (("all_attributes", "all_attr"), "suffix", "all_attr_amu", "+{v} to all Attributes"),
        (("strength",), "suffix", "attr_str", "+{v} to Strength"),
        (("dexterity",), "suffix", "attr_dex", "+{v} to Dexterity"),
        (("intelligence",), "suffix", "attr_int", "+{v} to Intelligence"),
        (("attack_speed_pct", "attack_speed"), "suffix", "attack_speed", "{v}% increased Attack Speed"),
        (("cast_speed_pct", "cast_speed"), "suffix", "cast_speed", "{v}% increased Cast Speed"),
        (("crit_chance",), "suffix", "crit_chance_w", "+{v}% to Critical Hit Chance"),
        (("crit_bonus_pct", "crit_bonus"), "suffix", "crit_bonus_w", "+{v}% to Critical Damage Bonus"),
        (("level_melee", "melee_gem_levels"), "suffix", "level_melee", "+{v} to Level of all Melee Skills"),
        (("level_spell", "spell_gem_levels"), "suffix", "level_spell", "+{v} to Level of all Spell Skills"),
        (("level_projectile", "proj_gem_levels"), "suffix", "level_proj", "+{v} to Level of all Projectile Skills"),
    ]
    stats = dict(entry.get("stats") or {})
    max_side = it.max_per_side()
    has_all_attr = float(stats.get("all_attributes", 0) or stats.get("all_attr", 0) or 0) > 0
    for skeys, kind, grp, tpl in stat_aliases:
        if grp in ("attr_str", "attr_dex", "attr_int") and has_all_attr:
            continue
        if grp in ("flat_phys", "flat_cold_w", "flat_fire_w", "flat_light_w", "phys_pct", "crit_chance_w") and not base_id.startswith(("gothic", "crumbling", "dualstring")):
            continue
        cur_side = len(it.prefixes()) if kind == "prefix" else len(it.suffixes())
        if cur_side >= max_side:
            continue
        raw_val = 0
        for skey in skeys:
            cand = stats.get(skey, 0)
            if cand:
                raw_val = cand
                break
        try:
            v = int(round(float(raw_val or 0)))
        except (TypeError, ValueError):
            v = 0
        if v <= 0:
            continue
        it.mods.append(
            CraftedMod(
                mod_id=_next_mod_id(),
                kind=kind,
                group=grp,
                template=tpl,
                tier=2,
                req_ilvl=60,
                min_val=max(1, int(v * 0.8)),
                max_val=max(v, int(v * 1.2)),
                value=v,
            )
        )
    return it


def compare_crafted_items(before: CraftedItem, after: CraftedItem) -> dict[str, Any]:
    """Compara dos versiones de un ítem crafteado (Antes vs Después)."""
    before_set = [m.render_text() for m in before.mods]
    after_set = [m.render_text() for m in after.mods]
    b_counts: dict[str, int] = {}
    for txt in before_set:
        b_counts[txt] = b_counts.get(txt, 0) + 1
    kept: list[str] = []
    added: list[str] = []
    for txt in after_set:
        if b_counts.get(txt, 0) > 0:
            kept.append(txt)
            b_counts[txt] -= 1
        else:
            added.append(txt)
    removed: list[str] = []
    for txt, rem in b_counts.items():
        removed.extend([txt] * rem)
    return {
        "before_name": f"{before.name} ({before.rarity})",
        "after_name": f"{after.name} ({after.rarity})",
        "before_summary": before.compute_stats_summary() or f"{len(before.mods)} mods",
        "after_summary": after.compute_stats_summary() or f"{len(after.mods)} mods",
        "added_mods": added,
        "removed_mods": removed,
        "kept_mods": kept,
        "quality_delta": after.quality - before.quality,
        "socket_delta": after.sockets - before.sockets,
    }


# ==============================================================================
# 9. GENERADOR "ARMAR TU ÍTEM PERFECTO" -> GUÍA PASO A PASO DE CRAFTEO (PoE 2)
# ==============================================================================
@dataclass
class PerfectItemCraftStep:
    step_num: int
    title: str
    material_id: str
    omen_id: str = ""
    action_detail: str = ""
    why: str = ""
    est_cost_ex: float = 0.0
    success_note: str = ""


@dataclass
class PerfectItemCraftPlan:
    base_id: str
    base_name: str
    item_class: str
    ilvl_required: int
    target_tier: int
    selected_prefixes: list[dict[str, Any]]
    selected_suffixes: list[dict[str, Any]]
    total_est_cost_ex: float
    difficulty_label: str
    warnings: list[str]
    steps: list[PerfectItemCraftStep]
    simulator_steps: list[tuple[str, str]]
    market_query: str


def _pick_tier_spec(md: ModDef, target_tier: int) -> tuple[int, int, int, int]:
    for t in md.tiers:
        if t[0] == target_tier:
            return t
    return min(md.tiers, key=lambda t: abs(t[0] - target_tier))


def _find_matching_essence_id(tags: set[str], greater: bool = False) -> str:
    want_cat = "greater_essence" if greater else "essence"
    for mid, mat in CRAFTING_MATERIALS.items():
        if mat.category == want_cat and mat.essence_tag and mat.essence_tag in tags:
            return mid
    return ""


def _mod_weight_estimate(md: ModDef) -> int:
    grp = (md.group or "").lower()
    if grp.startswith("level_"):
        return 120
    if grp in ("spirit_amu", "spirit_arm", "phys_pct", "move_speed", "crit_bonus_w", "all_attr_amu"):
        return 220
    if grp in ("flat_phys", "crit_chance_w", "attack_speed", "cast_speed", "cast_speed_amu", "res_chaos", "all_res"):
        return 350
    return 700


def _estimate_group_hit_chance(slot_family: str, kind: str, target_group: str, ilvl: int) -> float:
    total_w = 0
    hit_w = 0
    for md in MOD_DEFS:
        if slot_family not in md.families or md.kind != kind:
            continue
        unlocked = [t for t in md.tiers if t[1] <= ilvl]
        if not unlocked:
            continue
        w = _mod_weight_estimate(md)
        total_w += w
        if md.group == target_group:
            hit_w += w
    if total_w <= 0 or hit_w <= 0:
        return 0.08
    return hit_w / float(total_w)


def generate_perfect_item_craft_plan(
    base_id: str,
    desired_mod_groups: list[str],
    target_tier: int = 2,
    include_sockets_quality: bool = True,
    include_vaal: bool = False,
) -> PerfectItemCraftPlan:
    """Genera una hoja de ruta determinista/estadística de crafteo en PoE 2 para los mods elegidos."""
    base = ITEM_BASES.get(base_id) or next(iter(ITEM_BASES.values()))
    t_goal = max(1, min(3, int(target_tier or 2)))
    want_set = list(dict.fromkeys(str(g).strip() for g in (desired_mod_groups or []) if str(g).strip()))

    mod_by_group: dict[str, ModDef] = {
        md.group: md for md in MOD_DEFS if base.slot_family in md.families
    }
    cap = 2 if base.slot_family == "jewel" else 3
    sel_prefixes: list[dict[str, Any]] = []
    sel_suffixes: list[dict[str, Any]] = []
    warnings: list[str] = []

    for grp in want_set:
        md = mod_by_group.get(grp)
        if md is None:
            continue
        t_num, req_ilvl, mn, mx = _pick_tier_spec(md, t_goal)
        info = {
            "group": md.group,
            "kind": md.kind,
            "template": md.template.replace("{v}", f"({mn}–{mx})"),
            "tier": t_num,
            "req_ilvl": req_ilvl,
            "min_val": mn,
            "max_val": mx,
            "tags": list(md.tags),
            "weight": _mod_weight_estimate(md),
        }
        if md.kind == "prefix":
            if len(sel_prefixes) < cap:
                sel_prefixes.append(info)
            else:
                warnings.append(f"Se omitió el prefijo extra '{md.group}' (límite {cap}/{cap}).")
        else:
            if len(sel_suffixes) < cap:
                sel_suffixes.append(info)
            else:
                warnings.append(f"Se omitió el sufijo extra '{md.group}' (límite {cap}/{cap}).")

    all_selected = sel_prefixes + sel_suffixes
    ilvl_req = max((int(m["req_ilvl"]) for m in all_selected), default=65)
    if ilvl_req < 50:
        ilvl_req = max(ilvl_req, 50)

    steps: list[PerfectItemCraftStep] = []
    sim_steps: list[tuple[str, str]] = []
    total_cost = 0.0
    step_no = 1

    def _add_step(
        title: str,
        mat_id: str,
        action_detail: str,
        why: str,
        est_cost: float,
        omen_id: str = "",
        success_note: str = "",
        add_to_sim: bool = True,
    ) -> None:
        nonlocal step_no, total_cost
        total_cost += max(0.0, float(est_cost))
        steps.append(
            PerfectItemCraftStep(
                step_num=step_no,
                title=title,
                material_id=mat_id,
                omen_id=omen_id,
                action_detail=action_detail,
                why=why,
                est_cost_ex=round(max(0.0, float(est_cost)), 1),
                success_note=success_note,
            )
        )
        if add_to_sim:
            if omen_id and omen_id in CRAFTING_MATERIALS:
                sim_steps.append((omen_id, f"Paso {step_no}: Activa {CRAFTING_MATERIALS[omen_id].name_es}"))
            if mat_id in CRAFTING_MATERIALS:
                sim_steps.append((mat_id, f"Paso {step_no}: {title}"))
        step_no += 1

    if not all_selected:
        warnings.append("Elige al menos 1 Prefijo o Sufijo para generar una guía exacta.")

    # 1. Preparación de base, calidad y engarces
    if include_sockets_quality:
        q_mat = base.quality_kind if base.quality_kind in CRAFTING_MATERIALS else ""
        if q_mat:
            q_cost = round(CRAFTING_MATERIALS[q_mat].cost_ex * 4, 1)
            _add_step(
                title=f"Base {base.name} (iLvl ≥ {ilvl_req}) + Calidad 20%",
                mat_id=q_mat,
                action_detail=f"Consigue una base blanca '{base.name}' de iLvl ≥ {ilvl_req} y aplica 4× {CRAFTING_MATERIALS[q_mat].name_es}.",
                why="Sube la calidad a 20% antes de gastar orbes caros (multiplica daño físico o defensas base).",
                est_cost=q_cost,
                success_note="100% garantizado",
            )
        if base.max_sockets > 0:
            s_cost = round(CRAFTING_MATERIALS["artificer"].cost_ex * base.max_sockets, 1)
            _add_step(
                title=f"Abrir {base.max_sockets} engarce(s) para Runas",
                mat_id="artificer",
                action_detail=f"Aplica {base.max_sockets}× Artificer's Orb sobre la base.",
                why="Mucho más barato y seguro antes de corromper el ítem.",
                est_cost=s_cost,
                success_note="100% garantizado",
            )

    # 2. Paso Normal -> Mágico (Esencia normal si coincide, si no Transmutation)
    rem_prefixes = list(sel_prefixes)
    rem_suffixes = list(sel_suffixes)
    used_normal_mod: Optional[dict[str, Any]] = None
    used_normal_ess = ""
    for cand in list(rem_prefixes) + list(rem_suffixes):
        ess_id = _find_matching_essence_id(set(cand["tags"]), greater=False)
        if ess_id:
            used_normal_mod = cand
            used_normal_ess = ess_id
            break

    if used_normal_mod is not None and used_normal_ess:
        ess_mat = CRAFTING_MATERIALS[used_normal_ess]
        _add_step(
            title=f"Normal → Mágico garantizado ({ess_mat.short_tag})",
            mat_id=used_normal_ess,
            action_detail=f"Usa {ess_mat.name_es} sobre la base blanca para asegurar «{used_normal_mod['template']}».",
            why="Garantiza 1 mod deseado desde el primer clic (ahorra decenas de tiradas aleatorias).",
            est_cost=ess_mat.cost_ex,
            success_note="100% mod garantizado (Tier variable)",
        )
        if used_normal_mod["kind"] == "prefix":
            rem_prefixes.remove(used_normal_mod)
        else:
            rem_suffixes.remove(used_normal_mod)
    else:
        _add_step(
            title="Normal → Mágico (Transmutation)",
            mat_id="transmutation",
            action_detail="Aplica Orb of Transmutation sobre la base blanca buscando tu primer mod clave.",
            why="Ninguna esencia normal garantiza los mods elegidos; arranca en base barata (si falla, reforja 3→1).",
            est_cost=CRAFTING_MATERIALS["transmutation"].cost_ex * 5,
            success_note="~5 intentos orientativos",
        )

    # 3. Paso Mágico -> Raro (Esencia Mayor preferentemente del lado opuesto)
    greater_candidates = (rem_suffixes + rem_prefixes) if (used_normal_mod and used_normal_mod["kind"] == "prefix") else (rem_prefixes + rem_suffixes)
    used_greater_mod: Optional[dict[str, Any]] = None
    used_greater_ess = ""
    for cand in greater_candidates:
        ess_id = _find_matching_essence_id(set(cand["tags"]), greater=True)
        if ess_id:
            used_greater_mod = cand
            used_greater_ess = ess_id
            break

    if used_greater_mod is not None and used_greater_ess:
        gmat = CRAFTING_MATERIALS[used_greater_ess]
        _add_step(
            title=f"Mágico → Raro garantizado ({gmat.short_tag})",
            mat_id=used_greater_ess,
            action_detail=f"Aplica {gmat.name_es} para subir a Raro asegurando «{used_greater_mod['template']}».",
            why="Es la forma más determinista de PoE 2 de tener 2 mods útiles desde el arranque en amarillo.",
            est_cost=gmat.cost_ex,
            success_note="100% mod garantizado",
        )
        if used_greater_mod["kind"] == "prefix":
            rem_prefixes.remove(used_greater_mod)
        else:
            rem_suffixes.remove(used_greater_mod)
    else:
        if used_normal_mod is not None and ((used_normal_mod["kind"] == "prefix" and rem_suffixes) or (used_normal_mod["kind"] == "suffix" and rem_prefixes)):
            _add_step(
                title="Rellenar 2.º lado en Mágico (Augmentation)",
                mat_id="augmentation",
                action_detail="Usa Orb of Augmentation para ocupar el lado opuesto en azul antes de subir a Raro.",
                why="Aumenta la chance de arrancar con 2 buenos mods antes de gastar Regal Orb.",
                est_cost=CRAFTING_MATERIALS["augmentation"].cost_ex * 3,
                success_note="Bajo coste",
            )
        _add_step(
            title="Mágico → Raro (Regal Orb)",
            mat_id="regal",
            action_detail="Usa Regal Orb (opcional: combina con Omen of Regal Coronation si quieres asegurar rareza/mod).",
            why="Conserva tus mods azules y abre la puerta al crafteo avanzado con Exalted/Omens.",
            est_cost=CRAFTING_MATERIALS["regal"].cost_ex,
            success_note="Conserva los 2 mods previos",
        )

    # 4. Fractura opcional para crafts exigentes (T1 o >= 4 mods)
    if len(all_selected) >= 4 and base.slot_family != "jewel":
        rarest = min(all_selected, key=lambda m: int(m.get("weight") or 500))
        _add_step(
            title=f"Bloquear el mod más difícil (Fracturing Orb)",
            mat_id="fracturing",
            action_detail=f"Cuando el ítem tenga ≥4 mods y contenga «{rarest['template']}» en T{rarest['tier']}, usa Fracturing Orb.",
            why="Si la fractura cae en tu mod de menor peso, podrás limpiar el resto sin riesgo de perderlo.",
            est_cost=CRAFTING_MATERIALS["fracturing"].cost_ex,
            success_note="25% (1 en 4 mods) — paso opcional de endgame",
            add_to_sim=False,
        )
        warnings.append("Para crafts de 4–6 mods T1/T2, fracturar el mod más raro abarata enormemente el paso final.")

    # 5. Llenar Prefijos y Sufijos restantes con Omens dirigidos
    for m_info in rem_prefixes:
        p_hit = _estimate_group_hit_chance(base.slot_family, "prefix", m_info["group"], ilvl_req)
        avg_tries = max(1.0, min(18.0, 1.0 / max(0.05, p_hit)))
        omen_id = "omen_sinistral_exaltation" if "omen_sinistral_exaltation" in CRAFTING_MATERIALS else ""
        unit_cost = CRAFTING_MATERIALS["exalted"].cost_ex + (CRAFTING_MATERIALS[omen_id].cost_ex if omen_id else 0.0)
        _add_step(
            title=f"Buscar Prefijo: {m_info['template']}",
            mat_id="exalted",
            omen_id=omen_id,
            action_detail="Activa Omen of Sinistral Exaltation + Exalted Orb (asegura que el mod nuevo sea Prefijo).",
            why=f"Aísla el pool de prefijos (~{p_hit * 100:.0f}% de acierto por intento en iLvl {ilvl_req}).",
            est_cost=round(unit_cost * min(avg_tries, 5.0), 1),
            success_note=f"~{avg_tries:.1f} intentos est. (tope práctico en coste)",
        )

    for m_info in rem_suffixes:
        p_hit = _estimate_group_hit_chance(base.slot_family, "suffix", m_info["group"], ilvl_req)
        avg_tries = max(1.0, min(18.0, 1.0 / max(0.05, p_hit)))
        omen_id = "omen_dextral_exaltation" if "omen_dextral_exaltation" in CRAFTING_MATERIALS else ""
        unit_cost = CRAFTING_MATERIALS["exalted"].cost_ex + (CRAFTING_MATERIALS[omen_id].cost_ex if omen_id else 0.0)
        _add_step(
            title=f"Buscar Sufijo: {m_info['template']}",
            mat_id="exalted",
            omen_id=omen_id,
            action_detail="Activa Omen of Dextral Exaltation + Exalted Orb (asegura que el mod nuevo sea Sufijo).",
            why=f"Aísla el pool de sufijos (~{p_hit * 100:.0f}% de acierto por intento en iLvl {ilvl_req}).",
            est_cost=round(unit_cost * min(avg_tries, 5.0), 1),
            success_note=f"~{avg_tries:.1f} intentos est. (tope práctico en coste)",
        )

    # 6. Limpieza quirúrgica (Omen of Whittling + Chaos)
    if len(all_selected) >= 3 and base.slot_family != "jewel":
        w_omen = "omen_whittling" if "omen_whittling" in CRAFTING_MATERIALS else ""
        w_cost = CRAFTING_MATERIALS["chaos"].cost_ex + (CRAFTING_MATERIALS[w_omen].cost_ex if w_omen else 0.0)
        _add_step(
            title="Limpiar mods basura (Whittling + Chaos)",
            mat_id="chaos",
            omen_id=w_omen,
            action_detail="Si entra un mod basura de bajo iLvl, activa Omen of Whittling + Chaos Orb para reemplazar SOLO ese mod.",
            why="Protege tus mods T1/T2 de alto iLvl y evita reiniciar todo el objeto.",
            est_cost=round(w_cost * 2.0, 1),
            success_note="Quirúrgico: revisa qué mod se ilumina en naranja",
        )

    # 7. Divine Orb y Vaal opcional
    if t_goal == 1 and all_selected:
        _add_step(
            title="Pulir valores máximos (Divine Orb)",
            mat_id="divine",
            action_detail="Una vez cerrados todos los mods, aplica Divine Orb para subir rolls dentro de su Tier.",
            why="Solo rentable cuando el ítem ya tiene los mods perfectos.",
            est_cost=CRAFTING_MATERIALS["divine"].cost_ex,
            success_note="Opcional (alto coste)",
            add_to_sim=False,
        )

    if include_vaal:
        v_omen = "omen_corruption" if "omen_corruption" in CRAFTING_MATERIALS else ""
        v_cost = CRAFTING_MATERIALS["vaal"].cost_ex + (CRAFTING_MATERIALS[v_omen].cost_ex if v_omen else 0.0)
        _add_step(
            title="Corrupción final (Vaal Orb)",
            mat_id="vaal",
            omen_id=v_omen,
            action_detail="Activa Omen of Corruption + Vaal Orb como ÚLTIMO paso (solo si ya insertaste runas/calidad).",
            why="Elimina el resultado 'sin cambios' y busca implícito corrupto o engarce extra.",
            est_cost=v_cost,
            success_note="Irreversible — hazlo solo con backup",
        )

    if total_cost >= 250:
        diff_lbl = "Mirror-tier (Muy costoso — compara en Mercado)"
    elif total_cost >= 90:
        diff_lbl = "Alto (Crafteo Premium)"
    elif total_cost >= 25:
        diff_lbl = "Intermedio (Endgame)"
    else:
        diff_lbl = "Accesible (Midgame / SSF)"

    # Construir query de mercado aproximada a partir de los grupos elegidos
    group_to_alias = {
        "level_melee": "melee_gems", "level_melee_amu": "melee_gems", "level_melee_gloves": "melee_gems",
        "level_proj": "proj_gems", "level_proj_amu": "proj_gems", "level_proj_quiver": "proj_gems",
        "level_spell": "spell_gems", "level_all_amu": "spell_gems",
        "level_minion_amu": "minion_gems",
        "spirit_arm": "spirit", "spirit_amu": "spirit",
        "life_arm": "life", "life_jew": "life", "life_belt": "life",
        "max_mana_c": "mana", "mana_c": "mana", "mana_arm": "mana", "mana_jew": "mana",
        "attack_speed": "attack_speed", "attack_speed_gloves": "attack_speed",
        "cast_speed": "cast_speed", "cast_speed_amu": "cast_speed",
        "move_speed": "move_speed", "crit_bonus_w": "crit", "crit_bonus_jew": "crit",
        "all_attr_amu": "all_attr", "attr_str": "str", "attr_dex": "dex", "attr_int": "int",
        "res_chaos": "chaos_res",
    }
    q_tokens: list[str] = []
    seen_q: set[str] = set()
    res_sum = 0
    for m in all_selected:
        g = m["group"]
        if g in ("res_fire", "res_cold", "res_light"):
            res_sum += int(m["min_val"])
            continue
        if g == "all_ele_res":
            res_sum += int(m["min_val"]) * 3
            continue
        alias = group_to_alias.get(g)
        if alias and alias not in seen_q:
            seen_q.add(alias)
            mv = max(1, int(m["min_val"] * 0.85)) if int(m["min_val"]) >= 5 else int(m["min_val"])
            q_tokens.append(f"{alias}>={mv}")
    if res_sum >= 15:
        q_tokens.append(f"res>={int(res_sum * 0.85)}")
    mkt_q = " ".join(q_tokens[:4]) if q_tokens else "life>=50 res>=20"

    return PerfectItemCraftPlan(
        base_id=base.id,
        base_name=base.name,
        item_class=base.item_class,
        ilvl_required=ilvl_req,
        target_tier=t_goal,
        selected_prefixes=sel_prefixes,
        selected_suffixes=sel_suffixes,
        total_est_cost_ex=round(total_cost, 1),
        difficulty_label=diff_lbl,
        warnings=warnings,
        steps=steps,
        simulator_steps=sim_steps,
        market_query=mkt_q,
    )


# ==============================================================================
# 10. PARSER UNIVERSAL: ÍTEM DE MOBALYTICS / PoE 2 CTRL+C / BUILD -> ÍTEM PERFECTO
# ==============================================================================
@dataclass
class ParsedCraftTarget:
    base_id: str
    base_name: str
    item_label: str
    desired_mod_groups: list[str]
    target_tier: int
    unmatched_lines: list[str]
    source_kind: str  # "mobalytics_text" | "poe2_clipboard" | "build_slot"


_SLOT_HINT_TO_BASE_ID: dict[str, str] = {
    "weapon": "gothic_dagger",
    "offhand": "tasseled_focus",
    "quiver": "broadhead_quiver",
    "focus": "tasseled_focus",
    "shield": "tower_shield",
    "helmet": "hunter_hood",
    "chest": "vaal_cuirass",
    "body": "vaal_cuirass",
    "armour": "vaal_cuirass",
    "gloves": "gauze_wraps",
    "boots": "lizardscale_boots",
    "ring": "ruby_ring",
    "ring1": "ruby_ring",
    "ring2": "ruby_ring",
    "amulet": "solar_amulet",
    "belt": "heavy_belt",
}

_CRAFT_KEYWORD_TO_BASE: tuple[tuple[tuple[str, ...], str], ...] = (
    (("ritual dagger", "crescent dagger"), "ritual_dagger"),
    (("midnight dirk", "obsidian dagger", "bloodletting dagger", "charged dirk", "hexed blade", "honed dagger", "dagger", "daga"), "gothic_dagger"),
    (("quarterstaff", "bastón de guerra"), "gothic_quarterstaff"),
    (("spear", "lanza"), "seaglass_spear"),
    (("crossbow", "ballesta"), "bombard_crossbow"),
    (("quiver", "carcaj"), "broadhead_quiver"),
    (("focus", "foco"), "tasseled_focus"),
    (("tower shield", "shield", "escudo"), "tower_shield"),
    (("ruination maul", "two hand mace", "mace", "maul", "hammer", "sword", "axe", "maza", "espada", "hacha", "flail"), "crumbling_maul"),
    (("gemini bow", "dualstring bow", "bow", "arco"), "dualstring_bow"),
    (("attuned wand", "wand", "varita"), "attuned_wand"),
    (("omen sceptre", "sceptre", "cetro", "staff", "bastón", "baston"), "omen_sceptre"),
    (("vile robe", "silk robe", "energy shield robe", "robe", "vestment", "túnica", "tunica"), "hexer_robe"),
    (("falconer jacket",), "falconer_jacket"),
    (("reckoner jacket",), "reckoner_jacket"),
    (("utzaal cuirass", "cuirass", "plate", "body armour", "chest", "armadura corporal", "pechera", "brigandine", "coat", "vest"), "vaal_cuirass"),
    (("bladed shoes",), "bladed_shoes"),
    (("wrapped sandals", "sandals"), "expert_sandals"),
    (("dragonscale boots", "greaves", "slippers", "shoes", "boots", "botas"), "lizardscale_boots"),
    (("gauze wraps", "titan gauntlets", "silk gloves", "spined bracers", "gloves", "guantes", "wraps", "gauntlets", "mitts", "bracers"), "gauze_wraps"),
    (("heavy belt", "fine belt", "utility belt", "double belt", "mail belt", "belt", "cinturón", "cinturon"), "heavy_belt"),
    (("faridun mask",), "faridun_mask"),
    (("kamasa tiara", "tiara"), "tiara_helmet"),
    (("greathelm",), "greathelm_armour"),
    (("viper cap", "helmet", "hood", "helm", "crown", "circlet", "mask", "casco", "capucha"), "hunter_hood"),
    (("lunar amulet",), "lunar_amulet"),
    (("stellar amulet",), "stellar_amulet"),
    (("gold amulet",), "gold_amulet"),
    (("amber amulet",), "amber_amulet"),
    (("jade amulet",), "jade_amulet"),
    (("lapis amulet",), "lapis_amulet"),
    (("crimson amulet",), "crimson_amulet"),
    (("azure amulet",), "azure_amulet"),
    (("bloodstone amulet",), "bloodstone_amulet"),
    (("solar amulet", "amulet", "amuleto"), "solar_amulet"),
    (("sapphire ring",), "sapphire_ring"),
    (("topaz ring",), "topaz_ring"),
    (("amethyst ring",), "amethyst_ring"),
    (("prismatic ring",), "prismatic_ring"),
    (("breach ring",), "breach_ring"),
    (("iron ring",), "iron_ring"),
    (("emerald ring",), "emerald_ring"),
    (("gold ring",), "gold_ring"),
    (("unset ring",), "unset_ring"),
    (("ruby ring", "ring", "anillo"), "ruby_ring"),
)

_CRAFT_MOD_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"increased\s+physical\s+damage|daño\s+f[ií]sico\s+aumentado", re.I), ("phys_pct",)),
    (re.compile(r"(?:adds|añade|agrega)\b.*\b(?:physical\s+damage|daño\s+f[ií]sico)", re.I), ("flat_phys", "flat_phys_jew")),
    (re.compile(r"(?:adds|añade|agrega)\b.*\b(?:fire\s+damage|daño\s+de\s+fuego)", re.I), ("flat_fire_w", "flat_fire_jew")),
    (re.compile(r"(?:adds|añade|agrega)\b.*\b(?:cold\s+damage|daño\s+de\s+fr[ií]o)", re.I), ("flat_cold_w", "flat_cold_jew")),
    (re.compile(r"(?:adds|añade|agrega)\b.*\b(?:lightning\s+damage|daño\s+de\s+rayo)", re.I), ("flat_light_w", "flat_light_jew")),
    (re.compile(r"damage\s+with\s+bow\s+skills|daño\s+con\s+habilidades\s+de\s+arco", re.I), ("bow_dmg_quiver",)),
    (re.compile(r"projectile\s+speed|velocidad\s+de\s+proyectil", re.I), ("proj_speed_quiver",)),
    (re.compile(r"accuracy\s+rating|precisi[oó]n", re.I), ("accuracy",)),
    (re.compile(r"attack\s+speed|velocidad\s+de\s+ataque", re.I), ("attack_speed", "attack_speed_gloves")),
    (re.compile(r"cast\s+speed|velocidad\s+de\s+lanzamiento", re.I), ("cast_speed", "cast_speed_amu")),
    (re.compile(r"critical\s+hit\s+chance\s+for\s+spells|cr[ií]tico.*hechiz", re.I), ("crit_spell",)),
    (re.compile(r"critical\s+damage\s+bonus|bonificaci[oó]n\s+de\s+daño\s+cr[ií]tico|daño\s+cr[ií]tico", re.I), ("crit_bonus_w", "crit_bonus_jew")),
    (re.compile(r"critical\s+hit\s+chance|probabilidad\s+de\s+(?:golpe|impacto)\s+cr[ií]tico", re.I), ("crit_chance_w", "crit_chance_jew")),
    (re.compile(r"level\s+of\s+all\s+melee\s+skills|nivel.*habilidades.*cuerpo\s+a\s+cuerpo", re.I), ("level_melee", "level_melee_amu", "level_melee_gloves")),
    (re.compile(r"level\s+of\s+all\s+projectile\s+skills|nivel.*habilidades.*proyectil", re.I), ("level_proj", "level_proj_amu", "level_proj_quiver")),
    (re.compile(r"level\s+of\s+all\s+minion\s+skills|nivel.*habilidades.*esbirro", re.I), ("level_minion_amu",)),
    (re.compile(r"level\s+of\s+all\s+skill\s+gems|nivel.*todas\s+las\s+gemas", re.I), ("level_all_skills_amu",)),
    (re.compile(r"level\s+of\s+all\s+(?:spell|cold|fire|lightning|chaos)\s+skills|nivel.*habilidades.*hechiz", re.I), ("level_spell", "level_all_amu")),
    (re.compile(r"spell\s+damage|daño\s+de\s+hechiz", re.I), ("spell_dmg", "spell_dmg_amu")),
    (re.compile(r"extra\s+cold\s+damage|daño\s+de\s+fr[ií]o\s+extra", re.I), ("gain_cold_c",)),
    (re.compile(r"extra\s+lightning\s+damage|daño\s+de\s+rayo\s+extra", re.I), ("gain_light_c",)),
    (re.compile(r"extra\s+fire\s+damage|daño\s+de\s+fuego\s+extra", re.I), ("gain_fire_c",)),
    (re.compile(r"movement\s+speed|velocidad\s+de\s+movimiento", re.I), ("move_speed",)),
    (re.compile(r"to\s+spirit|a\s+esp[ií]ritu|\bspirit\b", re.I), ("spirit_arm", "spirit_amu")),
    (re.compile(r"mana\s+regeneration|regeneraci[oó]n\s+de\s+man[aá]", re.I), ("mana_regen_c", "mana_regen_jew")),
    (re.compile(r"increased\s+maximum\s+energy\s+shield", re.I), ("es_pct_amu",)),
    (re.compile(r"to\s+maximum\s+energy\s+shield", re.I), ("es_flat_jew", "def_flat")),
    (re.compile(r"increased\s+armour\s+and\s+evasion", re.I), ("global_def_amu", "def_pct")),
    (re.compile(r"maximum\s+life|vida\s+m[aá]xima", re.I), ("life_arm", "life_jew", "life_belt")),
    (re.compile(r"maximum\s+mana|man[aá]\s+m[aá]ximo", re.I), ("max_mana_c", "mana_arm", "mana_jew")),
    (re.compile(r"increased\s+(?:armour|evasion|energy\s+shield)|armadura,\s*evasi[oó]n", re.I), ("def_pct",)),
    (re.compile(r"to\s+(?:armour|evasion\s+rating|maximum\s+energy\s+shield)|(?:armadura|evasi[oó]n|escudo\s+de\s+energ[ií]a)", re.I), ("def_flat",)),
    (re.compile(r"all\s+elemental\s+resistances|todas\s+las\s+resistencias", re.I), ("all_ele_res", "res_fire", "res_cold", "res_light")),
    (re.compile(r"fire\s+resistance|resistencia\s+al\s+fuego", re.I), ("res_fire",)),
    (re.compile(r"cold\s+resistance|resistencia\s+al\s+fr[ií]o", re.I), ("res_cold",)),
    (re.compile(r"lightning\s+resistance|resistencia\s+al\s+rayo", re.I), ("res_light",)),
    (re.compile(r"chaos\s+resistance|resistencia\s+al\s+caos", re.I), ("res_chaos",)),
    (re.compile(r"all\s+attributes|todos\s+los\s+atributos", re.I), ("all_attr_amu",)),
    (re.compile(r"to\s+strength|\bfuerza\b", re.I), ("attr_str",)),
    (re.compile(r"to\s+dexterity|\bdestreza\b", re.I), ("attr_dex",)),
    (re.compile(r"to\s+intelligence|\binteligencia\b", re.I), ("attr_int",)),
    (re.compile(r"charm\s+slot|ranura.*talism", re.I), ("charm_slots_belt",)),
    (re.compile(r"flask\s+charges\s+gained|cargas\s+de\s+frasco", re.I), ("flask_charges_belt",)),
    (re.compile(r"rarity\s+of\s+items|rareza\s+de\s+objetos", re.I), ("rarity_low", "rarity_prefix_jew")),
    (re.compile(r"regenerate\s+.*\blife\s+per\s+second|regeneraci[oó]n\s+de\s+vida", re.I), ("life_regen_low",)),
    (re.compile(r"light\s+radius|radio\s+de\s+luz", re.I), ("light_radius_w",)),
)


def _detect_craft_base_id(header_text: str, item_class: str = "", slot_hint: str = "") -> str:
    blob = f"{header_text}\n{item_class}".lower()
    for bid, bspec in ITEM_BASES.items():
        if bspec.slot_family == "waystone":
            continue
        if bspec.name.lower() in blob or bspec.id.lower() in blob:
            return bid
    for keywords, bid in _CRAFT_KEYWORD_TO_BASE:
        if any(kw in blob for kw in keywords):
            return bid
    sh = (slot_hint or "").strip().lower()
    if sh in _SLOT_HINT_TO_BASE_ID:
        return _SLOT_HINT_TO_BASE_ID[sh]
    return "gothic_dagger"


def _strip_craft_mod_noise(line: str) -> str:
    s = (line or "").strip()
    s = re.sub(r"^[•\-*·▪►✅🎯⚡+]+\s*", "", s) if not re.match(r"^\+\s*[\d#(]", s) else s
    s = re.sub(r"\s*\{[^}]*\}\s*", " ", s)
    s = re.sub(r"\s*\((?:crafted|implicit|enchant|rune|fractured|desecrated|tier\s*\d+|t\d+)\)\s*", " ", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _looks_like_metadata_line(line: str) -> bool:
    low = (line or "").strip().lower()
    if not low or low.startswith("---") or low.startswith("==="):
        return True
    if low.startswith("{") and low.endswith("}"):
        return True
    skip_prefixes = (
        "item class:", "clase de objeto:", "rarity:", "rareza:", "requires", "requiere",
        "requirements:", "requisitos:", "level:", "nivel:", "item level:", "nivel de objeto:",
        "quality:", "calidad:", "sockets:", "engastes:", "armour:", "armadura:", "evasion",
        "energy shield:", "escudo de energía:", "physical damage:", "daño físico:",
        "elemental damage:", "cold damage:", "fire damage:", "lightning damage:", "chaos damage:",
        "critical hit chance:", "attacks per second:", "weapon range:", "reload time:",
        "block chance:", "str:", "dex:", "int:", "corrupted", "unidentified", "mirrored",
        "fractured item", "split", "nota:", "note:", "base:", "prioridad", "drop /", "craft /",
    )
    return any(low.startswith(p) for p in skip_prefixes)


def parse_item_for_perfect_craft(
    raw_input: str | dict[str, Any],
    slot_hint: str = "",
) -> ParsedCraftTarget:
    """Convierte texto pegado de Mobalytics, Ctrl+C de PoE 2 o una ranura de build en mods de Ítem Perfecto."""
    source_kind = "mobalytics_text"
    item_label = ""
    header_parts: list[str] = []
    item_class = ""
    candidate_lines: list[str] = []
    raw_all_text = ""

    if isinstance(raw_input, dict):
        source_kind = "build_slot"
        nm = str(raw_input.get("name") or "").strip()
        bt = str(raw_input.get("base_type") or "").strip()
        item_class = str(raw_input.get("item_class") or "").strip()
        slot_hint = slot_hint or str(raw_input.get("slot") or "").strip()
        item_label = nm or bt or slot_hint.title() or "Pieza de build"
        if nm:
            header_parts.append(nm)
        if bt:
            header_parts.append(bt)
        candidate_lines = [str(m).strip() for m in (raw_input.get("mods") or []) if str(m).strip()]
        raw_all_text = " ".join(header_parts + candidate_lines)
    else:
        txt = str(raw_input or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        raw_all_text = txt
        if "Item Class:" in txt or "Clase de objeto:" in txt or "Rarity:" in txt or "Rareza:" in txt:
            source_kind = "poe2_clipboard"
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        for ln in lines:
            low = ln.lower()
            if low.startswith(("item class:", "clase de objeto:")):
                item_class = ln.split(":", 1)[1].strip()
                header_parts.append(item_class)
                continue
            if low.startswith(("rarity:", "rareza:")):
                continue
            if _looks_like_metadata_line(ln):
                continue
            if not item_label and len(ln) <= 65 and not re.search(r"(?:\+\s*[\d(]|%|increased|adds|añade|to\s+(?:maximum|level|spirit|strength|dexterity|intelligence|all\s+attributes|accuracy|critical)|resistance|speed|damage|regenerat)", low):
                item_label = ln
                header_parts.append(ln)
                continue
            if len(header_parts) < 3 and len(ln) <= 50 and not re.search(r"(?:%|\+\s*[\d(]|adds\s|añade\s|increased|maximum|resistance|to\s+(?:spirit|level|strength|dexterity|intelligence|all\s+attributes|accuracy|critical))", low):
                header_parts.append(ln)
                continue
            if re.search(r"(?:increased|adds|añade|agrega|\+\s*[\d(]|to\s+|resistance|resistencia|speed|velocidad|damage|daño|level|nivel|life|vida|mana|maná|spirit|espíritu|critical|crítico|strength|dexterity|intelligence|attributes|rarity|rareza|regenerat|accuracy)", low):
                candidate_lines.append(ln)
            elif len(ln) >= 6:
                header_parts.append(ln)

    base_id = _detect_craft_base_id("\n".join(header_parts) or raw_all_text[:240], item_class=item_class, slot_hint=slot_hint)
    base = ITEM_BASES.get(base_id) or next(iter(ITEM_BASES.values()))
    mod_by_group: dict[str, ModDef] = {md.group: md for md in MOD_DEFS if base.slot_family in md.families}
    cap = 2 if base.slot_family == "jewel" else 3

    matched_prefixes: list[str] = []
    matched_suffixes: list[str] = []
    unmatched: list[str] = []
    seen_groups: set[str] = set()
    t1_hits = 0

    for raw_ln in candidate_lines:
        if re.search(r"\((?:implicit|rune|enchant)\)\s*$", raw_ln.strip(), re.I):
            continue
        clean = _strip_craft_mod_noise(raw_ln)
        if len(clean) < 4:
            continue
        if re.search(r"\b(?:t1|tier\s*1)\b", raw_ln, re.I):
            t1_hits += 1
        nums = [int(x) for x in re.findall(r"\d+", clean)]
        avg_num = (sum(nums[:2]) / 2.0) if (len(nums) >= 2 and ("to" in clean.lower() or "-" in clean)) else (float(nums[0]) if nums else 0.0)

        matched_any = False
        for pat, candidate_groups in _CRAFT_MOD_PATTERNS:
            if not pat.search(clean):
                continue
            is_all_ele_res = bool(re.search(r"all\s+elemental\s+resistances|todas\s+las\s+resistencias", clean, re.I))
            for grp in candidate_groups:
                md = mod_by_group.get(grp)
                if md is None:
                    continue
                matched_any = True
                if grp in seen_groups:
                    continue
                # Inferir si el valor pegado se acerca a T1
                if md.tiers and avg_num > 0:
                    t1_min = md.tiers[0][2]
                    if avg_num >= t1_min * 0.95:
                        t1_hits += 1
                if md.kind == "prefix" and len(matched_prefixes) < cap:
                    matched_prefixes.append(grp)
                    seen_groups.add(grp)
                    if is_all_ele_res:
                        break
                elif md.kind == "suffix" and len(matched_suffixes) < cap:
                    matched_suffixes.append(grp)
                    seen_groups.add(grp)
                    if is_all_ele_res:
                        break
            if matched_any:
                break
        if not matched_any:
            unmatched.append(clean)

    target_tier = 1 if (t1_hits >= 1 or re.search(r"\b(?:t1|tier\s*1)\b", raw_all_text, re.I)) else 2
    return ParsedCraftTarget(
        base_id=base.id,
        base_name=base.name,
        item_label=item_label or base.name,
        desired_mod_groups=matched_prefixes + matched_suffixes,
        target_tier=target_tier,
        unmatched_lines=unmatched[:6],
        source_kind=source_kind,
    )
