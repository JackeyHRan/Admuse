import { forwardRef, useEffect, useRef, useState } from "react";
import type { VideoHTMLAttributes } from "react";
import { registerVideo } from "@/lib/videoQueue";

export default forwardRef<HTMLVideoElement, VideoHTMLAttributes<HTMLVideoElement>>(
  function Video(props, ref) {
    const inner = useRef<HTMLVideoElement | null>(null);
    const [visible, setVisible] = useState(false);
    const src = props.src;
    useEffect(() => {
      const el = inner.current;
      if (!el || !el.isConnected || visible) return;
      if (typeof IntersectionObserver === "undefined") { setVisible(true); return; }
      const io = new IntersectionObserver((es) => {
        if (es.some((e) => e.isIntersecting)) { setVisible(true); io.disconnect(); }
      }, { rootMargin: "600px 0px" });
      io.observe(el);
      return () => io.disconnect();
    }, [visible]);
    useEffect(() => {
      const el = inner.current;
      if (!el || !el.isConnected) return;
      if (!el.getAttribute("src") && !el.currentSrc) return; /* 无源：不入队 */
      return registerVideo(el); /* src 变化 → 元素重置 → 重新入队 */
    }, [src, visible]);
    const setRef = (n: HTMLVideoElement | null) => {
      inner.current = n;
      if (typeof ref === "function") ref(n);
      else if (ref) ref.current = n;
    };
    return <video {...props} src={visible ? src : undefined} preload="none" ref={setRef} />;
  }
);
