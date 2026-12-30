import test from 'node:test';
import assert from 'node:assert/strict';
import { excludedDeliverables, thisRound } from '../../frontend/studio/lib/brief-deliverables.ts';

test('a first-round brief does not print what needs a chosen candidate as this run\'s output',()=>{
 const brief={deliverables:['candidates','evaluation','interactive_map','formulation','illustrated_report'],
              later_rounds:['interactive_map','formulation']};
 assert.deepEqual(thisRound(brief),['candidates','evaluation','illustrated_report']);
 // They are still what the researcher asked for, so they do not fall into "not in this run",
 // whose note invites them to ask for it -- they already did.
 assert.deepEqual(excludedDeliverables(brief.deliverables),['experiment_plan']);
});

test('a brief with nothing deferred is unchanged, and junk does not throw',()=>{
 assert.deepEqual(thisRound({deliverables:['candidates','evaluation']}),['candidates','evaluation']);
 assert.deepEqual(thisRound({deliverables:['candidates'],later_rounds:[]}),['candidates']);
 assert.deepEqual(thisRound({}),[]);
 assert.deepEqual(thisRound(null),[]);
 assert.deepEqual(thisRound({deliverables:'candidates',later_rounds:'x'}),[]);
 assert.deepEqual(excludedDeliverables(undefined),[]);
});
