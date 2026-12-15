import fs from 'node:fs';
import {sourceReceipt} from './acquisition/rawObservation.mjs';
import {exportAcquiredPairedPhases} from './acquisition/pairedObservation.mjs';
import {runNativeBrowserAcceptance} from '../n10/browser/nativeBrowserAcceptance.mjs';
import {inspectPairedAcquisition} from './receipts/pairedObservationReceipt.mjs';
import {createHash} from 'node:crypto';
const [, , dir, image, revision, id, arm] = process.argv;
const json = data => JSON.stringify(data,null,2)+'\n';
const save = (file,data) => fs.writeFileSync(dir+'/'+file+'.json',json(data),{flag:'wx'});
const sources = await sourceReceipt();
const plan = {acquisition_id:id, producer_revision:revision, image,
  keyframe_max_dist:12, temporal_contract:'source_local_stable_phase_v1', arm, capacity:arm==='clean'?512:2,
  source_manifest_hash:'sha256:'+createHash('sha256').update(json(sources)).digest('hex')};
save('plan',plan);
save('sources',sources);
try {
  const run = await runNativeBrowserAcceptance(image,'engineering-n11-paired-observation',
    {comparisonCaseId:id, capacity:plan.capacity, log:dir+'/queue.jsonl'});
  save('acquisition',run);
  const receipt = inspectPairedAcquisition(run,{method:'queue-paired-v1',role:'queue_engineering'});
  save('control',receipt);
  await exportAcquiredPairedPhases(dir,run,plan);
  if(json(await sourceReceipt())!==json(sources)) throw Error('producer changed');
} catch (e) {
  if(e.acquisition) save('acquisition',e.acquisition);
  console.error(e.message.split('\n')[0],e.stack.split('\n').filter(l=>l.startsWith('    at ')).slice(0,3));
  process.exitCode=1;
}
