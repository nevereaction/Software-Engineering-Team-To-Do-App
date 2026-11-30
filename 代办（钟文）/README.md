# 星之契约 · 3D 潮玩灵宠养成待办系统（Todo + Gamification RPG）

> 一款结合 **时间管理（待办清单 / 四象限 / 习惯连签）** 与 **RPG 3D 灵宠养成进化** 的跨平台软件工程项目。一套前端核心代码同时支持 **Web/PWA 浏览器、Windows/macOS 桌面端（Electron）、Android/iOS 移动端（Capacitor）**。

![3D 萌宠四阶进化预览](tools/preview_grid_v10.png)

---

## 核心亮点

- **4 只自研高精度 3D `.glb` 潮玩灵宠 × 4 阶进化形态（共 16 套独立骨骼模型）**
  - 🐱 **星灵喵** · 🐶 **元气汪** · 🐯 **烈焰虎** · 🐰 **星月兔**
  - 一阶幼生 → 二阶皇冠觉醒 → 三阶羽翼幻化 → 四阶苍穹圣兽（光环 + 羽翼）
  - 独立多骨骼节点（`Body` / `Head` / `Tail` / `WingLeft` / `WingRight` / `Halo`），支持鼠标视线微跟随、360° 拖拽旋转、近景特写与点击跳跃互动。
- **完整时间管理 & 游戏化养成闭环**
  - **待办与四象限**：普通/四象限双视图切换、分组筛选、完成任务触发金币/EXP/四维属性加成与粒子动效。
  - **习惯养成与星轨日历**：每日打卡积累连签天数、月度打卡热力日历、断签补卡券机制。
  - **四维 RPG 属性与成就墙**：自律 / 专注 / 耐力 / 执行力四维成长、Chart.js 雷达图与周度柱状图、成就解锁与奖励领取。
  - **JSON 备份 & 本地持久化**：基于 `localStorage` 实时保存，支持一键导出 JSON，预留 Express + MySQL 8.0 云端同步接口。
- **极致加载性能优化（零阻塞、全离线可用）**
  - 所有前端依赖（Tailwind CSS / Three.js r128 / GLTFLoader / Chart.js / Canvas Confetti）均已本地化至 `src/vendor/`，**不依赖 Google Fonts 或外网 CDN**。
  - 单模型 `.glb` 量化压缩至 ~250–670 KB，采用 **按需懒加载**（首屏仅加载当前选中的 1 只宠物，告别整包加载卡顿），同时兼容 `http://` 与直接双击 `file://` 打开。

---

## 目录结构

```text
代办（钟文）/
├── src/
│   ├── index.html              # 前端核心应用（UI + Three.js GLTF 引擎 + 养成逻辑）
│   ├── vendor/                 # 本地化第三方运行库（离线秒开，无外网 CDN 延迟）
│   │   ├── tailwindcss.js
│   │   ├── three.min.js
│   │   ├── GLTFLoader.js
│   │   ├── chart.umd.min.js
│   │   └── confetti.browser.min.js
│   └── models/                 # 16 套 3D 模型资产（每套含 .glb 与 file:// 懒加载 .glb.js）
├── tools/
│   ├── build_hd_models.py      # Python 3D 萌宠雕塑与 .glb / .glb.js 自动化生成脚本
│   └── preview_grid_v10.png    # 4 宠 × 初阶/满阶 渲染效果总览图
├── electron/
│   └── main.js                 # Electron 桌面端主进程
├── backend/
│   ├── schema.sql              # MySQL 8.0 建表与成就初始种子脚本
│   └── server.js               # Express RESTful API 与增量同步服务端
├── docs/
│   └── PROJECT_INTRO.md        # 全面项目介绍与小组协作开发文档
├── capacitor.config.json       # Capacitor 移动端打包配置
├── package.json                # 依赖与构建脚本
├── .gitignore
└── LICENSE
```

---

## 快速开始

### 1. 零配置秒开体验（推荐开发/演示）
- **方式 A**：直接用现代浏览器（Chrome / Edge / Safari）打开 `src/index.html`（已针对 `file://` 做免跨域按需加载适配）。
- **方式 B**：启动本地静态服务：
  ```bash
  npm start
  # 浏览器访问 http://localhost:3000
  ```

### 2. 电脑桌面端运行与打包（Electron）
```bash
npm install
npm run electron:start      # 本地桌面窗口预览
npm run build:electron      # 打包 Windows (.exe) / macOS (.dmg) 至 dist-electron/
```

### 3. 手机端打包（Capacitor Android / iOS）
```bash
npm install
npx cap add android
npx cap sync
npm run cap:open:android    # 在 Android Studio 中打开并构建 APK
```

### 4. 后端服务与数据库（可选云端联调）
```bash
mysql -u root -p < backend/schema.sql
npm run backend:start       # 启动于 http://localhost:8080
```

---

## 小组协作说明

- 详细功能架构、3D 建模管线、性能优化对比数据及 **Git 分支/分工协作规范**，请参阅：[docs/PROJECT_INTRO.md](docs/PROJECT_INTRO.md)。
- 仓库内单文件均已控制在 **1 MB 以内**，无需 Git LFS 即可直接推送至 GitHub。
