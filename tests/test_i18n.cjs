const { test } = require('node:test');
const assert = require('node:assert/strict');
const { JSDOM } = require('jsdom');
const fs = require('node:fs');
const tick = () => new Promise(resolve=>setImmediate(resolve));
const catalog=JSON.parse(fs.readFileSync('app/static/locales/messages.json','utf8'));
async function setup(extra='') {
 const dom=new JSDOM(`<html lang="ru"><head><script id="ui-catalog" type="application/json">${JSON.stringify(catalog)}</script></head><body>
 <select data-language-select><option value="ru">Русский</option><option value="kk">Қазақша</option><option value="en">English</option></select>
 <button id="send">Отправить</button><div id="owned"></div><textarea id="draft">Отправить</textarea><div data-i18n-skip id="history">Отправить</div><pre id="output">Отправить\nҚазақша\nlast line\n</pre>${extra}</body></html>`, {url:'http://localhost',runScripts:'outside-only'});
 await new Promise(resolve=>dom.window.addEventListener('load',resolve,{once:true}));
 const calls=[]; const notices=[];
 dom.window.PythonTeacherApp={fetchJSON:(url,options)=>new Promise((resolve,reject)=>calls.push({url,options,resolve,reject})),showNotice:(...a)=>notices.push(a)};
 dom.window.eval(fs.readFileSync('app/static/js/i18n.js','utf8'));
 dom.window.document.dispatchEvent(new dom.window.Event('DOMContentLoaded'));
 return {dom,w:dom.window,calls,notices,el:id=>dom.window.document.getElementById(id)};
}

test('live translation preserves user data and handles later UI mutations',async()=>{
 const p=await setup();
 const pending=p.w.PythonTeacherI18n.change('en');
 assert.equal(p.el('send').textContent,'Send');
 assert.equal(p.el('draft').value,'Отправить');
 assert.equal(p.el('history').textContent,'Отправить');
 assert.equal(p.el('output').textContent,'Отправить\nҚазақша\nlast line\n');
 p.el('owned').innerHTML='<span>Активный диалог · 5 сообщений</span><input placeholder="Сообщение" value="Сообщение">';
 await tick();
 assert.equal(p.el('owned').querySelector('span').textContent,'Active conversation · 5 messages');
 assert.equal(p.el('owned').querySelector('input').placeholder,'Message');
 assert.equal(p.el('owned').querySelector('input').value,'Сообщение');
 p.calls[0].resolve({}); await pending;
 const kk=p.w.PythonTeacherI18n.change('kk');
 assert.equal(p.el('send').textContent,'Жіберу');
 assert.equal(p.el('owned').querySelector('span').textContent,'Белсенді диалог · 5 хабарлама');
 p.calls[1].resolve({}); await kk;
 p.dom.window.close();
});

test('rapid changes are serialized and persist the latest selection',async()=>{
 const p=await setup(); const pending=p.w.PythonTeacherI18n.change('en');
 p.w.PythonTeacherI18n.change('kk');
 assert.equal(p.calls.length,1); assert.equal(p.el('send').textContent,'Жіберу');
 p.calls[0].resolve({}); await tick();
 assert.equal(p.calls.length,2); assert.equal(p.calls[1].options.body.language,'kk');
 p.calls[1].resolve({}); await pending;
 assert.equal(p.w.PythonTeacherI18n.language,'kk'); p.dom.window.close();
});

test('failed save restores the confirmed language and preserves the draft',async()=>{
 const p=await setup(); const pending=p.w.PythonTeacherI18n.change('en');
 p.calls[0].reject(new Error('offline')); await pending;
 assert.equal(p.w.PythonTeacherI18n.language,'ru'); assert.equal(p.el('send').textContent,'Отправить');
 assert.equal(p.el('draft').value,'Отправить'); assert.equal(p.notices.length,1); p.dom.window.close();
});

test('loading button restores its label in the current language',async()=>{
 const p=await setup(); p.w.eval(fs.readFileSync('app/static/js/main.js','utf8'));
 p.w.PythonTeacherApp.fetchJSON=async()=>({});
 p.w.PythonTeacherApp.setButtonLoading(p.el('send'),true,'Отвечаю...'); await tick();
 await p.w.PythonTeacherI18n.change('en');
 assert.equal(p.el('send').textContent,'Answering...');
 p.w.PythonTeacherApp.setButtonLoading(p.el('send'),false); await tick();
 assert.equal(p.el('send').textContent,'Send'); assert.equal(p.el('send').disabled,false); p.dom.window.close();
});
