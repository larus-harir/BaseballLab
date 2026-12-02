'use strict';
window.managerVault=(()=>{
 const endpoint='/api/manager/saves',schema='baseballlab-browser-saves-v1';
 const validId=id=>typeof id==='string'&&/^[a-f0-9]{24}$/.test(id);
 const volatile=new Map();
 let database;
 const get=id=>document.getElementById(id);
 const message=text=>{get('cloud-save-status').textContent=text};
 const open=()=>database??=new Promise((resolve,reject)=>{
  const request=indexedDB.open('baseballlab-manager-saves',1);
  request.onupgradeneeded=()=>request.result.createObjectStore('seasons',{keyPath:'id'});
  request.onsuccess=()=>resolve(request.result);
  request.onerror=()=>reject(request.error);
  request.onblocked=()=>reject(Error('저장소가 다른 탭에서 열려 있습니다.'));
 });
 function transaction(db,mode,operation){
  return new Promise((resolve,reject)=>{
   const tx=db.transaction('seasons',mode);
   const request=operation(tx.objectStore('seasons'));
   tx.oncomplete=()=>resolve(request.result);
   tx.onabort=()=>reject(tx.error);
   tx.onerror=()=>reject(tx.error);
  });
 }
 function newer(list,record){
  if(!list.has(record.id)||list.get(record.id).revision<=record.revision)
   list.set(record.id,record);
 }
 async function all(){
  const records=new Map();
  try{
   for(const item of await transaction(await open(),'readonly',store=>store.getAll()))newer(records,item);
  }catch{
   message('브라우저 저장 공간을 열 수 없습니다. 플레이 후 백업 파일을 받아 두세요.');
  }
  for(const item of volatile.values())newer(records,item);
  return [...records.values()];
 }
 async function accept(backup){
  if(!backup)return;
  newer(volatile,backup);
  try{
   await transaction(await open(),'readwrite',store=>{
    const request=store.get(backup.id);
    request.onsuccess=()=>{
     if(!request.result||request.result.revision<=backup.revision)store.put(backup);
    };
    return request;
   });
   if(volatile.get(backup.id)===backup)volatile.delete(backup.id);
  }catch{
   get('cloud-save-panel').open=true;
   message('자동 저장 공간이 부족하거나 사용할 수 없습니다. 이 창을 닫기 전에 백업 파일을 받아 두세요.');
  }
 }
 async function request(token,backup,query=''){
  const options=backup?{method:'POST',headers:{'X-Lab-Token':token,'Content-Type':'application/json'},
   body:JSON.stringify(backup)}:{};
  const response=await fetch(endpoint+query,options);
  if(!response.ok){
   const error=await response.json().catch(()=>null);
   throw Error(error?.error??'잠시 후 다시 시도하세요.');
  }
  return response.json();
 }
 async function prepare(token){
  get('cloud-save-panel').hidden=false;
  get('cloud-save-export').onclick=async()=>{
   const records=await all();
   if(!records.length){message('아직 보관한 시즌이 없습니다.');return}
   let selected=null;
   try{selected=localStorage.getItem('baseball-manager-season')}catch{}
   const url=URL.createObjectURL(new Blob([JSON.stringify({schema,selected,records})],{type:'application/json'}));
   const link=document.createElement('a');
   link.href=url;link.download='BaseballLab-manager-backup.json';
   document.body.append(link);link.click();link.remove();
   setTimeout(()=>URL.revokeObjectURL(url),60000);
  };
  get('cloud-save-import').onchange=async event=>{
   const input=event.target,file=input.files[0];
   if(!file)return;
   input.disabled=true;
   try{
    if(file.size>48*1024*1024)throw Error('백업 파일 크기는 최대 48MB입니다.');
    const doc=JSON.parse(await file.text());
    if(doc?.schema!==schema||!Array.isArray(doc.records)||!doc.records.length||
       !doc.records.every(item=>validId(item?.id)&&Number.isSafeInteger(item.revision)))
     throw Error('BaseballLab 감독 기록 백업 파일을 선택하세요.');
    message('감독 기록을 복원하는 중입니다.');
    for(const backup of doc.records){await request(token,backup);await accept(backup)}
    const selected=doc.records.some(item=>item.id===doc.selected)?doc.selected:doc.records.at(-1).id;
    location.href='/manager?season='+encodeURIComponent(selected);
   }catch(error){message('복원하지 못했습니다. '+error.message)}
   finally{input.value='';input.disabled=false}
  };
  const records=await all();
  if(!records.length)return;
  const revisions=await request(token,null,await seasonQuery(records));
  for(const backup of records){
   if((revisions[backup.id]??-1)>=backup.revision)continue;
   try{await request(token,backup)}
   catch(error){
    get('cloud-save-panel').open=true;
    message('일부 기록을 복원하지 못했습니다. '+error.message);
   }
  }
 }
 async function seasonQuery(records){
  const query=new URLSearchParams();
  for(const item of records??await all())if(validId(item.id))query.append('id',item.id);
  return '?'+query;
 }
 return {prepare,accept,seasonQuery};
})();
