/**
 * Bundled by jsDelivr using Rollup v4.62.2 and esbuild v0.28.1.
 * Original file: /npm/@tiptap/extension-gapcursor@2.27.3/dist/index.js
 *
 * Do NOT use SRI with dynamically generated files! More information: https://www.jsdelivr.com/using-sri-with-dynamic-files
 */
import{Extension as e,callOrReturn as l,getExtensionField as n}from"./tiptap-core.js";import{gapCursor as s}from"./tiptap-pm__gapcursor.js";const a=e.create({name:"gapCursor",addProseMirrorPlugins(){return[s()]},extendNodeSchema(r){var o;const t={name:r.name,options:r.options,storage:r.storage};return{allowGapCursor:(o=l(n(r,"allowGapCursor",t)))!==null&&o!==void 0?o:null}}});export{a as Gapcursor,a as default};
