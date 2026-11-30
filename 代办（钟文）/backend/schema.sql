-- ==========================================
-- 养成型代办清单（Todo+Gamification）MySQL 8.0 数据库脚本
-- 依据《软件工程小队文档》规范创建
-- ==========================================

CREATE DATABASE IF NOT EXISTS `todo_gamification` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `todo_gamification`;

-- 1. 用户主表
CREATE TABLE IF NOT EXISTS `user` (
  `id` BIGINT PRIMARY KEY AUTO_INCREMENT,
  `username` VARCHAR(50) NOT NULL COMMENT '用户名',
  `avatar` VARCHAR(255) COMMENT '头像URL',
  `level` INT DEFAULT 1 COMMENT '角色等级',
  `exp` BIGINT DEFAULT 0 COMMENT '总经验值',
  `gold` INT DEFAULT 0 COMMENT '金币',
  `max_exp` BIGINT DEFAULT 100 COMMENT '升级所需经验',
  `retry_tickets` INT DEFAULT 2 COMMENT '本月可用补卡次数',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP,
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB COMMENT='用户主表';

-- 2. 角色四维属性表
CREATE TABLE IF NOT EXISTS `user_attribute` (
  `id` BIGINT PRIMARY KEY AUTO_INCREMENT,
  `user_id` BIGINT NOT NULL COMMENT '用户ID',
  `self_discipline` INT DEFAULT 0 COMMENT '自律值',
  `focus` INT DEFAULT 0 COMMENT '专注值',
  `stamina` INT DEFAULT 0 COMMENT '耐力值',
  `execution` INT DEFAULT 0 COMMENT '执行力',
  UNIQUE KEY `uk_user` (`user_id`),
  FOREIGN KEY (`user_id`) REFERENCES `user`(`id`) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='用户四维属性表';

-- 3. 清单分类表
CREATE TABLE IF NOT EXISTS `task_list` (
  `id` BIGINT PRIMARY KEY AUTO_INCREMENT,
  `user_id` BIGINT NOT NULL,
  `list_name` VARCHAR(100) NOT NULL COMMENT '清单名称',
  `color` VARCHAR(20) DEFAULT '#22c55e',
  `sort` INT DEFAULT 0,
  `is_delete` TINYINT DEFAULT 0,
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB COMMENT='清单分组表';

-- 4. 任务主表
CREATE TABLE IF NOT EXISTS `task` (
  `id` BIGINT PRIMARY KEY AUTO_INCREMENT,
  `user_id` BIGINT NOT NULL,
  `list_id` BIGINT NOT NULL DEFAULT 1,
  `title` VARCHAR(200) NOT NULL,
  `description` TEXT,
  `task_type` TINYINT NOT NULL COMMENT '1普通一次性任务 2周期性习惯任务',
  `priority` TINYINT DEFAULT 3 COMMENT '1重要紧急 2重要不急 3紧急不重 4不急不重',
  `due_date` DATETIME COMMENT '截止时间',
  `is_repeat` TINYINT DEFAULT 0,
  `repeat_rule` VARCHAR(200) COMMENT '重复规则',
  `is_completed` TINYINT DEFAULT 0,
  `complete_time` DATETIME,
  `exp_reward` INT DEFAULT 10 COMMENT '经验奖励',
  `gold_reward` INT DEFAULT 5 COMMENT '金币奖励',
  `attr_boost` JSON COMMENT '四维属性加成',
  `continuous_days` INT DEFAULT 0 COMMENT '当前连续打卡天数',
  `max_continuous_days` INT DEFAULT 0 COMMENT '历史最高连续天数',
  `allow_retry_times` INT DEFAULT 2 COMMENT '每月补卡次数',
  `is_delete` TINYINT DEFAULT 0,
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP,
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX `idx_user_task`(`user_id`, `is_delete`)
) ENGINE=InnoDB COMMENT='任务主表';

-- 5. 习惯打卡记录表
CREATE TABLE IF NOT EXISTS `task_checkin` (
  `id` BIGINT PRIMARY KEY AUTO_INCREMENT,
  `user_id` BIGINT NOT NULL,
  `task_id` BIGINT NOT NULL,
  `checkin_date` DATE NOT NULL COMMENT '打卡日期',
  `checkin_type` TINYINT DEFAULT 1 COMMENT '1正常打卡 2补卡',
  `continuous_days` INT NOT NULL COMMENT '打卡后连续天数',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY `uk_task_date`(`task_id`, `checkin_date`)
) ENGINE=InnoDB COMMENT='打卡记录表';

-- 6. 成就配置与用户成就表
CREATE TABLE IF NOT EXISTS `achievement_cfg` (
  `id` VARCHAR(50) PRIMARY KEY,
  `title` VARCHAR(100) NOT NULL,
  `description` VARCHAR(255) NOT NULL,
  `icon` VARCHAR(50) DEFAULT '🌟',
  `exp_reward` INT DEFAULT 50,
  `gold_reward` INT DEFAULT 20
) ENGINE=InnoDB COMMENT='系统成就配置表';

CREATE TABLE IF NOT EXISTS `user_achievement` (
  `id` BIGINT PRIMARY KEY AUTO_INCREMENT,
  `user_id` BIGINT NOT NULL,
  `achievement_id` VARCHAR(50) NOT NULL,
  `is_claimed` TINYINT DEFAULT 0 COMMENT '0待领 1已领',
  `unlock_time` DATETIME DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY `uk_user_ach`(`user_id`, `achievement_id`)
) ENGINE=InnoDB COMMENT='用户达成成就记录';

-- 种子初始数据
INSERT IGNORE INTO `achievement_cfg` (`id`, `title`, `description`, `icon`, `exp_reward`, `gold_reward`) VALUES
('ach-1', '探险启程', '完成首个冒险待办任务', '🌟', 50, 20),
('ach-2', '持之以恒 · 锋芒初露', '任意习惯连续打卡达到5天', '🔥', 100, 50),
('ach-3', '高效执行官', '单日完成 5 个待办事项', '⚡', 120, 60),
('ach-4', '自律大师', '四维属性中的【自律】达到25点', '🛡️', 150, 80),
('ach-5', '月度传奇', '累计完成30天习惯打卡', '🏆', 300, 150),
('ach-6', '财富初成', '角色金币累计突破 200 枚', '💰', 80, 50);
