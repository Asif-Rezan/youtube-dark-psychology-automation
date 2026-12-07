const {test}=require('node:test');
const assert=require('node:assert/strict');
const {compose}=require('./music_rnn.cjs');
const valid={totalQuantizedSteps:512,notes:Array.from({length:8},(_,i)=>({pitch:62,quantizedStartStep:i*4,quantizedEndStep:i*4+3}))};
test('sparse candidate retries with changed temperature',async()=>{const temperatures=[];const result=await compose({continueSequence:async(p,s,t)=>{temperatures.push(t);return temperatures.length===1?{totalQuantizedSteps:512,notes:[]}:valid;}},{});assert.equal(result,valid);assert.deepEqual(temperatures,[.55,.7]);});
test('invalid candidates exhaust bounded attempts',async()=>{let calls=0;await assert.rejects(()=>compose({continueSequence:async()=>{calls++;return {totalQuantizedSteps:512,notes:[]};}},{}),/three/);assert.equal(calls,3);});
test('malformed note timing never accepted',async()=>{await assert.rejects(()=>compose({continueSequence:async()=>({...valid,notes:valid.notes.map(n=>({...n,quantizedEndStep:0}))})},{}),/three/);});
