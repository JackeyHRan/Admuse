import { useMemo } from "react";

const LOGO_SRC = `${import.meta.env.BASE_URL}pwa-192.png`;

export function Logo({ className = "h-9 w-9", thinking = false }: { className?: string; thinking?: boolean }) {
  const leftClockwise = useMemo(() => Math.random() < 0.5, [thinking]);
  const spin = (cx: number, cy: number, clockwise: boolean) =>
    clockwise ? `0 ${cx} ${cy}; 360 ${cx} ${cy}` : `360 ${cx} ${cy}; 0 ${cx} ${cy}`;

  return (
    <svg viewBox="0 0 1024 1024" className={`${className} overflow-hidden bg-white select-none`} aria-label="admuse studio" role="img">
      <image href={LOGO_SRC} x="0" y="0" width="1024" height="1024" preserveAspectRatio="xMidYMid meet" />
      {thinking && (
        <g>
          <circle cx="385.4" cy="523" r="21.5" fill="#ffffff" />
          <circle cx="675.8" cy="416.6" r="19" fill="#ffffff" />
          <circle cx="395" cy="515" r="17.5" fill="#111111">
            <animateTransform
              attributeName="transform"
              attributeType="XML"
              type="rotate"
              values={spin(416.5, 494, leftClockwise)}
              dur="1.6s"
              repeatCount="indefinite"
            />
          </circle>
          <circle cx="667" cy="418" r="15.5" fill="#111111">
            <animateTransform
              attributeName="transform"
              attributeType="XML"
              type="rotate"
              values={spin(645, 425, !leftClockwise)}
              dur="2.1s"
              begin="-0.6s"
              repeatCount="indefinite"
            />
          </circle>
        </g>
      )}
    </svg>
  );
}
