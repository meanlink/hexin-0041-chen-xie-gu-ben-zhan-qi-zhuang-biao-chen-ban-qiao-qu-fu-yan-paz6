# 衬斜 · 古本展期装裱衬板翘曲复验

合山图书修复室由四名修复人员轮换。展陈彩排只使用空框、复制件和带编号的样板。过去值班员把恒湿记录、换板和签审分别写在柜门、纸表和交接本上。走势缺少同一口径，板角低于限值时容易漏看相邻边高差，换板后也可能混用第一次数据。本项目记录样板读数、估算四角、留存空框试装以及换板签审。演示阈值仅用于合成场景。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:18470/health
curl -fsS http://127.0.0.1:18470/openapi.json
```

网关、FastAPI 和 PostgreSQL 绑定本机的 18470、19470 和 17970。Worker 后台拟合，Redis 保存健康心跳。首次启动迁移表并导入种子，重复运行保留原数据。开发时编辑 `backend/` 后重建。宿主直启要设置 `DATABASE_URL`、`REDIS_URL`、`PROJECT_ID` 与 `JWT_SECRET`，安装后端依赖，分别运行 `uvicorn main:app --reload` 和 `python -m core.queue_worker`。Compose 的端口、口令和 seed 开关在环境文件配置。

| 账号 | 密码 | 工作内容 |
|---|---|---|
| admin | `admin-hexin-demo` | 管理衬板和框位、批准换板、验收签审 |
| operator | `operator-hexin-demo` | 录板角、开试装单、排模型、录夹持边实测 |
| viewer | `viewer-hexin-demo` | 查板况、预测和更换历史 |

以 `POST /auth/login` 登录并使用 Bearer 凭证。`backend/domain/` 是业务模块，`backend/migrations/` 保存关系和取值约束，`backend/core/` 管理认证、作业、审计及健康。角色见 `core/access.py` 和迁移 001，挂板状态见 `domain/fits.py` 和迁移 030，试装判据见 `domain/checks.py` 和迁移 040。许可见 LICENSE。

## 空框试装记录

1. 08:50，西展厅用 `GET /frames/FR-W09` 查到 322 × 242 mm 的虚拟框位。BACK-A24 和备用 BACK-B18 各有八份恒湿读数。BACK-C09 边料尺寸过小。
2. 09:00，值班员以 `POST /fits` 填写 `ref`、`frame_code` 和 `board_code` 建试装记录，登记 BACK-A24。
3. 09:05，`POST /fits/{ref}/forecast` 填 `humidity_pct: 55`、`dwell_hours: 18`，通过 `/jobs/{id}` 查异步结果。超出历史范围的请求失败。该板应重点观察夹持边。
4. 09:20，用 `POST /fits/{ref}/dry-fit` 提交相同湿度和时长，以及 NW、NE、SW、SE 对应的 `northwest_mm`、`northeast_mm`、`southwest_mm`、`southeast_mm`。四角分别为 0.68、0.33、0.39、0.42 mm，单角都在 0.70 mm 内，北边高差为 0.35 mm，超过 0.25 mm，试装要求换板。
5. 09:25，管理员以 `POST /fits/{ref}/replace` 申请 `{"board_code":"BACK-B18"}`。第一次试装及实测结论保留。
6. 09:40，值班员再排预测并录备用板新读数 0.31、0.34、0.35、0.39 mm。新板通过空框观察。
7. 10:00，管理员向 `POST /fits/{ref}/sign` 提交本轮 `slot_id`。初版 ID 或操作员签字都会拒绝。交接员从 `GET /fits/{ref}` 复核两次测试。

## 整排换档提案

一排未签空框可以一起换恒湿档。提案受理时锁定各框当前衬板、本轮号与恒湿读数（同一档位可整排共用，也可逐框给出）。四角翘起与相邻两角高差的 95% 单侧上界由后台 worker 异步计算：

1. `POST /regimes`（operator）填写 `ref`（可省略，自动取 `REG-0001`）、`row_code`、`humidity_pct`、`dwell_hours` 与 `frames`（试装 `ref` 列表；也可逐框带读数），受理即冻结快照并排队。返回含 `job`，用 `GET /jobs/{id}` 跟进。
2. `GET /regimes/{ref}` 或 `GET /regimes` 查看裁决：`accepted`（整排启用新预测生成）、`rejected`（某框越限或落在实测范围外，整排留原档）、`revoked`（已有框先签或先换板）、`failed`（计算失败，可用 `POST /regimes/{ref}/retry` 按原快照重试）。
3. 试装接口也能查裁决：`GET /fits/{ref}/regime`（可加 `?proposal=REG-...` 指定提案），返回该框在提案中的四角/四边上界与结果。
4. 预测期间照常试装。同一框若先完成签审或先换板，相关提案撤销；两者同时提交时以先落定者为准。
5. 只有整排达标才写入下一轮预测生成（`fit_boards.forecast_generation`）：各框进入 `awaiting_check`，需按新档位重新空框复验才能签审。旧实测与旧预测按各自生成保留留档，签审回执也记录所用生成，旧实测不能签新档。
6. 计算失败只把提案置为 `failed`，不换档、不增生成；`retry` 复用受理时的读数快照，不重新读板。

典型调用：

```sh
TOKEN=$(curl -fsS -X POST http://127.0.0.1:18470/auth/login -H 'content-type: application/json' \
  -d '{"username":"operator","password":"operator-hexin-demo"}' | jq -r .access_token)
curl -fsS -X POST http://127.0.0.1:18470/regimes -H "authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' \
  -d '{"row_code":"W-ROW-1","humidity_pct":"55","dwell_hours":"18","frames":["FIT-0001","FIT-0002"]}'
curl -fsS http://127.0.0.1:18470/regimes/REG-0001 -H "authorization: Bearer $TOKEN"
curl -fsS "http://127.0.0.1:18470/fits/FIT-0001/regime?proposal=REG-0001" -H "authorization: Bearer $TOKEN"
```

## 拟合口径

以湿度除以 12、小时数加一取对数后除以 0.7 作为二维特征。四个角独立估计，共用平方指数核和 0.04 mm 的观测噪声，以 Cholesky 分解计算后验均值和标准差。输出后验单侧 95% 上界，拟合至少六条读数，覆盖三种湿度和两种停留时长，目标落在已测范围内。模型冻结于本轮并保存输入摘要。空框判定以实际模拟读数计算四角最大值及四条边两端差值，突破限值就换板。同核下的相邻两角高差后验方差为两倍单角方差，其 95% 上界按 `|估计差| + 1.645 × √2 × σ` 计。
