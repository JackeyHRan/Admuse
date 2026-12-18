// boot.tsx —— videokit TSX 通道启动器：满足 htmlfx 页面契约 window.seek(frame)（同步纯函数）。
// seek = flushSync 同步重渲当前帧（无 rAF / 无动画状态；视频帧对齐由 CDP 侧等 __vkfxPending 完成）。
import React from 'react';
import {createRoot} from 'react-dom/client';
import {flushSync} from 'react-dom';
import {FXRoot} from './shim';

export function bootVK(render: (tl: any, frame: number) => React.ReactNode, tl: any): void {
  const el = document.getElementById('vkfx')!;
  const root = createRoot(el);
  (window as any).seek = (frame: number): void => {
    flushSync(() => {
      root.render(
        <FXRoot frame={frame} fps={tl.fps || 24} width={tl.width || 768} height={tl.height || 1344}>
          {render(tl, frame)}
        </FXRoot>);
    });
  };
  (window as any).seek(0);
}
