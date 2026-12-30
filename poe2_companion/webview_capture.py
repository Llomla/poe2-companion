"""
Subproceso independiente con pywebview (Microsoft Edge WebView2 nativo en Windows)
para visualizar builds de Mobalytics y extraerlas:
- ⚡ Captura Profunda Automática en 1 Clic (extrae el estado Apollo __PRELOADED_STATE__ de Mobalytics
  -passiveTree.selectedSlugs- y fragmentos Next.js/RSC, recorre variantes en pantalla y captura
  gemas, soportes, nodos reales del árbol pasivo y slots de equipo con sus stats).
- 📥 Captura Manual variante por variante si el usuario prefiere personalizar rangos de nivel.

Nota: No automatiza ni elude ningún reto anti-bot; la ventana es visible y controlada por el usuario.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .storage import DATA_DIR, ensure_data_dir


INJECT_TOOLBAR_JS = r"""
(function() {
    if (document.getElementById('poe2-comp-bar')) {
        window.__poe2CaptureState = 'ready';
        return;
    }
    window.__poe2CaptureState = 'injecting';

    const bar = document.createElement('div');
    bar.id = 'poe2-comp-bar';
    bar.style.cssText = [
        'position: fixed',
        'top: 0',
        'left: 0',
        'right: 0',
        'z-index: 2147483647',
        'background: linear-gradient(90deg, #141218 0%, #241b12 50%, #141218 100%)',
        'border-bottom: 2px solid #d49b3c',
        'color: #f0e6d2',
        'font-family: Segoe UI, system-ui, sans-serif',
        'font-size: 13px',
        'padding: 8px 14px',
        'display: flex',
        'align-items: center',
        'justify-content: space-between',
        'gap: 10px',
        'box-shadow: 0 4px 16px rgba(0,0,0,0.80)'
    ].join(';');

    bar.innerHTML = `
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <strong style="color:#f0a843;font-size:14px;">⚔️ PoE 2 Companion</strong>
            <button id="poe2-btn-auto-all"
                style="background:linear-gradient(180deg,#c96f22,#964b12);color:#fff;border:1px solid #ffd27d;border-radius:5px;padding:5px 13px;font-weight:700;cursor:pointer;">
                ⚡ Captura Profunda en 1 Clic (Todas las Variantes)
            </button>
            <span style="color:#776e60;">|</span>
            <input id="poe2-stage-name" type="text" placeholder="Etapa actual"
                style="background:#0d0c10;color:#fff;border:1px solid #6b5328;border-radius:4px;padding:4px 7px;width:135px;" />
            <input id="poe2-min-lvl" type="number" min="1" max="100" value="1"
                style="background:#0d0c10;color:#fff;border:1px solid #6b5328;border-radius:4px;padding:4px 5px;width:48px;" />
            <span>-</span>
            <input id="poe2-max-lvl" type="number" min="1" max="100" value="100"
                style="background:#0d0c10;color:#fff;border:1px solid #6b5328;border-radius:4px;padding:4px 5px;width:52px;" />
            <button id="poe2-btn-capture"
                style="background:#262331;color:#f0d8a8;border:1px solid #7c6236;border-radius:5px;padding:5px 10px;font-weight:600;cursor:pointer;">
                📥 Añadir Variante
            </button>
            <span id="poe2-cap-status" style="color:#6ee787;font-weight:600;">Listo</span>
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
            <button id="poe2-btn-finish"
                style="background:#217639;color:#fff;border:1px solid #4ade80;border-radius:5px;padding:5px 13px;font-weight:700;cursor:pointer;">
                ✅ Guardar y Cerrar
            </button>
        </div>
    `;
    document.body.style.paddingTop = '52px';
    document.body.appendChild(bar);
    window.__poe2CaptureState = 'ready';
    try {
        if (window.pywebview && window.pywebview.api && window.pywebview.api.report_state) {
            window.pywebview.api.report_state('ready');
        }
    } catch (e) {}

    const sleep = (ms) => new Promise(res => setTimeout(res, ms));

    function contentFingerprint() {
        const root = document.querySelector('main') || document.body;
        const text = (root && root.innerText ? root.innerText : '');
        const active = Array.from(document.querySelectorAll('[role="tab"][aria-selected="true"]'))
            .map(e => (e.innerText || '').trim().replace(/\s+/g, ' ')).join('|');
        const sockets = Array.from(document.querySelectorAll('[data-socket-skill-slug]'))
            .map(e => e.getAttribute('data-socket-skill-slug') || '').join(',');
        return active + '#' + sockets + '#' + text.length + '#' + text.slice(0, 1500) + '#' + text.slice(-1500);
    }

    async function waitForContentChange(previous, attempts) {
        for (let i = 0; i < (attempts || 16); i++) {
            await sleep(250);
            if (contentFingerprint() !== previous) return true;
        }
        return false;
    }

    function findVariantTabs() {
        // Mobalytics repite los tabs [role="tab"] varias veces por responsive:
        // deduplicamos por texto y conservamos solo los visibles.
        const navNoise = /^(overview|builds|tier lists|planner|guides|login|sign in|poe 2|comments|discussion)$/i;
        const seen = new Set();
        const valid = [];
        for (const el of document.querySelectorAll('[role="tab"]')) {
            if (bar.contains(el)) continue;
            const rect = el.getBoundingClientRect();
            if (rect.width < 25 || rect.height < 10) continue;
            const txt = (el.innerText || '').trim().replace(/\s+/g, ' ');
            if (!txt || txt.length < 3 || txt.length > 48 || navNoise.test(txt)) continue;
            const key = txt.toLowerCase();
            if (seen.has(key)) continue;
            seen.add(key);
            valid.push({ el, label: txt });
        }
        if (valid.length < 2) return [];
        // Si hay pestañas claramente de progresión, nos quedamos con esas; si no, con todas.
        const progRegex = /\b(act\s*\d|level|start|early|mid|end|late|map|bis|budget|crit|tank|totem|campaign|setup|starter)\b/i;
        const prog = valid.filter(t => progRegex.test(t.label));
        return (prog.length >= 2 ? prog : valid).slice(0, 12);
    }

    function guessActiveVariant() {
        const seen = new Set();
        for (const el of document.querySelectorAll('[role="tab"][aria-selected="true"]')) {
            if (bar.contains(el)) continue;
            const t = (el.innerText || '').trim().replace(/\s+/g, ' ');
            if (!t || seen.has(t)) continue;
            seen.add(t);
            if (t.length >= 3 && t.length <= 48) return t;
        }
        return 'Etapa Principal';
    }

    function inferLevels(label, idx, total) {
        const low = (label || '').toLowerCase();
        if (/\bact\s*1\b/.test(low) && !/\bact\s*3\b/.test(low)) return [1, 16];
        if (/\bact\s*2\b/.test(low)) return [16, 32];
        if (/\bact\s*3\b/.test(low)) return [32, 45];
        if (/\bact\s*4\b/.test(low)) return [45, 58];
        const m = low.match(/(?<!\.)\b(?:lvl?|level|nivel)?\s*(\d{1,2})\s*(?:[-–]|\b(?:to|a)\b)\s*(\d{1,3})\b(?!\.)/);
        if (m) {
            const lo = parseInt(m[1], 10), hi = parseInt(m[2], 10);
            if (lo >= 1 && hi <= 100 && lo <= hi) return [lo, hi];
        }
        const mMaps = low.match(/(?:lvl?|level|nivel)?\s*(\d{1,2})\s*(?:[-–]|\b(?:to|a)\b)\s*(?:maps?|mapping|endgame)/);
        if (mMaps) {
            const lo = parseInt(mMaps[1], 10);
            if (lo >= 1 && lo <= 65) return [lo, 65];
        }
        if (low.includes('level') || low.includes('start') || low.includes('early') || low.includes('campaign')) return [1, 45];
        if (low.includes('mid') || low.includes('transition')) return [45, 72];
        if (low.includes('end') || low.includes('late') || low.includes('map') || low.includes('bis')) return [65, 100];
        if (total > 1) {
            const step = Math.max(15, Math.floor(90 / total));
            const lo = 1 + idx * step;
            const hi = (idx === total - 1) ? 100 : Math.min(99, (idx + 1) * step);
            return [lo, hi];
        }
        return [1, 100];
    }

    function harvestNextJsEmbeddedData(variantIndex, variantId) {
        const embeddedPassives = [];
        const embeddedItems = [];
        const embeddedSkills = [];
        const recommendedGear = {};

        function resolveRef(val, rootState, visitedRefs) {
            let cur = val;
            let guard = 0;
            while (cur && typeof cur === 'object' && typeof cur.__ref === 'string' && rootState && guard < 6) {
                const refKey = cur.__ref;
                if (visitedRefs && visitedRefs.has(refKey)) break;
                if (visitedRefs) visitedRefs.add(refKey);
                const resolved =
                    rootState[refKey] ||
                    (rootState.apolloState && rootState.apolloState[refKey]) ||
                    (rootState.cache && rootState.cache[refKey]) ||
                    (rootState.data && rootState.data[refKey]) ||
                    null;
                if (!resolved || typeof resolved !== 'object') break;
                cur = resolved;
                guard++;
            }
            return cur;
        }

        function normSlotKey(raw) {
            const s = String(raw || '').toLowerCase().replace(/[^a-z0-9]/g, '');
            if (!s) return '';
            if (s === 'weapon' || s === 'weapon1' || s === 'mainhand' || s === 'primaryweapon' || s === 'leftweapon') return 'weapon';
            if (s === 'offhand' || s === 'weapon2' || s === 'secondaryweapon' || s === 'rightweapon' || s === 'shield' || s === 'focus' || s === 'quiver') return 'offhand';
            if (s.includes('helm') || s === 'head') return 'helmet';
            if (s.includes('body') || s.includes('chest') || s === 'armour') return 'chest';
            if (s.includes('glove') || s === 'hands') return 'gloves';
            if (s.includes('boot') || s === 'feet') return 'boots';
            if (s.includes('amulet') || s === 'neck') return 'amulet';
            if (s === 'ring' || s === 'ring1' || s === 'leftring' || s === 'ringleft') return 'ring1';
            if (s === 'ring2' || s === 'rightring' || s === 'ringright') return 'ring2';
            if (s.includes('belt') || s === 'waist') return 'belt';
            if (s === 'flask1' || s === 'lifeflask') return 'flask1';
            if (s === 'flask2' || s === 'manaflask') return 'flask2';
            if (s === 'charm1') return 'charm1';
            if (s === 'charm2') return 'charm2';
            if (s === 'charm3') return 'charm3';
            return '';
        }

        function recordGearSlot(sk, rawObj, rootState) {
            if (!sk || recommendedGear[sk]) return;
            const obj = resolveRef(rawObj, rootState, new Set());
            if (!obj || typeof obj !== 'object') return;
            const itemCandidate = resolveRef(obj.item || obj.equipmentItem || obj.genericItem || obj, rootState, new Set());
            if (!itemCandidate || typeof itemCandidate !== 'object') return;
            const rawSlug = String(itemCandidate.slug || obj.slug || '').trim();
            const iName = String(
                itemCandidate.name || itemCandidate.itemName || itemCandidate.title ||
                itemCandidate.displayName || (rawSlug ? rawSlug.replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase()) : '')
            ).trim();
            const baseObj = resolveRef(itemCandidate.baseItem || itemCandidate.itemBase || null, rootState, new Set());
            const iBase = String(
                itemCandidate.baseType || itemCandidate.baseName || itemCandidate.base ||
                (baseObj && baseObj.name ? baseObj.name : '')
            ).trim();
            if (!iName && !iBase) return;
            const rawRar = String(itemCandidate.rarity || obj.rarity || 'Rare').trim();
            const rar = /unique/i.test(rawRar) ? 'Unique' : (/magic/i.test(rawRar) ? 'Magic' : 'Rare');
            const mods = [];
            const rawMods = itemCandidate.mods || itemCandidate.explicitMods || itemCandidate.implicitMods || itemCandidate.stats || itemCandidate.affixes || [];
            if (Array.isArray(rawMods)) {
                for (const m of rawMods.slice(0, 6)) {
                    const mObj = resolveRef(m, rootState, new Set());
                    const txt = typeof mObj === 'string' ? mObj : (mObj?.text || mObj?.name || mObj?.label || '');
                    if (txt) mods.push(String(txt).trim().slice(0, 95));
                }
            }
            const runes = [];
            const rawRunes = itemCandidate.runes || itemCandidate.socketedItems || itemCandidate.augments || [];
            if (Array.isArray(rawRunes)) {
                for (const r of rawRunes.slice(0, 3)) {
                    const rObj = resolveRef(r, rootState, new Set());
                    const rt = typeof rObj === 'string' ? rObj : (rObj?.name || '');
                    if (rt) runes.push(String(rt).trim());
                }
            }
            const finalName = iName || iBase;
            const finalBase = iBase || iName;
            recommendedGear[sk] = {
                slot: sk,
                name: finalName,
                base_type: finalBase,
                rarity: rar,
                priority: Number(obj.priority || itemCandidate.priority || 0) || 0,
                runes,
                mods,
            };
            embeddedItems.push(sk + ': ' + finalName + (finalBase && finalBase.toLowerCase() !== finalName.toLowerCase() ? ' (' + finalBase + ')' : ''));
        }

        function collectVariantGear(obj, depth, seenObjs, rootState) {
            if (!obj || typeof obj !== 'object' || depth > 12) return;
            const cur = resolveRef(obj, rootState, new Set());
            if (!cur || typeof cur !== 'object') return;
            if (seenObjs) {
                if (seenObjs.has(cur)) return;
                seenObjs.add(cur);
            }
            if (Array.isArray(cur)) {
                for (const it of cur) collectVariantGear(it, depth + 1, seenObjs, rootState);
                return;
            }
            const rawSlot = cur.slot || cur.slotKey || cur.slotType || cur.equipmentSlot || '';
            const sk = normSlotKey(rawSlot);
            if (sk) {
                recordGearSlot(sk, cur, rootState);
            }
            for (const k of Object.keys(cur)) {
                if (k === 'passiveTree' || k === '__typename') continue;
                const val = cur[k];
                const keySlot = normSlotKey(k);
                if (keySlot && val && typeof val === 'object' && !Array.isArray(val)) {
                    recordGearSlot(keySlot, val, rootState);
                }
                collectVariantGear(val, depth + 1, seenObjs, rootState);
            }
        }
        const idx = (typeof variantIndex === 'number') ? variantIndex : -1;
        const wantId = (typeof variantId === 'string' && variantId) ? variantId : '';

        // Mobalytics guarda el árbol en el estado Apollo __PRELOADED_STATE__, dentro de
        // buildVariants.values[*].passiveTree. Los nodos se exponen como "node-50084",
        // no como allocatedNodes; por eso antes no se capturaban. Extraemos los IDs
        // reales (mapeables 1:1 contra tree_data) y los nombres del priorityList.
        function collectPassiveTree(pt, tag) {
            if (!pt || typeof pt !== 'object') return;
            const buckets = [];
            if (pt.mainTree) buckets.push(['mainTree', pt.mainTree]);
            if (pt.ascendancyTree) buckets.push(['ascendancyTree', pt.ascendancyTree]);
            for (const k of Object.keys(pt)) {
                if (/^set\d+Tree$/i.test(k) && pt[k]) buckets.push([k, pt[k]]);
            }
            const ids = [];
            const baseIds = new Set();
            const set1Ids = [];
            const set2Ids = [];
            const names = [];
            for (const entry of buckets) {
                const keyName = String(entry[0] || '').toLowerCase();
                const tree = entry[1];
                const slugs = tree.selectedSlugs;
                if (Array.isArray(slugs)) {
                    for (const s of slugs) {
                        const m = /^node-(\d{1,6})$/i.exec(String(s || '').trim());
                        if (m) {
                            const idStr = m[1];
                            ids.push(idStr);
                            if (keyName === 'maintree' || keyName === 'ascendancytree') {
                                baseIds.add(idStr);
                            } else if (keyName === 'set1tree') {
                                set1Ids.push(idStr);
                            } else if (keyName === 'set2tree') {
                                set2Ids.push(idStr);
                            }
                        }
                    }
                }
                const prio = tree.priorityList;
                if (Array.isArray(prio)) {
                    for (const e of prio) {
                        if (e && e.name) names.push(String(e.name));
                    }
                }
            }
            const uniqIds = [...new Set(ids)].slice(0, 220);
            if (uniqIds.length) {
                embeddedPassives.push('Nodos Árbol IDs' + (tag ? ' [' + tag + ']' : '') + ': ' + uniqIds.join(', '));
            }
            const uniqSet1 = [...new Set(set1Ids)].filter(x => !baseIds.has(x)).slice(0, 120);
            if (uniqSet1.length) {
                embeddedPassives.push('Nodos Arma 1 IDs' + (tag ? ' [' + tag + ']' : '') + ': ' + uniqSet1.join(', '));
            }
            const set1Seen = new Set(uniqSet1);
            const uniqSet2 = [...new Set(set2Ids)].filter(x => !baseIds.has(x) && !set1Seen.has(x)).slice(0, 120);
            if (uniqSet2.length) {
                embeddedPassives.push('Nodos Arma 2 IDs' + (tag ? ' [' + tag + ']' : '') + ': ' + uniqSet2.join(', '));
            }
            const uniqNames = [...new Set(names)].slice(0, 40);
            if (uniqNames.length) {
                embeddedPassives.push('Notables Mobalytics' + (tag ? ' [' + tag + ']' : '') + ': ' + uniqNames.join(', '));
            }
        }

        function findVariants(obj, depth) {
            if (!obj || typeof obj !== 'object' || depth > 30) return null;
            if (Array.isArray(obj)) {
                for (const it of obj) {
                    const r = findVariants(it, depth + 1);
                    if (r) return r;
                }
                return null;
            }
            if (obj.buildVariants && Array.isArray(obj.buildVariants.values)) {
                return obj.buildVariants.values;
            }
            for (const k of Object.keys(obj)) {
                const r = findVariants(obj[k], depth + 1);
                if (r) return r;
            }
            return null;
        }

        function walkState(obj, depth) {
            if (!obj || typeof obj !== 'object' || depth > 30) return;
            if (Array.isArray(obj)) {
                for (const it of obj) walkState(it, depth + 1);
                return;
            }
            if (obj.passiveTree && typeof obj.passiveTree === 'object') {
                collectPassiveTree(obj.passiveTree, obj.id ? String(obj.id).slice(0, 14) : '');
            }
            for (const k of Object.keys(obj)) walkState(obj[k], depth + 1);
        }

        try {
            if (window.__PRELOADED_STATE__) {
                const variants = findVariants(window.__PRELOADED_STATE__, 0);
                if (variants && variants.length) {
                    // Las pestañas de Mobalytics traen data-key con el id de la variante:
                    // emparejar por id evita mezclar árboles si cambia el orden de las pestañas.
                    const byId = wantId ? variants.filter(v => v && String(v.id) === wantId) : [];
                    const chosen = byId.length
                        ? byId
                        : ((idx >= 0 && idx < variants.length) ? [variants[idx]] : variants);
                    for (const v of chosen) {
                        if (v && v.passiveTree) collectPassiveTree(v.passiveTree, '');
                        if (v) collectVariantGear(v, 0, new Set(), window.__PRELOADED_STATE__);
                    }
                } else {
                    walkState(window.__PRELOADED_STATE__, 0);
                }
            }
        } catch (e) {}

        function walkObj(obj, depth) {
            if (!obj || depth > 14) return;
            if (Array.isArray(obj)) {
                for (const it of obj) walkObj(it, depth + 1);
                return;
            }
            if (typeof obj === 'object') {
                // Árbol completo dentro de __NEXT_DATA__ (si Mobalytics lo sirve ahí)
                if (obj.passiveTree && typeof obj.passiveTree === 'object') {
                    collectPassiveTree(obj.passiveTree, '');
                }
                // Nodos pasivos / IDs
                if ((obj.isNotable || obj.isKeystone || /passive|notable|keystone/i.test(obj.__typename || '')) && obj.name) {
                    embeddedPassives.push(String(obj.name));
                }
                if (Array.isArray(obj.allocatedNodes) || Array.isArray(obj.nodes) || Array.isArray(obj.passiveNodes) || Array.isArray(obj.selectedNodes) || Array.isArray(obj.skillIds) || Array.isArray(obj.nodeIds)) {
                    const arr = obj.allocatedNodes || obj.nodes || obj.passiveNodes || obj.selectedNodes || obj.skillIds || obj.nodeIds;
                    const nums = arr.filter(x => typeof x === 'number' || /^\d{1,6}$/.test(String(x))).slice(0, 220);
                    if (nums.length > 0) {
                        embeddedPassives.push('Nodos Árbol IDs: ' + nums.join(', '));
                    }
                }
                // Grupos de gemas
                const sName = obj.skillName || obj.activeSkill?.name || (obj.gem && obj.gem.name);
                const sups = obj.supportGems || obj.supports;
                if (sName && Array.isArray(sups)) {
                    const supNames = sups.map(s => typeof s === 'string' ? s : (s?.name || s?.gem?.name || '')).filter(Boolean);
                    embeddedSkills.push({ main_skill: String(sName), supports: supNames.slice(0, 5) });
                }
                // Slots de equipo
                if (obj.slot && (obj.itemName || obj.name)) {
                    embeddedItems.push(String(obj.slot) + ': ' + String(obj.itemName || obj.name));
                }
                for (const k of Object.keys(obj)) {
                    walkObj(obj[k], depth + 1);
                }
            }
        }

        // Solo recorrer __NEXT_DATA__ y __next_f para pasivas si __PRELOADED_STATE__ no aportó el árbol exacto de la variante
        const hasPreloadedTreeIds = embeddedPassives.some(p => /Nodos Árbol IDs/i.test(String(p)));
        try {
            const ndEl = document.getElementById('__NEXT_DATA__');
            if (!hasPreloadedTreeIds && ndEl && ndEl.textContent) {
                walkObj(JSON.parse(ndEl.textContent), 0);
            }
        } catch (e) {}

        // También inspeccionar fragmentos RSC de Next.js App Router (window.__next_f)
        try {
            if (!hasPreloadedTreeIds && Array.isArray(window.__next_f)) {
                const rawChunks = window.__next_f.map(c => Array.isArray(c) ? String(c[1] || '') : '').join('\n');
                const nodeMatches = rawChunks.match(/"(?:notable|keystone|passiveName|skillName)"\s*:\s*"([^"]{3,45})"/gi) || [];
                for (const m of nodeMatches.slice(0, 50)) {
                    const val = m.split(':').slice(1).join(':').replace(/"/g, '').trim();
                    if (val) embeddedPassives.push(val);
                }
                const idArrMatches = rawChunks.match(/"(?:allocatedNodes|passiveNodes|selectedNodes|skillIds|nodeIds)"\s*:\s*\[([0-9,\s"]+)\]/gi) || [];
                for (const am of idArrMatches.slice(0, 10)) {
                    const nums = (am.match(/\b\d{1,6}\b/g) || []).slice(0, 220);
                    if (nums.length >= 3) {
                        embeddedPassives.push('Nodos Árbol IDs: ' + nums.join(', '));
                    }
                }
                // Next.js App Router puede serializar passiveTree.selectedSlugs como "node-NNNNN".
                const slugArrMatches = rawChunks.match(/\\?"selectedSlugs\\?"\s*:\s*\[([^\]]{0,8000})\]/gi) || [];
                for (const sm of slugArrMatches.slice(0, 20)) {
                    const nums = (sm.match(/node-(\d{1,6})/gi) || [])
                        .map(x => x.replace(/^node-/i, '')).slice(0, 220);
                    if (nums.length >= 2) {
                        embeddedPassives.push('Nodos Árbol IDs: ' + nums.join(', '));
                    }
                }
            }
        } catch (e) {}

        return { embeddedPassives, embeddedItems, embeddedSkills, recommendedGear };
    }

    function extractCurrentPageStage(customName, customMin, customMax, includeDeepJson, variantIndex, variantId) {
        const variantName = (customName || document.getElementById('poe2-stage-name').value || guessActiveVariant() || 'Etapa').trim();
        const minLevel = customMin || parseInt(document.getElementById('poe2-min-lvl').value || '1', 10) || 1;
        const maxLevel = customMax || parseInt(document.getElementById('poe2-max-lvl').value || '100', 10) || 100;

        const h1 = document.querySelector('h1');
        let title = (h1 ? h1.innerText : document.title || '').trim();

        let author = '';
        const authorLinks = document.querySelectorAll('a[href*="/profile/"], a[href*="/creators/"]');
        if (authorLinks.length > 0) {
            author = (authorLinks[0].innerText || '').trim();
        }

        const skills = [];
        const passives = [];
        const treeSummary = [];
        const gearNotes = [];
        let recommendedGear = {};
        const evidence = [];
        const actChapters = [];
        const notesParts = [];
        const comboLines = [];
        const questLines = [];
        const ascOrderLines = [];
        const mechanicsLines = [];

        function cleanText(v) {
            return String(v || '').replace(/\u00a0/g, ' ').replace(/\s+/g, ' ').trim();
        }
        title = cleanText(title).replace(/^(?:PoE\s*2|Path of Exile\s*2)\s*[-:|–]?\s*/i, '').trim();
        function slugToName(slug) {
            return cleanText(slug).replace(/-i\b/gi, ' I').replace(/-/g, ' ')
                .replace(/\b\w/g, c => c.toUpperCase());
        }
        function cardDisplayName(card, fallbackSlug) {
            const lines = (card && card.innerText ? card.innerText : '').split('\n')
                .map(s => s.trim()).filter(Boolean);
            for (const ln of lines) {
                if (/^\d+$/.test(ln) || /^(set\s*\d+|spirit\s*\d+|main|str|dex|int)$/i.test(ln)) continue;
                return ln.slice(0, 60);
            }
            return slugToName(fallbackSlug);
        }
        const allTabLabels = new Set(Array.from(document.querySelectorAll('[role="tab"]'))
            .map(e => cleanText(e.innerText).toLowerCase()).filter(Boolean));
        function isNoiseLine(s) {
            if (!s || s.length < 3 || s.length > 260) return true;
            if (allTabLabels.has(s.toLowerCase())) return true;
            return /^(track build|expand priority|collapse skills|main|set\s*\d+|str|dex|int|spirit\s*\d+|\d+|\d+\s*\/\s*\d+)$/i.test(s);
        }
        function sectionLines(heading) {
            const sec = heading.closest('section') || heading.parentElement.parentElement;
            if (!sec) return [];
            let text = sec.innerText || '';
            const hText = cleanText(heading.innerText);
            if (hText) text = text.split(hText).slice(1).join(' ');
            return text.split('\n').map(s => s.trim()).filter(s => !isNoiseLine(s));
        }

        // 1) Socket de habilidades: estructura real de Mobalytics.
        const socketGroups = [];
        const seenSocket = new Set();
        for (const card of document.querySelectorAll('[data-socket-skill-slug]')) {
            if (bar.contains(card)) continue;
            const slug = card.getAttribute('data-socket-skill-slug') || '';
            const mainName = cardDisplayName(card, slug);
            const key = mainName.toLowerCase();
            if (!mainName || seenSocket.has(key)) continue;
            seenSocket.add(key);
            const supports = [];
            const seenSup = new Set();
            for (const sp of card.querySelectorAll('[data-socket-gem-slug]')) {
                const nm = cardDisplayName(sp, sp.getAttribute('data-socket-gem-slug') || '');
                if (nm && !seenSup.has(nm.toLowerCase())) { seenSup.add(nm.toLowerCase()); supports.push(nm); }
            }
            socketGroups.push({ main_skill: mainName, supports: supports.slice(0, 5), notes: 'Socket de Mobalytics' });
        }
        for (const g of socketGroups) skills.push(g);

        // 2) Entidades del juego: solo enlaces de base de datos (evita navegación y ToC).
        const entityEvidence = [];
        const gemNames = [];
        const itemNotes = [];
        const passiveNames = [];
        const seenEntity = new Set();
        for (const a of document.querySelectorAll('a[data-testid="static-data-widget"][href*="/poe-2/database/"]')) {
            const label = cleanText(a.innerText);
            const href = a.getAttribute('href') || '';
            if (!label || label.length < 3 || label.length > 60) continue;
            const ekey = (href + '|' + label).toLowerCase();
            if (seenEntity.has(ekey)) continue;
            seenEntity.add(ekey);
            let kind = 'item';
            if (/\/database\/gems\//i.test(href)) kind = 'gem';
            else if (/passive|keystone|notable/i.test(href)) kind = 'passive';
            entityEvidence.push({ kind, label, href });
            if (kind === 'gem') gemNames.push(label);
            else if (kind === 'passive') passiveNames.push(label);
            else {
                const category = (href.split('/').filter(Boolean)[3] || 'item').replace(/s$/i, '');
                const para = a.closest('p, li');
                const ctx = para ? cleanText(para.innerText).slice(0, 180) : '';
                itemNotes.push(ctx ? (category + ': ' + ctx) : (category + ': ' + label));
            }
        }
        for (const gi of [...new Set(itemNotes)]) gearNotes.push(gi);
        for (const p of [...new Set(passiveNames)]) passives.push(p);
        for (const e of entityEvidence) evidence.push(e);

        // 3) Fallback: grupos de gemas en texto enriquecido.
        if (skills.length === 0) {
            const containers = [];
            for (const a of document.querySelectorAll('a[data-testid="static-data-widget"][href*="/poe-2/database/gems/"]')) {
                const c = a.closest('li, p') || a.parentElement;
                if (c && containers.indexOf(c) === -1) containers.push(c);
            }
            const seenInline = new Set();
            for (const c of containers) {
                const names = [];
                for (const a of c.querySelectorAll('a[data-testid="static-data-widget"][href*="/poe-2/database/gems/"]')) {
                    const nm = cleanText(a.innerText);
                    if (nm && names.indexOf(nm) === -1) names.push(nm);
                }
                if (names.length >= 2 && !seenInline.has(names[0].toLowerCase())) {
                    seenInline.add(names[0].toLowerCase());
                    skills.push({ main_skill: names[0], supports: names.slice(1, 6), notes: 'Gemas en texto de Mobalytics' });
                }
            }
        }

        if (includeDeepJson) {
            let activeVariantId = variantId || '';
            if (!activeVariantId) {
                const activeTab = document.querySelector('[role="tab"][aria-selected="true"][data-key]');
                if (activeTab && !bar.contains(activeTab)) {
                    activeVariantId = activeTab.getAttribute('data-key') || '';
                }
            }
            const deep = harvestNextJsEmbeddedData(variantIndex, activeVariantId);
            for (const sk of deep.embeddedSkills) {
                if (!seenSocket.has(cleanText(sk.main_skill).toLowerCase())) skills.push(sk);
            }
            for (const p of deep.embeddedPassives) {
                const nm = cleanText(p);
                if (nm && !/^\d+$/.test(nm)) passives.push(nm);
            }
            for (const gi of deep.embeddedItems) gearNotes.push(cleanText(gi));
            if (deep.recommendedGear && typeof deep.recommendedGear === 'object') {
                recommendedGear = deep.recommendedGear;
            }
        }

        // Fallback DOM para equipo recomendado si __PRELOADED_STATE__ cambió de forma
        if (Object.keys(recommendedGear).length === 0) {
            function inferDomSlot(raw) {
                const s = cleanText(raw).toLowerCase();
                if (!s) return '';
                if (/main.?hand|weapon.?1|primary|dagger|dirk|sword|axe|mace|bow|crossbow|wand|sceptre|staff|spear|claw|flail/.test(s)) return 'weapon';
                if (/off.?hand|weapon.?2|shield|buckler|focus|quiver/.test(s)) return 'offhand';
                if (/helm|crown|hood|circlet|mask|greathelm|cap\b/.test(s)) return 'helmet';
                if (/body|chest|armour|cuirass|robe|regalia|vestment|brigandine/.test(s)) return 'chest';
                if (/glove|gauntlet|mitt|wraps|bracer/.test(s)) return 'gloves';
                if (/boot|greave|slipper|sandal|shoe/.test(s)) return 'boots';
                if (/amulet|neck|talisman/.test(s)) return 'amulet';
                if (/ring.?2|right.?ring/.test(s)) return 'ring2';
                if (/ring/.test(s)) return 'ring1';
                if (/belt|sash|girdle/.test(s)) return 'belt';
                return '';
            }
            for (const el of document.querySelectorAll('[data-slot], [data-equipment-slot], [data-item-slug]')) {
                if (bar.contains(el)) continue;
                const slotAttr = el.getAttribute('data-slot') || el.getAttribute('data-equipment-slot') || '';
                const slugAttr = el.getAttribute('data-item-slug') || '';
                const img = el.querySelector('img[alt]');
                const altTxt = img ? cleanText(img.getAttribute('alt')) : '';
                const txt = cleanText(el.innerText).split('\n')[0] || altTxt || slugToName(slugAttr);
                const sk = inferDomSlot(slotAttr || slugAttr || txt);
                if (sk && txt && txt.length >= 3 && txt.length <= 60 && !recommendedGear[sk]) {
                    recommendedGear[sk] = {
                        slot: sk,
                        name: txt,
                        base_type: txt,
                        rarity: 'Rare',
                        priority: 0,
                        runes: [],
                        mods: [],
                    };
                    gearNotes.push(sk + ': ' + txt);
                }
            }
        }

        // 4) Secciones por encabezado (la sección real, no solo hermanos directos).
        const headings = Array.from(document.querySelectorAll('h2, h3, h4'));
        for (const h of headings) {
            if (bar.contains(h)) continue;
            const hText = cleanText(h.innerText);
            if (!hText || hText.length > 90) continue;
            const hLow = hText.toLowerCase();
            const cleanLines = sectionLines(h);

            if (/\b(act\s*[1-6]|acto\s*[1-6]|leveling|levelling|early game|midgame|endgame|lvl?\s*\d+)\b/i.test(hLow) && cleanLines.length > 0) {
                actChapters.push({ title: hText, content: cleanLines.slice(0, 18).join('\n') });
            }

            if (hLow.includes('skill') || hLow.includes('gem')) {
                // Ya capturado desde [data-socket-skill-slug]; aquí solo se ignoran ruidos.
            } else if (/\b(rotation|combo|how to play|playstyle|how it plays|gameplay loop|single target|mapping|clearing)\b/i.test(hLow)) {
                for (const ln of cleanLines.slice(0, 14)) comboLines.push(ln);
            } else if (/\b(quest|bandit|venom crypt|valley of the titan|relic|tattoo|pillar|qimah|campaign choice|reward)\b/i.test(hLow)) {
                for (const ln of cleanLines.slice(0, 14)) questLines.push(ln);
            } else if (hLow.includes('ascendan')) {
                for (const ln of cleanLines.slice(0, 14)) ascOrderLines.push(ln);
            } else if (hLow.includes('passive') || hLow.includes('tree') || hLow.includes('keystone') || hLow.includes('notable')) {
                // Mobalytics muestra recuentos ("main: 106 123"), no nombres: va como resumen, nunca como pasiva.
                if (cleanLines.length > 0) treeSummary.push('[' + hText + '] ' + cleanLines.slice(0, 8).join(' | '));
            } else if (hLow.includes('gear') || hLow.includes('equip') || hLow.includes('item') || hLow.includes('stat') || hLow.includes('unique')) {
                for (const ln of cleanLines.slice(0, 22)) {
                    if (/[:>]|@\s*level/i.test(ln)) gearNotes.push(ln);
                }
            } else if (/\b(mechanic|overview|intro|summary|how it works|pros|cons|faq|important|tip|how it scales)\b/i.test(hLow)) {
                for (const ln of cleanLines.slice(0, 12)) mechanicsLines.push('[' + hText + '] ' + ln);
            } else if (cleanLines.length > 0 && notesParts.length < 24) {
                notesParts.push('[' + hText + '] ' + cleanLines.slice(0, 10).join(' | '));
            }
        }

        if (notesParts.length === 0) {
            const paras = Array.from(document.querySelectorAll('main p, article p, main li'))
                .map(p => cleanText(p.innerText))
                .filter(t => t.length >= 20 && t.length <= 350);
            for (const p of paras.slice(0, 15)) notesParts.push(p);
        }

        const warnings = [];
        if (skills.length === 0) warnings.push('sin grupos de gemas');
        if (gearNotes.length === 0) warnings.push('sin notas de equipo');
        if (skills.length === 0 && entityEvidence.length > 0) warnings.push('solo evidencia de enlaces, no datos estructurados');

        const seenSk = new Set();
        const dedupSkills = [];
        for (const s of skills) {
            const k = cleanText(s.main_skill).toLowerCase();
            if (k && !seenSk.has(k)) { seenSk.add(k); dedupSkills.push(s); }
            if (dedupSkills.length >= 12) break;
        }

        return {
            title: title,
            author: author,
            url: window.location.href,
            stage: {
                variant_name: variantName,
                min_level: Math.min(minLevel, maxLevel),
                max_level: Math.max(minLevel, maxLevel),
                skills: dedupSkills,
                passives: (() => {
                    const uniq = [...new Set(passives)];
                    const idLines = uniq.filter(p => /Nodos Árbol IDs/i.test(String(p)));
                    const rest = uniq.filter(p => !/Nodos Árbol IDs/i.test(String(p)));
                    return idLines.concat(rest.slice(0, 25));
                })(),
                tree_summary: [...new Set(treeSummary)].slice(0, 6),
                gear_notes: [...new Set(gearNotes)].slice(0, 24),
                recommended_gear: recommendedGear,
                evidence: entityEvidence.slice(0, 80),
                raw_items: entityEvidence.map(e => e.label).slice(0, 60),
                act_chapters: actChapters.slice(0, 12),
                combo_rotation: [...new Set(comboLines)].slice(0, 12),
                quest_choices: [...new Set(questLines)].slice(0, 12),
                ascendancy_order: [...new Set(ascOrderLines)].slice(0, 10),
                key_mechanics: [...new Set(mechanicsLines)].slice(0, 14),
                gameplay_notes: notesParts.join('\n\n').slice(0, 4500),
                quality: {
                    socket_skills: socketGroups.length,
                    gem_entities: gemNames.length,
                    item_entities: itemNotes.length,
                    passive_entities: passiveNames.length,
                    evidence: entityEvidence.length,
                    warnings: warnings
                }
            }
        };
    }

    // Captura profunda automática en 1 solo clic recorriendo todas las variantes detectadas
    document.getElementById('poe2-btn-auto-all').addEventListener('click', async function() {
        const btn = this;
        const statusEl = document.getElementById('poe2-cap-status');
        btn.disabled = true;
        btn.innerText = '⏳ Extrayendo variantes...';

        try {
            window.scrollTo(0, document.body.scrollHeight * 0.45);
            await sleep(300);
            window.scrollTo(0, 0);
            await sleep(250);

            const tabs = findVariantTabs();
            if (window.pywebview && window.pywebview.api && window.pywebview.api.report_state) {
                window.pywebview.api.report_state(tabs.length >= 2 ? 'capturing_variants' : 'capturing_single');
            }
            if (tabs.length >= 2) {
                for (let i = 0; i < tabs.length; i++) {
                    statusEl.innerText = `Capturando (${i + 1}/${tabs.length}): ${tabs[i].label}...`;
                    const before = contentFingerprint();
                    tabs[i].el.click();
                    const changed = await waitForContentChange(before, 12);
                    if (!changed) {
                        statusEl.innerText = `Aviso: la variante ${tabs[i].label} no cambió visiblemente.`;
                    }
                    const [lo, hi] = inferLevels(tabs[i].label, i, tabs.length);
                    // Cada variante tiene su propio passiveTree: capturar siempre el árbol
                    // profundo y elegir el índice correcto en __PRELOADED_STATE__.
                    const vKey = tabs[i].el.getAttribute('data-key') || '';
                    const data = extractCurrentPageStage(tabs[i].label, lo, hi, true, i, vKey);
                    if (window.pywebview && window.pywebview.api) {
                        await window.pywebview.api.add_stage(data);
                    }
                }
            } else {
                statusEl.innerText = 'Extrayendo build completa (una sola etapa)...';
                const vName = guessActiveVariant();
                const [lo, hi] = inferLevels(vName, 0, 1);
                const data = extractCurrentPageStage(vName, lo, hi, true, -1);
                if (window.pywebview && window.pywebview.api) {
                    await window.pywebview.api.add_stage(data);
                }
            }

            statusEl.innerText = '✅ ¡Listo! Guardando...';
            await sleep(250);
            if (window.pywebview && window.pywebview.api) {
                await window.pywebview.api.finish_and_close(null);
            }
        } catch (err) {
            alert('Error en captura profunda: ' + err);
            btn.disabled = false;
            btn.innerText = '⚡ Captura Profunda en 1 Clic (Todas las Variantes)';
        }
    });

    document.getElementById('poe2-btn-capture').addEventListener('click', async function() {
        const btn = this;
        btn.disabled = true;
        try {
            const data = extractCurrentPageStage(null, null, null, true, -1);
            if (window.pywebview && window.pywebview.api) {
                const count = await window.pywebview.api.add_stage(data);
                document.getElementById('poe2-cap-status').innerText = count + ' etapa(s) ✓';
            }
        } finally {
            btn.disabled = false;
        }
    });

    document.getElementById('poe2-btn-finish').addEventListener('click', async function() {
        const fallbackData = extractCurrentPageStage(null, null, null, true, -1);
        if (window.pywebview && window.pywebview.api) {
            await window.pywebview.api.finish_and_close(fallbackData);
        }
    });

    // Auto-captura segura (solo si la página de build ya cargó limpia con __PRELOADED_STATE__, nunca sobre Cloudflare/login).
    (function setupSafeAutoCapture() {
        if (window.__poe2AutoCaptureScheduled) return;
        const href = String(location.href || '');
        if (!/mobalytics\.gg\/poe-2\/(?:profile\/[^/]+\/)?builds\/[^/?#]+/i.test(href)) return;
        const state = window.__PRELOADED_STATE__;
        const hasState = !!(state && (JSON.stringify(state).length > 5000 || state.apolloState));
        if (!hasState) return;
        window.__poe2AutoCaptureScheduled = true;
        let cancelled = false;
        let left = 2;
        const btn = document.getElementById('poe2-btn-auto-all');
        const stEl = document.getElementById('poe2-cap-status');
        if (!btn || !stEl) return;
        const origText = btn.innerText;
        stEl.innerText = `⚡ Auto-capturando en ${left}s… (clic aquí para cancelar)`;
        stEl.style.cursor = 'pointer';
        const cancelHandler = function() {
            cancelled = true;
            clearInterval(timer);
            stEl.style.cursor = 'default';
            stEl.innerText = 'Auto-captura cancelada — pulsa el botón cuando quieras.';
            btn.innerText = origText;
            stEl.removeEventListener('click', cancelHandler);
        };
        stEl.addEventListener('click', cancelHandler);
        const timer = setInterval(function() {
            if (cancelled || btn.disabled) { clearInterval(timer); return; }
            left -= 1;
            if (left > 0) {
                stEl.innerText = `⚡ Auto-capturando en ${left}s… (clic aquí para cancelar)`;
            } else {
                clearInterval(timer);
                stEl.removeEventListener('click', cancelHandler);
                stEl.style.cursor = 'default';
                btn.click();
            }
        }, 1000);
    })();
})();
"""

# El inyector se reintenta porque Cloudflare/login puede resolverse después del
# evento 'loaded' y porque Next.js puede crear el <body> de forma diferida.
TOOLBAR_BOOTSTRAP_JS = r"""
(function() {
    if (window.__poe2ToolbarBootstrapStarted) return;
    window.__poe2ToolbarBootstrapStarted = true;
    window.__poe2CaptureState = window.__poe2CaptureState || 'loading';
    const injectSource = __INJECT_SOURCE__;

    function report(state) {
        window.__poe2CaptureState = state;
        try {
            if (window.pywebview && window.pywebview.api && window.pywebview.api.report_state) {
                window.pywebview.api.report_state(state);
            }
        } catch (e) {}
    }

    function blockedState() {
        const s = ((document.title || '') + ' ' + (location.href || '')).toLowerCase();
        if (/just a moment|un momento|challenge-platform|cf-challenge|attention required/i.test(s)) {
            return 'challenge';
        }
        if (/login|sign in|iniciar sesi/.test(s) && !/\/poe-2\/builds\//i.test(location.href || '')) {
            return 'login';
        }
        return '';
    }

    function check() {
        const blocked = blockedState();
        if (blocked) { report(blocked); return false; }
        if (!document.body) { report('loading'); return false; }
        if (document.getElementById('poe2-comp-bar')) { report('ready'); return true; }
        try {
            eval(injectSource);
        } catch (e) {
            report('inject_error');
            return false;
        }
        const ok = !!document.getElementById('poe2-comp-bar');
        report(ok ? 'ready' : 'waiting');
        return ok;
    }

    window.__poe2CheckToolbar = check;
    const interval = setInterval(function() {
        if (check()) clearInterval(interval);
    }, 1200);
    setTimeout(function() {
        if (!document.getElementById('poe2-comp-bar')) {
            report('timeout');
            clearInterval(interval);
        }
    }, 180000);
    check();
})();
"""

INJECT_WITH_RETRY_JS = TOOLBAR_BOOTSTRAP_JS.replace("__INJECT_SOURCE__", json.dumps(INJECT_TOOLBAR_JS))


def _resolve_log_path(log_file: Optional[str]) -> Path:
    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    ensure_data_dir()
    logs_dir = DATA_DIR / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return logs_dir / f"mobalytics_import_{stamp}.log"


def _append_log(path: Path, message: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().isoformat(timespec="seconds")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp} {message}\n")
    except OSError:
        pass


class _CaptureApi:
    def __init__(self, output_path: Path, log_file: Optional[str] = None) -> None:
        self.output_path = output_path
        self.log_path = _resolve_log_path(log_file)
        self.title: str = ""
        self.author: str = ""
        self.url: str = ""
        self.stages: list[dict[str, Any]] = []
        self.status: str = "ok"
        self.reason: str = ""
        self.page_state: str = "loading"
        self.events: list[str] = []
        self.quality: dict[str, Any] = {}
        self._finished: bool = False
        self._window: Any = None
        self.log(f"captura iniciada -> {output_path}")

    def attach_window(self, window: Any) -> None:
        self._window = window

    def log(self, message: str) -> None:
        from .app_security import sanitize_sensitive_text

        safe_msg = sanitize_sensitive_text(message)
        self.events.append(safe_msg)
        _append_log(self.log_path, safe_msg)

    def report_state(self, state: str) -> None:
        state = str(state or "unknown")
        if state == self.page_state:
            return
        self.page_state = state
        self.log(f"estado de pagina: {state}")

    def add_stage(self, data: dict[str, Any]) -> int:
        if isinstance(data, dict):
            self.title = str(data.get("title") or self.title)
            self.author = str(data.get("author") or self.author)
            self.url = str(data.get("url") or self.url)
            st = data.get("stage")
            if isinstance(st, dict):
                self.stages.append(st)
                q = st.get("quality") if isinstance(st.get("quality"), dict) else {}
                self.log(
                    f"etapa {len(self.stages)}: {st.get('variant_name', 'Sin nombre')} "
                    f"(skills={len(st.get('skills') or [])}, passives={len(st.get('passives') or [])}, "
                    f"gear={len(st.get('gear_notes') or [])}, evidence={len(st.get('evidence') or [])})"
                )
                if q:
                    self.quality = q
                    warnings = q.get("warnings") or []
                    if warnings:
                        self.log(
                            f"avisos de etapa {len(self.stages)}: "
                            + "; ".join(str(w) for w in warnings)
                        )
        self._write_output()
        return len(self.stages)

    def finish_and_close(self, fallback_data: Any = None) -> bool:
        if not self.stages and isinstance(fallback_data, dict):
            self.add_stage(fallback_data)
        self.status = "ok" if self.stages else "empty"
        self.reason = "" if self.stages else "No se capturó ninguna etapa."
        self._finished = True
        self.log(f"guardado explicito: status={self.status}, etapas={len(self.stages)}")
        self._write_output()
        if self._window is not None:
            self._window.destroy()
        return True

    def on_window_closing(self) -> None:
        if self._finished:
            return
        self.status = "partial" if self.stages else "empty"
        self.reason = (
            "La ventana se cerró sin pulsar '✅ Guardar y Cerrar'. "
            "Se conserva un borrador con lo que se hubiera capturado hasta ese momento."
        )
        self.log(f"cierre sin guardar: status={self.status}, etapas={len(self.stages)}")
        self._write_output()

    def fail(self, reason: str) -> None:
        from .app_security import sanitize_sensitive_text

        safe_reason = sanitize_sensitive_text(str(reason))
        self.status = "error"
        self.reason = safe_reason
        self.log(f"ERROR: {safe_reason}")
        self._write_output()

    def _write_output(self) -> None:
        from .app_security import sanitize_sensitive_text

        payload = {
            "status": self.status,
            "reason": self.reason,
            "page_state": self.page_state,
            "title": self.title,
            "author": self.author,
            "url": self.url,
            "captured_stages": self.stages,
            "quality": self.quality,
            "diagnostics": {
                "log_file": str(self.log_path),
                "events": [sanitize_sensitive_text(e) for e in self.events[-40:]],
                "stage_count": len(self.stages),
                "finished": self._finished,
            },
        }
        self.output_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )


def write_capture_error(output_file: str, reason: str, log_file: Optional[str] = None) -> None:
    api = _CaptureApi(Path(output_file), log_file)
    api.fail(reason)


def run_capture_window(target_url: str, output_file: str, log_file: Optional[str] = None) -> int:
    api = _CaptureApi(Path(output_file), log_file)
    try:
        try:
            import webview  # type: ignore
        except Exception as exc:
            reason = f"No se pudo cargar el módulo de captura web (pywebview/WebView2): {exc}"
            if sys.platform.startswith("win"):
                reason += (
                    " | Instala Microsoft Edge WebView2 Runtime (Evergreen) desde "
                    "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
                )
            api.fail(reason)
            return 1

        from .app_security import ALLOWED_CAPTURE_HOSTS, is_safe_http_url

        url = target_url.strip() or "https://mobalytics.gg/poe-2/builds"
        if not url.startswith("http://") and not url.startswith("https://"):
            url = "https://" + url
        if not is_safe_http_url(url, https_only=True, allowed_hosts=ALLOWED_CAPTURE_HOSTS):
            api.fail(
                "URL no permitida para captura web. Solo se aceptan enlaces HTTPS de: "
                + ", ".join(ALLOWED_CAPTURE_HOSTS)
            )
            return 1
        api.log(f"abriendo URL: {url}")

        window = webview.create_window(
            title="PoE 2 Companion — Pulsa '⚡ Captura Profunda en 1 Clic' cuando cargue tu Build",
            url=url,
            js_api=api,
            width=1280,
            height=860,
        )
        api.attach_window(window)

        def on_loaded() -> None:
            try:
                window.evaluate_js(INJECT_WITH_RETRY_JS)
                api.log("barra de captura inyectada (con reintentos)")
            except Exception as exc:
                api.log(f"no se pudo inyectar la barra: {exc}")
                api.report_state("inject_failed")

        def on_closing() -> None:
            api.on_window_closing()

        window.events.loaded += on_loaded
        window.events.closing += on_closing
        webview.start(debug=False)
    except Exception as exc:
        api.fail(f"{type(exc).__name__}: {exc}")
        return 1

    api.log(f"webview finalizado; status={api.status}")
    return 0 if api.status == "ok" else 2


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Uso: python -m poe2_companion.webview_capture <url> <output_json> [log_file]")
        sys.exit(1)
    log_arg = sys.argv[3] if len(sys.argv) > 3 else None
    sys.exit(run_capture_window(sys.argv[1], sys.argv[2], log_arg))
