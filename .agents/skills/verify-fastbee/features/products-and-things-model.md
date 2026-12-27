# 产品、分类与物模型

定义"设备是什么"的元数据域：产品（14 接口）、产品分类（5）、物模型（14）、物模型模板（12）。物模型是上下行驱动的语义来源（identifier 在这里定义）。

## Sub-features

- 产品：`GET /iot/product/list`、`GET /iot/product/{productId}`、`POST/PUT /iot/product`、`DELETE /iot/product/{productIds}`；产品 `status=2` 为已发布（只有已发布产品的设备能接 MQTT）。
- 分类：`/iot/category/*`（list、shortlist、CRUD、export）。
- 物模型：`GET /iot/model/list`（按产品查）、`GET /iot/model/cache/{productId}`（读缓存）、`POST /iot/model`、`POST /iot/model/import`、`POST /iot/model/importData`、`POST /iot/model/synchron`（同步到设备）、`POST /iot/model/temp`。
- 物模型模板：`/iot/template/*` 12 个接口（list、getPoints、importData、export、CRUD）——模板是跨产品复用的模型片段。

## How to get to it (user POV)

前端"产品管理"：建产品 → 定义物模型（属性/功能/事件，每条有 identifier、类型、读写性）→ 发布产品 → 设备才能按模型上报。"物模型模板"页管理可复用模板。

## Driving it with HTTP + DB

```bash
tok=<token>
curl -s "http://localhost:8093/iot/product/list?pageNum=1&pageSize=5" -H "Authorization: Bearer $tok"
curl -s "http://localhost:8093/iot/model/list?pageNum=1&pageSize=10&productId=<pid>" -H "Authorization: Bearer $tok"
curl -s "http://localhost:8093/iot/model/cache/<pid>" -H "Authorization: Bearer $tok"
```

种子里取现成对象即可：已发布产品 + 它的 `temperature`/`humidity` 属性（telemetry feature 就用它们上报）。新建物模型的证据：`POST /iot/model` 后 `iot_things_model`（或同名表，用 `SHOW TABLES LIKE '%model%'` 确认表名）新增行 + `GET /iot/model/cache/{productId}` 缓存变化。

## Gotchas

- 上报驱动的 payload 里 `id` 必须是该产品物模型里真实存在的 identifier；不存在的 id 走"未知模型"分支（见 telemetry feature）。
- 物模型有 Redis 缓存：改模型后看 `cache` 接口而不是只看 DB 行。
- `synchron`（同步）会把模型刷到设备维度，动种子数据前先想清楚要不要在干净房做。
- 模板 `importData`/产品 `export` 涉及 Excel/文件，走 multipart；`edge` 层的静态文件夹具在标准 `.run/candidate-upload` 下（upload_fixtures.py 生成），干净房用自己的 upload 目录时这些路径不存在是预期。
