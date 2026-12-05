import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const read=p=>fs.readFileSync(path.join(root,p),'utf8');
const html=read('index.html'),css=read('style.css'),model=read('model.mjs'),app=read('app.mjs').replace("import {analyze,ROWS} from './model.mjs';",'').replace("bundle=await(await fetch('data/bundle.json')).json()","bundle=JSON.parse(document.getElementById('researchBundle').textContent)");
const bundle=read('data/bundle.json').replace(/<\/script/gi,'<\\/script');
fs.writeFileSync(path.join(root,'standalone.html'),html.replace('<link rel="stylesheet" href="style.css">',`<style>${css}</style>`).replace('<script type="module" src="app.mjs"></script>',`<script type="application/json" id="researchBundle">${bundle}</script><script type="module">${model}\n${app}</script>`));
console.log('Generated standalone.html with embedded source snapshots and calculation engine.');
