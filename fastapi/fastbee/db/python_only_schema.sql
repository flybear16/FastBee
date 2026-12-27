-- Python-only 增量表(fastbee-app 调用、Java 上游无此域)。
-- 种子快照(snapshots/seed.sql.gz)不含这些表;新建/恢复库后执行本文件:
--   docker exec -i fastbee-mysql mysql -uroot -pfastbee <库名> < fastbee/db/python_only_schema.sql
-- 幂等(IF NOT EXISTS),可重复执行。

CREATE TABLE IF NOT EXISTS iot_firmware (
  firmware_id bigint NOT NULL AUTO_INCREMENT COMMENT '固件ID',
  firmware_name varchar(64) NOT NULL COMMENT '固件名称',
  product_id bigint NULL COMMENT '产品ID',
  product_name varchar(64) NULL COMMENT '产品名称',
  version double NOT NULL DEFAULT 1.0 COMMENT '固件版本',
  file_path varchar(255) NULL COMMENT '固件文件路径',
  tenant_id bigint NULL COMMENT '租户ID',
  tenant_name varchar(30) NULL COMMENT '租户名称',
  del_flag char(1) DEFAULT '0' COMMENT '删除标志(0代表存在 2代表删除)',
  create_by varchar(64) NULL COMMENT '创建者',
  create_time datetime NULL COMMENT '创建时间',
  update_by varchar(64) NULL COMMENT '更新者',
  update_time datetime NULL COMMENT '更新时间',
  remark varchar(500) NULL COMMENT '备注',
  PRIMARY KEY (firmware_id),
  KEY idx_firmware_product (product_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='固件表';

CREATE TABLE IF NOT EXISTS iot_alert_log (
  alert_log_id bigint NOT NULL AUTO_INCREMENT COMMENT '告警日志ID',
  alert_name varchar(64) NULL COMMENT '告警名称',
  alert_level tinyint NULL COMMENT '告警级别(1提醒通知 2轻微问题 3严重警告)',
  device_id bigint NULL COMMENT '设备ID',
  device_name varchar(64) NULL COMMENT '设备名称',
  serial_number varchar(64) NULL COMMENT '设备编号',
  alert_time datetime NULL COMMENT '告警时间',
  content varchar(500) NULL COMMENT '告警内容',
  process_status tinyint NULL COMMENT '处理状态(1不需要处理 2未处理 3已处理)',
  process_result varchar(255) NULL COMMENT '处理结果',
  process_time datetime NULL COMMENT '处理时间',
  process_msg varchar(255) NULL COMMENT '处理内容',
  tenant_id bigint NULL COMMENT '租户ID',
  tenant_name varchar(30) NULL COMMENT '租户名称',
  del_flag char(1) DEFAULT '0' COMMENT '删除标志(0代表存在 2代表删除)',
  create_by varchar(64) NULL COMMENT '创建者',
  create_time datetime NULL COMMENT '创建时间',
  update_by varchar(64) NULL COMMENT '更新者',
  update_time datetime NULL COMMENT '更新时间',
  remark varchar(500) NULL COMMENT '备注',
  PRIMARY KEY (alert_log_id),
  KEY idx_alert_serial (serial_number)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='设备告警日志表';

CREATE TABLE IF NOT EXISTS iot_alert_rule (
  alert_rule_id bigint NOT NULL AUTO_INCREMENT COMMENT '告警规则ID',
  alert_name varchar(64) NOT NULL COMMENT '告警名称',
  alert_level tinyint NOT NULL DEFAULT 1 COMMENT '告警级别(1提醒通知 2轻微问题 3严重警告)',
  product_id bigint NOT NULL COMMENT '产品ID',
  product_name varchar(64) NULL COMMENT '产品名称',
  identifier varchar(64) NOT NULL COMMENT '物模型标识符',
  operator varchar(4) NOT NULL COMMENT '比较符(> < >= <= ==)',
  threshold_value varchar(64) NOT NULL COMMENT '阈值',
  silence_seconds int NOT NULL DEFAULT 3600 COMMENT '静默期秒(期内同设备同规则只记一条)',
  content varchar(255) NULL COMMENT '告警内容模板({value}为上报值)',
  tenant_id bigint NULL COMMENT '租户ID',
  tenant_name varchar(30) NULL COMMENT '租户名称',
  enable tinyint NOT NULL DEFAULT 1 COMMENT '是否启用(1启用 0停用)',
  del_flag char(1) DEFAULT '0' COMMENT '删除标志(0代表存在 2代表删除)',
  create_by varchar(64) NULL COMMENT '创建者',
  create_time datetime NULL COMMENT '创建时间',
  update_by varchar(64) NULL COMMENT '更新者',
  update_time datetime NULL COMMENT '更新时间',
  remark varchar(500) NULL COMMENT '备注',
  PRIMARY KEY (alert_rule_id),
  KEY idx_rule_product (product_id, enable)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='设备告警规则表';
