window.queueStats = async () => {
  const stats = await active.pc.getStats();
  const videos = [...stats.values()].filter(r => r.type === 'inbound-rtp' && r.kind === 'video');
  if (videos.length !== 1) throw Error('single inbound video required');
  const video = videos[0], transport = stats.get(video.transportId);
  const pair = stats.get(transport.selectedCandidatePairId);
  const remote = stats.get(pair.remoteCandidateId);
  if (pair.state !== 'succeeded' || remote.address !== '127.0.0.1' || remote.protocol !== 'udp')
    throw Error('selected queue endpoint unavailable');
  return {pair:pair.id, changes:transport.selectedCandidatePairChanges, port:remote.port,
          received:video.packetsReceived, ssrc:video.ssrc};
};
