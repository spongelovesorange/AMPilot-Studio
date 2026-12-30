import test from 'node:test';
import assert from 'node:assert/strict';
import {conversationLanguage} from '../../frontend/studio/lib/work-plan.ts';
test('a short technical decision reply with no CJK does not flip an all-Chinese thread to English',()=>{
 const state={messages:[
  {role:'user',text:'你好，我想设计一个新的抗菌肽'},
  {role:'assistant',text:'好的'},
  {role:'user',text:'His6-SUMO-TEV'},
 ]};
 assert.equal(conversationLanguage(state),'zh');
 assert.equal(conversationLanguage({messages:[{role:'user',text:'His6-SUMO-TEV'}]}),'en');
});
test('notation with spaces in it is not a language, whatever it is made of',()=>{
 // Found by running the product: a measurement typed into an all-Chinese thread
 // turned the whole interface English. The old rule accepted any message with a
 // space as a deliberate language choice, and a researcher here types measurements,
 // sequences and assay conditions constantly.
 const chinese=[{role:'user',text:'我们做猪肉表面的抗菌肽'},{role:'assistant',text:'好的'}];
 for (const notation of ['MIC 128 ug/mL','pH 5.5, 4C, 7 days','KWKLFKKIGAVLKVL AMP-010','>128 ug/mL','AMP-9ba63a-010 AMP-9ba63a-013'])
  assert.equal(conversationLanguage({messages:[...chinese,{role:'user',text:notation}]}),'zh',notation);
});
test('a researcher who actually writes English still gets English immediately',()=>{
 const chinese=[{role:'user',text:'我们做猪肉表面的抗菌肽'}];
 assert.equal(conversationLanguage({messages:[...chinese,{role:'user',text:'Continue in English.'}]}),'en');
 assert.equal(conversationLanguage({messages:[...chinese,{role:'user',text:'please use these two candidates'}]}),'en');
 // And an English thread that has only ever carried notation stays English.
 assert.equal(conversationLanguage({messages:[{role:'user',text:'MIC 128 ug/mL'}]}),'en');
});
test('the cue is the most recent message that carries one, not the most recent message',()=>{
 const messages=[
  {role:'user',text:'design an antimicrobial peptide for pork surfaces'},
  {role:'user',text:'这条我们改成中文继续'},
  {role:'user',text:'AMP-010'},
  {role:'user',text:'MIC 128 ug/mL'},
 ];
 assert.equal(conversationLanguage({messages}),'zh');
});
