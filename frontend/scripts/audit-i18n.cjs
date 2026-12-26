// Audit literal UI strings without executing the app or reading runtime data.
const ts=require('typescript'),fs=require('fs'),path=require('path');
process.chdir(path.resolve(__dirname,'..'));
function scan(file){
 const src=ts.createSourceFile(file,fs.readFileSync(file,'utf8'),ts.ScriptTarget.Latest,true);
 const items=[];
 function walk(n){
  const p=n.parent;
  if(ts.isCallExpression(n)&&['tr','t','translate','uiText','currentText'].includes(n.expression.getText(src)))return;
  if(ts.isJsxText(n) && ts.isJsxElement(p) && ['code','pre'].includes(p.openingElement.tagName.getText(src))) return;
  let kind;
  if(ts.isJsxText(n))kind='jsx';
  else if(ts.isStringLiteralLike(n)){
   if(ts.isJsxAttribute(p)&&/^(title|placeholder|label|aria-label|alt|description|helperText|text|tooltip|message)$/.test(p.name.getText(src)))kind='attr';
   else if(ts.isJsxExpression(p)||ts.isConditionalExpression(p)&&p.condition!==n)kind='expr';
   else if(ts.isPropertyAssignment(p)&&/^(text|title|description|label|message|placeholder|confirmButtonText|cancelButtonText|desc|titulo|nombre|name)$/.test(p.name.getText(src)))kind='object';
   else if(ts.isCallExpression(p)&&/alert|toast|setError|setMessage/.test(p.expression.getText(src)))kind='alert';

  }
  if(kind){
   const value=n.text.trim().replace(/\s+/g,' ');
   if(/[a-zA-ZáéíóúñÁÉÍÓÚ]/.test(value)&&!value.includes('className')&&!/^(bg-|text-|border-|https?:|\/)/.test(value))items.push({file,line:src.getLineAndCharacterOfPosition(n.getStart(src)).line+1,kind,value});
  }
  ts.forEachChild(n,walk);
 }
 walk(src);return items;
}

const descriptors = [
 ['ES → EN', /[áéíóúñ¿¡]|\b(guardar|volver|cancelar|datos|nuevo|nueva|modelo|estado|cargando|eliminar|usuario|archivo|carpeta|paciente|pacientes|seleccionar|nombres?|correo|buscar|cerrar|editar|agregar|subir|desde|hasta|fecha|enviar|resultado[s]?|descargar|siguiente|anterior|copiar|ver|borrar|sin|cambiar|ejecutar|activar|desactivar|reintentar|mostrar|ocultar|el|los|las|del|con|para|una|por|ninguna?|todos?|mapas|secuencia|iniciar|procesando|detalle|resumen|valores|completado|muestra|crear|filtros?|mediciones|preferencias|ayuda|perfil|historial|todas|restablecer|confirmar|recuperar|finalizar|disponible)\b/i],
 ['EN → ES', /\b(the|your|save|cancel|sign (in|up|out)|new|start|account|profile|dashboard|upload|edit|search|back|next|previous|create|password|forgot|remember|delete|remove|close|choose|welcome|settings|update|submit|loading|email|select|show|hide|results|name|filter|users?|date|status|notifications|reset|download|copy|share|data|view|more|all|enter|please|from|continue|menu|login|register|open|check|read|address|about|home|page|help|ready|clear|retry|report|patient|no results|click|failed|valid|range|profiles|intensity|thickness|angle|water|noise|marrow|quality|good|poor|excellent|signal|measurement|actions|role|total count|raw|chart|server|configured|access|denied|storage|connection|copy|default|enabled|disabled)\b/i]
];
// Limit the default report to modules imported from Next.js entry points.
const reachable=new Set();
function mark(file){
 if(reachable.has(file))return;
 reachable.add(file);
 const imports=ts.preProcessFile(fs.readFileSync(file,'utf8'),true,true).importedFiles;
 for(const {fileName:name} of imports){
  const base=path.posix.normalize((name.startsWith('.')?path.posix.dirname(file):'src')+'/'+name);
  if(!base.startsWith('src/')) continue;
  const target=['.tsx','.ts','/index.tsx','/index.ts',''].map(x=>base+x).find(x=>/\.tsx?$/.test(x)&&fs.existsSync(x));
  if(target)mark(target);
 }
}
for(const name of fs.readdirSync('src/app',{recursive:true})){
 const file='src/app/'+name.replaceAll('\\','/');
 if(/\/(page|layout|template|not-found|error|global-error|loading|default)\.tsx$/.test(file))mark(file);
}
// Settings stores localized message keys in state and calls tr() at render time.
const settingsKeys=new Set();
for(const file of ['src/components/Language.tsx','src/components/settingsLabels.ts']){
 const root=ts.createSourceFile(file,fs.readFileSync(file,'utf8'),ts.ScriptTarget.Latest);
 function collect(n){
  if(ts.isPropertyAssignment(n) && ts.isStringLiteral(n.name))settingsKeys.add(n.name.text);
  ts.forEachChild(n,collect);
 }
 collect(root);
}
const catalog = {...require('../src/i18n/en.json'), ...require('../src/i18n/es.json')};
const found=[];
function visit(dir){
 for(const f of fs.readdirSync(dir,{withFileTypes:true})){
  const file=dir+'/'+f.name;
  if(f.isDirectory()){visit(file);continue}
  if(!/\.tsx?$/.test(file) || file.endsWith('/Language.tsx')) continue;
  if(!reachable.has(file) && !process.argv.includes('--all'))continue;
  for(const a of scan(file)){
   if(/^\.\.?\/|^\S+@\S+$/.test(a.value))continue;
   if(!['jsx','attr','expr','object','alert'].includes(a.kind)) continue;
   if(/(?:^origin-|^[\w_/-]+\/$|dark:|(?:^| )(?:text|bg|flex|border|hover|rounded|cursor|font|items|justify|grid|p[xytblr]?|m[xytblr]?)-|https?:|^\w+:\/\/|^[a-z]+[-_][a-z]+$)/i.test(a.value))continue;
   if(a.kind==='expr' && /^[a-z]+$/.test(a.value))continue;
   if(file==='src/routes.tsx' && a.kind==='object')continue; // Translated in navigation.
   if(file.includes('/settings/') && ['alert','expr'].includes(a.kind) && settingsKeys.has(a.value))continue;
   const match=descriptors.find(([,re])=>re.test(a.value));
   if(match) {
     const covered = input => Object.hasOwn(catalog, input.trim().replace(/\s+/g,' '));
     const status=covered(a.value) ? 'catalog' : 'review';
     found.push({...a,direction:match[0],status});
   }
  }
 }
}
visit('src');
for(const [lang] of descriptors){
 const rows=found.filter(a=>a.direction===lang), counts={};
 console.log(lang, 'without exact catalog key:', rows.filter(a=>a.status==='review').length);
 for(const {file} of rows)counts[file]=(counts[file]||0)+1;
 console.log(lang,rows.length,'candidates in',Object.keys(counts).length,'files');
 console.log(Object.entries(counts).sort((a,b)=>b[1]-a[1]).slice(0,6));
}
if(process.argv.includes('--csv')){
 const quote=x=>'"'+String(x).replace(/^([=+@-])/,"'$1").replaceAll('"','""')+'"';
 fs.mkdirSync('../docs/qa',{recursive:true});
 fs.writeFileSync('../docs/qa/i18n-review.csv','\ufeffdirection,file,line,kind,status,excerpt\n'+found.map(a=>[a.direction,a.file,a.line,a.kind,a.status,a.value.slice(0,100)].map(quote).join(',')).join('\n')+'\n');
}
