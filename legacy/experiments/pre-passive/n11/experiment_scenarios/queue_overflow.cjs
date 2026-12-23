// Single-use sidecar inside the disposable camera container. No media logging.
const udp = require('node:dgram');
const {networkInterfaces} = require('node:os');
const {createInterface} = require('node:readline');
const front = udp.createSocket('udp4'), back = udp.createSocket('udp4');
const local = networkInterfaces().eth0.find(x => x.family === 'IPv4').address;
const fifo = [];
const counters = {offered:0, sent:0, drops:0};
let client, video, capacity, connected = false;
const reply = data => console.log(JSON.stringify(data));
front.on('message', (buf, peer) => {
  if (!connected) return;
  if (!client && buf.readUInt32BE(4) === 0x2112a442) client = peer;
  if (peer.address === client?.address && peer.port === client.port) back.send(buf);
});
const forward = buf => front.send(buf, client.port, client.address);
function drain() {
  forward(fifo.shift());
  counters.sent++;
  if (fifo.length) schedule();
}
function schedule() {
  // Fixed 8 Mbit/s serialization, with Node timer granularity.
  setTimeout(drain, Math.ceil(fifo[0].length / 1000));
}
back.on('message', buf => {
  if (!client) return;
  if (!video || buf.length < 12 || (buf[0] >> 6) !== 2 ||
      (buf[1] >= 192 && buf[1] <= 223) || buf.readUInt32BE(8) !== video) return forward(buf);
  counters.offered++;
  if (fifo.length >= capacity) { counters.drops++; return; }
  fifo.push(buf);
  if (fifo.length === 1) schedule();
});
front.bind(49876, () => reply({local}));
createInterface({input:process.stdin}).on('line', line => {
  const cmd = JSON.parse(line);
  if (cmd.backend && !connected) {
    back.connect(cmd.backend, local, () => { connected = true; reply({connected}); });
    return;
  }
  if (cmd.finish) {
    back.on("error", error => { if (error.code !== "ECONNREFUSED") throw error; });
    reply({measured:true});
    return;
  }
  if (cmd.start) {
    video = cmd.video;
    capacity = cmd.capacity;
    setTimeout(() => { capacity = 512; }, 350);
  }
  reply({...counters, depth:fifo.length, video, capacity});
});
