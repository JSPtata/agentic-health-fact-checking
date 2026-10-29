
(()=>{
'use strict';
const links=[...document.querySelectorAll(
    '.topbar a[href="flowchart.html"],.topbar a[href="workflow.html"]'
)];
if(links.length){
    links[0].href='flowchart.html';
    links[0].textContent='Explore architecture ↗';
    links.slice(1).forEach(a=>a.remove());
}

function grayMatrix(){
    const cells=[...document.querySelectorAll('.matrix td,#matrix td')];
    const values=cells.map(c=>Number(c.textContent.trim())).filter(Number.isFinite);
    const max=Math.max(1,...values);
    const dark=document.documentElement.dataset.elTheme==='dark';
    cells.forEach(c=>{
        const value=Number(c.textContent.trim());
        if(!Number.isFinite(value))return;
        const gray=Math.round(dark?35+155*value/max:247-190*value/max);
        c.style.setProperty('background',`rgb(${gray},${gray},${gray})`,'important');
        c.style.setProperty('color',gray<128?'#fff':'#171717','important');
    });
}

let mode='light';
try{mode=localStorage.getItem('evidencelens-monochrome')||'light';}catch(e){}
if(!['light','dark'].includes(mode))mode='light';
document.documentElement.dataset.elTheme=mode;

let button=document.getElementById('el-theme-toggle');
if(!button){
    button=document.createElement('button');
    button.id='el-theme-toggle';
    button.type='button';
    document.body.append(button);
}
function label(){
    const dark=document.documentElement.dataset.elTheme==='dark';
    button.textContent=dark?'LIGHT / MODE':'DARK / MODE';
    button.setAttribute('aria-label',
        dark?'Switch to light monochrome theme':'Switch to dark monochrome theme');
    grayMatrix();
}
button.onclick=()=>{
    const next=document.documentElement.dataset.elTheme==='dark'?'light':'dark';
    document.documentElement.dataset.elTheme=next;
    try{localStorage.setItem('evidencelens-monochrome',next);}catch(e){}
    label();
};
label();
})();
