// This page owns one real monitoring session. It uses the same browser code as a manual run.
async () => {
  if (!(await ReachyDevice.settings).enabled) throw Error("Reachy is required");
  $('monitorMode').value = 'video'; // Conversation owns the single microphone path.
  $('fixedCamera').value = '';
  $('safetyEnabled').checked = true;
  $('chatSpeak').checked = true;
  const listen = $('robotListen').checked;
  let previousPackets = -1, lastPacketAt = 0;
  window.ziggyHealth = async () => {
    const now = performance.now();
    const stats = await ReachyDevice.stats();
    const packets = stats.audio?.packetsReceived;
    if (packets > 0 && packets !== previousPackets) lastPacketAt = now;
    previousPackets = packets;
    const audio = !!(conversationEnabled && micNode && micContext?.state === 'running' &&
      micStream?.getAudioTracks().some(t => t.readyState === 'live' && !t.muted) &&
      lastPacketAt && now-lastPacketAt < 5000);
    return {
      monitoring: monitor.enabled,
      head: ReachyDevice.headReady,
      video: !!(stream?.active && stats.connected && monitor.captureCount > 0 &&
        ReachyDevice.frameAge < 5000 && monitorNow()-(monitor.frames.items.at(-1)?.timestamp ?? 0) < 5),
      listen: listen && !audioPausedByVoice, audio, fault: !!monitor.reviewQueue.fault,
      delivery: !!safetyUI.audioError,
    };
  };
  await startMonitoring();
  if (!monitor.enabled) throw Error("Monitoring did not start");
}
