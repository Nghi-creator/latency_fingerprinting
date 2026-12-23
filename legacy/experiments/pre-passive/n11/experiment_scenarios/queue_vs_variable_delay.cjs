const udp=require('node:dgram'), {networkInterfaces}=require('node:os');
const {createInterface}=require('node:readline');
const front=udp.createSocket('udp4'), back=udp.createSocket('udp4');
const local=networkInterfaces().eth0.find(x=>x.family==='IPv4').address;
let client,video,mode,delay,amp,epoch,connected=false,active=false;
let offeredBytes=0;
let offered=0,sent=0,drops=0,depth=0,waitN=0,waitMs=0,heldVideo=0,pending=0;
let lastDue=0; const reply=d=>console.log(JSON.stringify(d));
front.on('message',(b,p)=>{
 if(!connected) return;
 if(!client && b.length>=8 && b.readUInt32BE(4)===0x2112a442) client=p;
 if(p.address===client?.address && p.port===client.port) back.send(b);
});
const forward=b=>front.send(b,client.port,client.address);
function deliver(x){
 pending--;
 if(x.v){depth--;sent++;waitN++;waitMs+=performance.now()-x.t;}
 forward(x.b);
}
function enqueue(x){
 const service=x.b.length*8/40000; // 40 Mbit/s when the shared link is open
 let start=Math.max(x.t,lastDue);
 const phase=(start-epoch)%100;
 if(phase<30)start+=30-phase;
 else if(phase+service>=100)start+=130-phase;
 lastDue=start+service;
 if(x.v && start-x.t>1)heldVideo++;
 setTimeout(()=>deliver(x),Math.max(0,Math.ceil(lastDue+50-performance.now())));
}
back.on('message',b=>{
 if(!client)return;
 if(!mode)return forward(b);
 const v=b.length>=12 && (b[0]>>6)===2 && !(b[1]>=192&&b[1]<=223) && b.readUInt32BE(8)===video;
 if(v){offered++;offeredBytes+=b.length;}
 if(pending>=8192){if(v)drops++;throw Error('unexpected pilot buffer limit');}
 const x={b,v,t:performance.now()}; pending++;
 if(v)depth++;
 if(mode==='queue')enqueue(x);
 else if(mode==='variable')setTimeout(()=>deliver(x),Math.max(1,Math.ceil(delay+amp*Math.sin(2*Math.PI*(x.t-epoch)/175))));
 else throw Error('unknown pilot mode');
});
front.bind(49876,()=>reply({local}));
createInterface({input:process.stdin}).on('line',line=>{
 const c=JSON.parse(line);
 if(c.backend&&!connected){back.connect(c.backend,local,()=>{connected=true;reply({connected});});return;}
 if(c.finish){back.on('error',e=>{if(e.code!=='ECONNREFUSED')throw e;});reply({measured:true});return;}
 if(c.start&&!mode){video=c.video;mode=c.arm;delay=c.delay;amp=c.amp;epoch=performance.now();}
 if(video!==c.video)throw Error('unexpected SSRC change');
 reply({offered,sent,drops,depth,video,capacity:512,waitN,waitMs,heldVideo,mode,delay,offeredBytes, sampleMs:performance.now()});
});
