import test from 'node:test'
import assert from 'node:assert/strict'
import {draftBook} from './drafts.js'
function storage(t){
 let data=null
 Object.defineProperty(globalThis,'sessionStorage',{configurable:true,value:{
  getItem:()=>data,setItem:(k,v)=>{data=v},removeItem:()=>{data=null}
 }})
 t.after(()=>delete globalThis.sessionStorage)
 return ()=>data
}
test('reload restores only text for the authenticated account and chat',t=>{
 const data=storage(t),book=draftBook()
 book.authorize('account','')
 book.save('a','first',[{name:'private-name',bytes:'file contents'}])
 book.save('b','second',[],false,true)
 assert.ok(!data().includes('private-name')&&!data().includes('file contents'))
 const second=draftBook()
 assert.equal(second.read('a'),undefined)
 assert.equal(second.authorize('account','b').value,'second')
 assert.equal(second.read('a').reattach,true)
 assert.deepEqual(second.read('a').files,[])
 second.save('b','')
 assert.equal(draftBook().authorize('account','b'),undefined)
 assert.equal(draftBook().authorize('other','a'),undefined)
 assert.equal(data(),null)
})
test('new text wins while identity loads, pending state survives, logout clears',t=>{
 const data=storage(t),book=draftBook()
 book.authorize('a','')
 book.save('','old',[],true,true)
 const fresh=draftBook()
 assert.equal(fresh.authorize('a','').pending,true)
 const another=draftBook()
 another.save('','new',[],false,true)
 assert.equal(another.authorize('a','').value,'new')
 another.clear();assert.equal(data(),null);assert.equal(another.read(''),undefined)
})
test('age, size and quota limits preserve in-memory use',t=>{
 const data=storage(t),book=draftBook()
 book.authorize('a','')
 book.save('a','large'.repeat(14000),[],false,true)
 assert.equal(data(),null)
 book.save('b','short',[],false,true)
 const item=JSON.parse(data());item.rows[0][2]-=7201000
 sessionStorage.setItem('',JSON.stringify(item))
 assert.equal(draftBook().authorize('a','b'),undefined)
 sessionStorage.setItem=()=>{throw new Error('quota')}
 book.save('c','in memory',[],false,true)
 assert.equal(book.read('c').value,'in memory')
})
