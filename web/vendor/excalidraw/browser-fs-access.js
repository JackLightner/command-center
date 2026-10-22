/**
 * Bundled by jsDelivr using Rollup v4.62.2 and esbuild v0.28.1.
 * Original file: /npm/browser-fs-access@0.29.1/dist/index.mjs
 *
 * Do NOT use SRI with dynamically generated files! More information: https://www.jsdelivr.com/using-sri-with-dynamic-files
 */
const t=(()=>{if(typeof self>"u")return!1;if(!("top"in self&&self!==top)){if("showOpenFilePicker"in self)return"showOpenFilePicker"}return!1})(),n=t?import("./browser-fs-access__dist__file-open-002ab408.js"):import("./browser-fs-access__dist__file-open-7c801643.js");async function r(...e){return(await n).default(...e)}const i=t?import("./browser-fs-access__dist__directory-open-4ed118d0.js"):import("./browser-fs-access__dist__directory-open-01563666.js");async function o(...e){return(await i).default(...e)}const s=t?import("./browser-fs-access__dist__file-save-745eba88.js"):import("./browser-fs-access__dist__file-save-3189631c.js");async function a(...e){return(await s).default(...e)}export{o as directoryOpen,r as fileOpen,a as fileSave,t as supported};
