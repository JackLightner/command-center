/**
 * Bundled by jsDelivr using Rollup v4.62.2 and esbuild v0.28.1.
 * Original file: /npm/@radix-ui/react-id@1.1.0/dist/index.mjs
 *
 * Do NOT use SRI with dynamically generated files! More information: https://www.jsdelivr.com/using-sri-with-dynamic-files
 */
import*as r from"./react.js";import{useLayoutEffect as e}from"./radix-ui-react-use-layout-effect.js";var f=r.useId||(()=>{}),s=0;function n(t){const[o,u]=r.useState(f());return e(()=>{t||u(a=>a??String(s++))},[t]),t||(o?`radix-${o}`:"")}export{n as useId};
