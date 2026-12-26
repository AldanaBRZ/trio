// Runs inside the sealed place that makers/scenes.py opens. It joins scene.jsx, which an AI wrote, with the fixed
// frame below and draws it with fixed settings. Everything here can only write in /film and in its own memory.
import {createRequire} from "node:module";
import fs from "node:fs";
const need=createRequire("/remotion/package.json"),FILM="/film/",job=JSON.parse(fs.readFileSync(FILM+"job.json","utf8"));
const say=x=>{fs.writeFileSync(FILM+"now.tmp",JSON.stringify(x));fs.renameSync(FILM+"now.tmp",FILM+"now.json");};
const wrong=e=>{
  const text=String(e?.stack||e?.message||e),at=[...text.matchAll(/scene\.jsx:(\d+)/g)].map(m=>Number(m[1])),lines=fs.readFileSync(FILM+"scene.jsx","utf8").split("\n");
  const said=String(e?.message||e).replace(/\u001b\[[0-9;]*m/g,"").replace(/\s+/g," ").slice(0,600);
  fs.writeFileSync(FILM+"wrong.json",JSON.stringify({error:said,at:[...new Set(at)].filter(n=>n>0&&n<=lines.length).slice(0,2).map(n=>"line "+n+": "+lines[n-1].trim().slice(0,160))}));process.exit(7);
};
process.on("uncaughtException",wrong);process.on("unhandledRejection",wrong);
fs.mkdirSync("/tmp/app/public",{recursive:true});fs.copyFileSync(FILM+"scene.jsx","/tmp/app/scene.jsx");fs.writeFileSync("/tmp/app/package.json","{}");
fs.writeFileSync("/tmp/app/index.jsx",`import React from "react";import {Composition,registerRoot} from "remotion";import * as S from "./scene.jsx";
const Scene=S.default||S.Scene;if(typeof Scene!=="function")throw Error("The program has no default component.");
registerRoot(()=><Composition id="scene" component={Scene} durationInFrames={${job.frames}} fps={24} width={${job.width}} height={${job.height}}/>);`);
const {bundle}=need("@remotion/bundler"),{selectComposition,renderMedia,renderStill}=need("@remotion/renderer");
say({step:"Building the scene"});
const serveUrl=await bundle({entryPoint:"/tmp/app/index.jsx",outDir:"/tmp/bundle",publicDir:"/tmp/app/public",enableCaching:false,rootDir:"/remotion",
  webpackOverride:c=>({...c,resolve:{...c.resolve,modules:["/remotion/node_modules"]}})});
const chromiumOptions={gl:"swangle"},from={serveUrl,browserExecutable:"/chrome/chrome-headless-shell",chromiumOptions,logLevel:"error",timeoutInMilliseconds:60000};
const composition={...await selectComposition({...from,id:"scene"}),width:job.width,height:job.height,fps:24,durationInFrames:job.frames};
const began=Date.now();
if(job.clip)await renderMedia({...from,composition,codec:"h264",crf:16,pixelFormat:"yuv420p",muted:true,concurrency:4,outputLocation:FILM+"out.mp4",overwrite:true,
  onProgress:({renderedFrames:n})=>say({step:"Rendering",done:Math.min(n,job.frames),of:job.frames,each:n?Math.round((Date.now()-began)/n)/1000:0})});
else await renderStill({...from,composition,frame:Math.floor(job.frames*job.at),imageFormat:"png",output:FILM+"out.png",overwrite:true});
process.exit(0);
