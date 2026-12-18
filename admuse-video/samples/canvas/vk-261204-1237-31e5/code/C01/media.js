/* Optional media helpers; the page remains responsible for frame readiness. */
window.VKMedia = (() => {
  function readyVideo(video, timeout=10000) {
    if (video.error) return Promise.reject(Error(`Video: ${video.currentSrc||video.src}: ${video.error.message}`));
    if (video.readyState>=2) return Promise.resolve();
    return new Promise((resolve,reject)=>{
      const clean=()=>{clearTimeout(timer);video.removeEventListener('loadeddata',done);video.removeEventListener('error',fail)};
      const done=()=>{clean();resolve()};
      const fail=()=>{clean();reject(Error(`Video cannot decode: ${video.currentSrc||video.src}: ${video.error?.message||'timeout'}`))};
      const timer=setTimeout(fail,timeout);
      video.addEventListener('loadeddata',done);video.addEventListener('error',fail);
      video.load();
    });
  }
  async function seekVideo(video,t,{fps=30,loop=false,timeout=10000}={}) {
    if(!Number.isFinite(t)||t<0) throw Error('Video time must be nonnegative seconds');
    if(!Number.isFinite(fps)||fps<=0) throw Error('Video fps must be positive');
    await readyVideo(video,timeout);
    if(!Number.isFinite(video.duration)||video.duration<=0) throw Error('Video duration unavailable');
    const target=loop?t%video.duration:Math.min(t,Math.max(0,video.duration-1/fps));
    video.pause();
    if(Math.abs(video.currentTime-target)<1e-6&&!video.seeking) return;
    await new Promise((resolve,reject)=>{
      const clean=()=>{clearTimeout(timer);video.removeEventListener('seeked',done);video.removeEventListener('error',fail)};
      const done=()=>{clean();resolve()};
      const fail=()=>{clean();reject(Error(`Video seek failed at ${target}s: ${video.currentSrc||video.src}`))};
      const timer=setTimeout(fail,timeout);
      video.addEventListener('seeked',done);video.addEventListener('error',fail);
      if(Math.abs(video.currentTime-target)>=1e-6) video.currentTime=target;
    });
  }
  return {readyVideo,seekVideo};
})();
