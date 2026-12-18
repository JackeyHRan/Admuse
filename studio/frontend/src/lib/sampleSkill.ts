export type SampleSkill = { name: string; description: string; owner: string };

export function validSkillName(name: string): boolean {
  return /^[\p{L}\p{N}][\p{L}\p{N}-]*$/u.test(name) && name === name.toLowerCase();
}

export function organizeSampleSkillPrompt(job: string, name: string): string {
  return `@工单:${job}\n整理该视频的创作方案 skill，${name ? `名称为 ${JSON.stringify(name)}` : "名称由 AI 根据视频风格自行安排"}。\n\n`
    + `请结合当前会话的创作过程，以及 @工单:${job} 的最终画布和素材，把实际采用的结构、镜头节奏、视觉规则、声音策略、提示词和制作步骤提炼成可以制作新视频的方案，不只是复述本片。样本可能仍在收录，直接读取来源工单即可，不必等待或再次搬运素材。区分固定风格与可替换内容，写清输入要求、限制、素材依赖和从写画布到交付的操作。缺少依据的步骤不要编造。\n`
    + `将完整 SKILL.md 及必要的配套文档保存到当前登录用户自己的技能目录 .muse/skills-user/.users/<登录名>/<skill名称>/。目录归属只取自本轮可信执行身份与系统授予的本人可写技能目录，不要根据机器用户名、仓库路径、会话创建者或 RPC 账号推断登录名；无法确认时说明原因，不猜写到别人的目录。不得修改团队或生产技能，不覆盖同名已有技能。名称与直接父目录及 YAML name 一致，使用小写字母、中文、数字或连字符。名称未指定时请自主起名，无需追问。\n`
    + `SKILL.md 的 YAML frontmatter 必须同时有 name、description、source_sample: ${job}、strategy、schema、template；不仅保存正文，还要让此方案能在新对话页面被搜索、选择并填写需求。strategy 是展示配置，填写中文 label、一句 tagline、现有图标名（不确定用 film）及数字 sort（默认 100），不得填写 strategy.id，也不要靠 kind 字段改变归属。schema 是输入字段列表，至少包含 key: topic、label: 视频内容、type: textarea、required: true 的必填项；按方案实际需要添加少量可选字段，不强加与视频无关的商品或人物输入。字段 key 使用小写英文、数字和下划线，类型使用 text、textarea、select、checkbox、sample 或 persona。\n`
    + `template 用 YAML 块文本（template: |），明确“使用 <最终skill名称> skill，制作一个独立新视频”，并用双大括号 {{topic}} 引用视频内容；其他输入也用 {{字段key}}，不要用单大括号、未定义字段或写死本片内容。以后使用方案卡片时沿用“填写字段 → 同步到输入框 → 由用户发送”，不自动生成视频。正文与模板均说明：以后使用本方案时应创建独立的新视频工单，不改写参考样本。保留固定风格，内容和素材以新需求为准，不得把本次工单的绝对素材路径当作通用输入。\n`
    + `保存后重新读取实际文件，核对名称、个人归属、来源标记、非空正文、strategy 展示配置、schema 必填输入以及 template 占位符与字段一致；用一条示例需求核对模板能填出新视频需求文字，不生成视频。能使用现有技能读取接口时核对该配置可被识别，不启动服务或绕过鉴权；未完成在线列表验证时明确说明，不把文件存在当成页面已可搜索。\n`
    + `本次只整理并保存 skill，不生成新视频、不重渲样本、不进行部署或重启。保存成功后告诉我实际 skill 名称及位置，并说明卡片配置是否已核对；保存或配置验证失败则说明原因，不声称已完整完成。`;
}

export function sampleSkillVideoPrompt(name: string): string {
  return `使用 ${name} skill，制作一个视频，视频内容为：`;
}

export function sampleSkillVideoName(text: string): string | null {
  const name = /^使用 (\S+) skill，制作一个视频，视频内容为：/.exec(text)?.[1];
  return name && validSkillName(name) ? name : null;
}
