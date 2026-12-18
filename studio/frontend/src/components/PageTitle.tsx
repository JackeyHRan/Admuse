import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { pageTitleText, shortTitle } from "@/lib/pageTitle";

/* 标签页标题：路由给「页面基础标题」，详情页拿到真实名字（工单视频名/会话名/批次名/样本名）
   再用 usePageTitle 覆盖。覆盖随组件卸载撤销，回落到路由标题。 */
const SetDetail = createContext<(t: string | null) => void>(() => {});

export function PageTitle({ title, children }: { title?: string | null; children: ReactNode }) {
  const [detail, setDetail] = useState<string | null>(null);
  useEffect(() => {
    document.title = pageTitleText(detail || title);
  }, [detail, title]);
  return <SetDetail.Provider value={setDetail}>{children}</SetDetail.Provider>;
}

/** 详情页设置/清除标题覆盖（空值 = 用路由标题） */
export function usePageTitle(title?: string | null) {
  const setDetail = useContext(SetDetail);
  const name = title ? shortTitle(title) : null;
  useEffect(() => {
    setDetail(name);
    return () => setDetail(null);
  }, [name, setDetail]);
}
