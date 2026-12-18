/* 外观主题：跟随系统 / 浅色 / 深色。三段图标小控件，放在账号行右侧，不额外占一行。 */
import { Icon } from "@/components/ui";
import { THEME_OPTIONS, setThemeMode, useTheme } from "@/lib/theme";

export default function ThemeSwitch() {
  const { mode } = useTheme();
  return (
    <div role="radiogroup" aria-label="外观主题"
      className="inline-flex shrink-0 items-center gap-0.5 rounded-full bg-card/80 p-0.5 ring-1 ring-line">
      {THEME_OPTIONS.map((opt) => {
        const on = opt.mode === mode;
        return (
          <button
            key={opt.mode}
            type="button"
            role="radio"
            aria-checked={on}
            title={`外观：${opt.label}`}
            aria-label={opt.label}
            onClick={() => setThemeMode(opt.mode)}
            className={`flex h-7 w-7 items-center justify-center rounded-full transition ${
              on ? "bg-acc text-white shadow-xs" : "text-ink4 hover:text-ink2"
            }`}>
            <Icon name={opt.icon} size={14} />
          </button>
        );
      })}
    </div>
  );
}
