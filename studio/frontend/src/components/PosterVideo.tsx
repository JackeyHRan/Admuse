import { useEffect, useState } from "react";
import { mediaUrl, posterUrl } from "@/lib/api";
import Video from "@/components/Video";
import { FadeImage, Icon } from "@/components/ui";

/* 网格卡片的视频位：先发一张几十 KB 的首帧图（服务端 ffmpeg 抽帧并按文件+宽度缓存），
   点一下才换成 <video> 真播。一屏十几张卡跑的都是这条路径，用图省掉每张一次视频 Range
   请求和上百 MB 传输；抽帧失败（读不出/没 ffmpeg）就退回原来的视频元素，行为与改前一致。 */
export default function PosterVideo({ file, thumb = 320, title, hoverPlay = false, className = "" }: {
  file: string;
  thumb?: number;
  /** 播放器的无障碍名（卡片抬头已写片名时可不传） */
  title?: string;
  /** 静息时不遮挡封面，仅在卡片/舞台悬停或移动端显露播放浮球 */
  hoverPlay?: boolean;
  className?: string;
}) {
  const [playing, setPlaying] = useState(false);
  const [noPoster, setNoPoster] = useState(false);
  useEffect(() => { setPlaying(false); setNoPoster(false); }, [file]);
  const thumbSrc = posterUrl(file, thumb);

  if (playing || noPoster) {
    return <Video src={mediaUrl(file)} poster={!noPoster ? thumbSrc : undefined} controls autoPlay playsInline title={title}
      className={className} />;
  }
  return (
    <button type="button" title={title ? `播放：${title}` : "播放"}
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); setPlaying(true); }}
      className="group/pv relative block h-full w-full cursor-pointer overflow-hidden bg-stage">
      {/* 同源首帧图放作环境光模糊衬底（命中同一缓存，零额外请求），非 9:16 视频不再露出死板灰边 */}
      <img src={thumbSrc} alt="" aria-hidden loading="lazy" decoding="async"
        className="pointer-events-none absolute inset-0 h-full w-full scale-125 object-cover opacity-50 blur-xl saturate-150" />
      <FadeImage src={thumbSrc} alt="" loading="lazy" decoding="async"
        onError={() => setNoPoster(true)}
        className={`relative z-[1] ${className} transition-transform duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:scale-[1.035] group-hover/pv:scale-[1.035]`} />
      {/* 顶/底柔和暗角：保证叠层胶囊徽标清晰可读，同时保持主体画面通透 */}
      <span aria-hidden className="pointer-events-none absolute inset-x-0 top-0 z-[2] h-12 bg-gradient-to-b from-black/28 to-transparent" />
      <span aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 z-[2] h-16 bg-gradient-to-t from-black/52 via-black/14 to-transparent" />
      <span className="pointer-events-none absolute inset-0 z-[3] flex items-center justify-center">
        <span className={`flex h-10 w-10 items-center justify-center rounded-full bg-black/44 text-white ring-1 ring-inset ring-white/35 backdrop-blur-md shadow-[0_8px_24px_rgba(0,0,0,0.3)] transition duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] ${
          hoverPlay
            ? "max-md:opacity-85 md:scale-90 md:opacity-0 md:group-hover:scale-100 md:group-hover:opacity-100 md:group-hover/pv:scale-105 md:group-hover/pv:opacity-100"
            : "opacity-85 group-hover/pv:scale-110 group-hover/pv:opacity-100"
        } group-active/pv:scale-95`}>
          <Icon name="play" size={14} className="translate-x-[0.5px] fill-current" />
        </span>
      </span>
    </button>
  );
}
