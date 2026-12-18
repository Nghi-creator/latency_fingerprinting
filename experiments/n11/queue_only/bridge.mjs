import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {appendFileSync} from 'node:fs';
import assert from 'node:assert/strict';

export async function bridge(first, name, docker, command, options) {
  const published = command(['port', name, '49876/udp']);
  assert.match(published, /^127\.0\.0\.1:\d+$/);
  const port = Number(published.split(':')[1]);
  const child = spawn(docker, ['exec','-i',name,'node',
    '/app/engine/runtime/scripts/research/n11/relay.cjs'], {stdio:['pipe','pipe','inherit']});
  const lines = createInterface({input:child.stdout})[Symbol.asyncIterator]();
  const read = async () => JSON.parse((await lines.next()).value);
  const ask = data => { child.stdin.write(JSON.stringify(data)+'\n'); return read(); };
  const log = data => appendFileSync(options.log, JSON.stringify(data)+'\n');
  const {local} = await read();
  log({port});
  let bound = false;
  await first.exposeFunction('queueCandidate', async line => {
    const fields = line.split(' ');
    if (bound || fields[2].toLowerCase() !== 'udp' || fields[4] !== local ||
        fields[7] !== 'host' || !/^\d+$/.test(fields[5])) return null;
    bound = true;
    assert.ok((await ask({backend:Number(fields[5])})).connected);
    fields[4] = '127.0.0.1';
    fields[5] = String(port);
    return fields.join(' ');
  });
  return async (phase, edge) => {
    const stats = await first.evaluate(() => window.queueStats());
    const row = await ask({start:edge==='start',video:stats.ssrc, capacity:options.capacity});
    log({phase, edge, ...stats, ...row});
    assert.equal(row.video, stats.ssrc);
    assert.equal(row.capacity, edge==='start'?options.capacity:512);
    assert.equal(stats.port, port);
    if (phase === 'recovery' && edge === 'end') assert.ok((await ask({finish:true})).measured);
  };
}
