# mas-router-method

给一条爆款视频 + 一个品牌，产出一条"拍摄师拿到就能拍"的 **Recipe**。

这是一个原生 Agent 产品：把参考视频拆解成结构（钩子、分镜、口播、音频、排除项），
再按品牌重新贴皮。发一条 TikTok 链接到飞书群，机器人跑完返回一张可拍的卡片。

## 这个项目做什么

产品逻辑只有四步：**参考视频 → 拆解成结构 → 换品牌皮 → 可拍**。
"可拍"的意思是：一个拍摄师拿着输出，不需要再问任何问题就能开机。

同一个底座上跑着两条产品线，都在飞书群里用：

- **Recipe 助手** —— 群里发一条 TikTok 链接，机器人先回"收到"，几分钟后发回一张
  结构化卡片（标题、钩子、分镜、成本）加全文，草稿同时落库供运营审阅。
- **Main 顾问** —— @Main 提一个数据产品或 Agent 方法问题，它按固定契约回答：
  【结论】【定位】【下一步】【证据】，每句话都能溯源到仓库里的文档。

## 效果示例

下面是一条真实运行的产物（2026-11-07，真实公开 TikTok 视频，证据存档
`work/evidence/E-019-recipe-happy-path-live.md`）：

> **Recipe：3-step morning routine — problem-agitation hook（CeraVe 参考，Halcyon 品牌版）**
>
> **钩子（3 秒，problem-agitation）**：If your morning routine needs a to-do list, it's too long.
>
> 5 个分镜，每个带口播稿与拍摄画面说明；
> 音频方向：TikTok 商业曲库的低音量器乐垫 [platform-library]；
> 溯源：参考 `ref_d9c9…`，抽象距离 0.40（借结构、不搬表层）；
> 自检：品牌声音匹配 0.85，钩子力度 0.8，无未证实声明。

Main 顾问的回答则是另一种形态——每条都带四段固定结构：
【结论】直接回答 → 【定位】出处文件与章节 → 【下一步】可执行动作 → 【边界】它不能替你做什么。

## 系统怎么运转

```mermaid
flowchart LR
    U["用户（飞书群）"] -->|"发链接 / @提问"| GW["飞书网关<br/>签名验证 · 去重 · 排队"]
    GW -->|"含 TikTok 链接"| RA["Recipe Agent<br/>拆视频 → 生成结构"]
    GW -->|"纯文字问题"| MA["Main 顾问<br/>能力图谱检索"]
    RA --> V["视频分析服务<br/>(VOD)"]
    RA --> S[(存储<br/>SQLite)]
    MA --> K["知识库<br/>(仓库文档)"]
    RA -->|卡片+全文| U
    MA -->|结论·定位·下一步·证据| U
    RA -.-> EV["评测集<br/>14 案例 + 判卷器"]
    MA -.-> EV2["评测集<br/>150 案例"]
```

两个 agent 共用一个底座（`packages/core` 的单循环运行时）：预算控制、步骤记录、
工具调用这些"Agent 产品必须做对的事"只写一遍，两条产品线共用。工具对接的是
接口而不是具体实现，所以评测时可以换成假仓库，工具契约完全不变——这就是行为
可以被测试的原因。

## 现在能用到什么程度

- ✅ **已可用**：飞书双通道（长连接 + webhook）、Main 顾问、Recipe 全链路
  （含真实视频的一次端到端实跑）、评测基线（14/14 通过，判分维度全覆盖，零护栏失败）
- 🔨 **进行中**：Recipe 的真实群验收——链路每一跳都已验证，只差真人在飞书群里
  发一条 TikTok 链接走完最后一环
- 📋 **规划中**：运营工作台界面（审核队列、运行检查、品牌护栏编辑）

## 快速开始

```bash
pnpm install
cp .env.example .env    # 至少填 ANTHROPIC_API_KEY
pnpm --filter @mas/bot-gateway dev
```

单元测试与类型检查不需要模型 key；评测跑真模型、花钱，是单独的命令。
完整的环境变量说明与本地网关配置见 `docs/evals/recipe-quality.md`。

## 想深入了解

- [方法网站](docs/site/index.html) —— 六阶段方法、架构图鉴、提示词库（32 页）
- [产品论点](docs/product/thesis.md) —— 这个产品赌的是什么
- [评测设计](docs/evals/recipe-quality.md) —— "好 Recipe" 的判据，含真模型运行配方
- [术语表](GLOSSARY.md) —— 领域词汇在这里统一定义
- [CLAUDE.md](CLAUDE.md) —— 架构约束与命令参考（面向贡献者）
