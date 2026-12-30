-- 招聘岗位归一化表（MySQL 8 / utf8mb4）
-- job_id 用 "来源-原生ID" 作主键，天然幂等；来源不同不会撞。

CREATE TABLE IF NOT EXISTS jobs (
  job_id         VARCHAR(80)  NOT NULL COMMENT '主键：source-原生ID（如 site_a-1001）',
  source         VARCHAR(16)  NOT NULL COMMENT '数据来源：site_a / site_b',
  job_name       VARCHAR(255) NOT NULL COMMENT '岗位名',
  salary         VARCHAR(128) DEFAULT NULL COMMENT '薪资（原文，如 1-1.5万/月）',
  responsibility TEXT         COMMENT '岗位职责/要求',
  company        VARCHAR(255) DEFAULT NULL COMMENT '公司全名',
  province       VARCHAR(32)  DEFAULT NULL COMMENT '省（直辖市=市名）',
  detail_url     VARCHAR(512) NOT NULL COMMENT '详情链接',
  crawl_time     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '采集时间',
  updated_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (job_id),
  KEY idx_source (source),
  KEY idx_province (province),
  KEY idx_company (company),
  KEY idx_detail_url (detail_url(191))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='招聘岗位归一化表';
