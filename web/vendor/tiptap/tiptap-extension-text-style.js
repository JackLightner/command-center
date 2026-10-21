/**
 * Bundled by jsDelivr using Rollup v4.62.2 and esbuild v0.28.1.
 * Original file: /npm/@tiptap/extension-text-style@2.27.3/dist/index.js
 *
 * Do NOT use SRI with dynamically generated files! More information: https://www.jsdelivr.com/using-sri-with-dynamic-files
 */
import{Mark as a,mergeAttributes as u}from"./tiptap-core.js";const y=t=>{if(!t.children.length)return;const s=t.querySelectorAll("span");s&&s.forEach(e=>{var n,r;const i=e.getAttribute("style"),l=(r=(n=e.parentElement)===null||n===void 0?void 0:n.closest("span"))===null||r===void 0?void 0:r.getAttribute("style");e.setAttribute("style",`${l};${i}`)})},o=a.create({name:"textStyle",priority:101,addOptions(){return{HTMLAttributes:{},mergeNestedSpanStyles:!1}},parseHTML(){return[{tag:"span",getAttrs:t=>t.hasAttribute("style")?(this.options.mergeNestedSpanStyles&&y(t),{}):!1}]},renderHTML({HTMLAttributes:t}){return["span",u(this.options.HTMLAttributes,t),0]},addCommands(){return{removeEmptyTextStyle:()=>({tr:t})=>{const{selection:s}=t;return t.doc.nodesBetween(s.from,s.to,(e,n)=>{if(e.isTextblock)return!0;e.marks.filter(r=>r.type===this.type).some(r=>Object.values(r.attrs).some(i=>!!i))||t.removeMark(n,n+e.nodeSize,this.type)}),!0}}}});export{o as TextStyle,o as default};
