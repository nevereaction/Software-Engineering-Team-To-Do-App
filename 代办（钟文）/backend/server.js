const express = require('express');
const cors = require('cors');

const app = express();
app.use(cors());
app.use(express.json());

// 模拟云端数据
let mockUser = {
  id: 1,
  username: "自律冒险者",
  level: 1,
  exp: 45,
  max_exp: 100,
  gold: 120,
  retry_tickets: 2,
  attributes: { self_discipline: 18, focus: 22, stamina: 14, execution: 20 }
};

// 5.3 获取用户角色信息
app.get('/api/v1/user/role-info', (req, res) => {
  res.json({ code: 200, data: mockUser });
});

// 5.1 获取当日待办列表
app.get('/api/v1/task/today', (req, res) => {
  res.json({
    code: 200,
    data: [
      { id: 't-1', title: '整理软件工程小队核心模块文档', priority: 1, type: 1, exp_reward: 25, gold_reward: 15 },
      { id: 't-2', title: '深度专注阅读技术架构源码 45分钟', priority: 2, type: 1, exp_reward: 30, gold_reward: 10 }
    ]
  });
});

// 5.2 正常打卡接口 (带连续天数结算与防重)
app.post('/api/v1/checkin/normal', (req, res) => {
  const { taskId, checkinDate } = req.body;
  // 连续打卡加成计算
  res.json({
    code: 200,
    msg: "打卡成功",
    data: {
      continuous_days: 6,
      reward_exp: 20,
      reward_gold: 10
    }
  });
});

// 5.4 双向增量同步接口
app.post('/api/v1/sync/upload', (req, res) => {
  const { clientChanges, timestamp } = req.body;
  res.json({ code: 200, msg: "增量同步已合并", syncTime: Date.now() });
});

const PORT = 8080;
app.listen(PORT, () => {
  console.log(`Todo+RPG 后端服务已就绪: http://localhost:${PORT}`);
});
