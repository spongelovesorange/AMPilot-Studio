import test from 'node:test';
import assert from 'node:assert/strict';
import { blankFeedback, feedbackIssues, feedbackPayload, feedbackAttempt, submitFeedback } from '../../frontend/studio/lib/feedback.ts';
const draft = () => ({...blankFeedback(),title:'Export issue',text:'The download never started.'});
const context = {page:'research',model:'test-model',language:'en'};
const receipt = {id:'a'.repeat(32),created:1234,saved:true};

test('feedback context and conversation reference require an explicit choice',()=>{
  let d=draft(); let p=feedbackPayload(d,context,'thread-a');
  assert.equal(p.context,null);assert.equal(p.thread_id,null);
  d.includeContext=true;d.threadId='thread-a';
  p=feedbackPayload(d,{...context,privateChat:'never send'},'thread-a');
  assert.deepEqual(p.context,context);assert.equal(p.thread_id,'thread-a');
  assert.equal(feedbackPayload(d,context,'thread-b').thread_id,null);
});
test('empty fields, oversized details and invalid contact information are caught',()=>{
  assert.deepEqual(feedbackIssues(draft()),{title:false,text:false,email:false});
  assert.equal(feedbackIssues({...draft(),title:'   '}).title,true);
  assert.equal(feedbackIssues({...draft(),text:'x'.repeat(5001)}).text,true);
  assert.equal(feedbackIssues({...draft(),replyEmail:'invalid'}).email,true);
  assert.equal(feedbackIssues({...draft(),replyEmail:' person@example.org '}).email,false);
});
test('retry retains its id but edited feedback starts a distinct submission',()=>{
  const p=feedbackPayload(draft(),context,'');
  const first=feedbackAttempt(p,null,()=> 'first-key');
  assert.equal(feedbackAttempt(p,first,()=> 'unexpected'),first);
  assert.equal(feedbackAttempt({...p,text:'A new issue.'},first,()=> 'second-key').clientId,'second-key');
});
test('successful submission sends the stable key and requires a real receipt',async()=>{
  const p=feedbackPayload(draft(),context,'');const a=feedbackAttempt(p,null,()=> 'stable-key');
  const result=await submitFeedback(p,a,{fetcher:async(url,options)=>{
    assert.equal(url,'/api/studio/feedback');assert.equal(options.headers['X-AMPilot-Client'],'studio');
    assert.equal(JSON.parse(options.body).client_id,'stable-key');return new Response(JSON.stringify(receipt));
  }});assert.deepEqual(result,receipt);
  await assert.rejects(submitFeedback(p,a,{fetcher:async()=>new Response('{"saved":true}')}));
});
test('rate limits and an HTML gateway response cannot appear as successful delivery',async()=>{
  for(const status of [429,502]) await assert.rejects(submitFeedback(feedbackPayload(draft(),context,''),{clientId:'same',signature:''},{fetcher:async()=>new Response('<html>error</html>',{status})}),e=>e.status===status);
});
test('a request that never answers times out so the user can retry',async()=>{
  await assert.rejects(submitFeedback(feedbackPayload(draft(),context,''),{clientId:'same',signature:''},{timeoutMs:5,fetcher:async(_,options)=>new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(new Error('aborted'))))}),/aborted/);
});
