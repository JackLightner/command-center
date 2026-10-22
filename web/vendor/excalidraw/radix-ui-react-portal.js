/**
 * Bundled by jsDelivr using Rollup v4.62.2 and esbuild v0.28.1.
 * Original file: /npm/@radix-ui/react-portal@1.1.4/dist/index.mjs
 *
 * Do NOT use SRI with dynamically generated files! More information: https://www.jsdelivr.com/using-sri-with-dynamic-files
 */
import*as t from"./react.js";import c from"./react-dom.js";import{Primitive as f}from"./radix-ui-react-primitive.js";import{useLayoutEffect as l}from"./radix-ui-react-use-layout-effect.js";import{jsx as p}from"./react__jsx-runtime.js";var u="Portal",o=t.forwardRef((e,a)=>{const{container:i,...m}=e,[n,s]=t.useState(!1);l(()=>s(!0),[]);const r=i||n&&globalThis?.document?.body;return r?c.createPortal(p(f.div,{...m,ref:a}),r):null});o.displayName=u;var d=o;export{o as Portal,d as Root};
