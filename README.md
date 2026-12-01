# 裁版 · 小众卡牌说明书印次术语兼容

椒茴纸品实验小组为一份虚构原创卡牌小册保留两次印稿。返厂说明曾把不同印次里相同字样当同义词，也会把旧印次页码抄到新版插页。裁版把术语关联建议、实际版次释义、印次页码和可签印刷插页联在同一案件里。

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://127.0.0.1:18632/health
```

网关 18632，API 19632，数据库 18132。参数见 `GET /openapi.json`，向 `POST /auth/login` 登录获取 Bearer token。管理员 `admin/admin-wangxu-demo` 登母版术语与印批、签插页。编辑 `operator/operator-wangxu-demo` 登差异案、核意义和实际印页。只读 `viewer/viewer-wangxu-demo` 核版次证据。

1. 10:20 确认返厂印批 `RUN-F02` 属 `FENNEL-R2`，参考旧版 `FENNEL-R1`。
2. 启动替词案 `LOCK` 换 `LATCH`。Apriori 从旧版六个合成段落中学习共现，辨出 `BRIDGE` 与 `STONE` 等复核线索。
3. worker 查新版真正受影响的第 4、5 页，给出同名变化：旧版 LOCK 为整轮认领，新版 LOCK 是本回合锁定。
4. 编辑逐一确认两种意思及新插页写法。如果把两版填写成同义，系统拒绝签发。
5. 11:10 扫描实际印页编号 `PRINT-A`、`PRINT-B`。填互换页码或缺一页都会阻断。
6. 主管签发 `INSERT-F02`，指明目标旧词、替换词、两版差异和当前印批可核对的印页证据。此后插页清单冻结。

Apriori 采用支持度至少 25% 且出现不少于两次、置信度至少 .50 的旧版关联规则，候选最多三项组合。关联项提供影响线索，实际页码和同名异义以两版已登记术语和实印凭证核对。内置稿件仅含合成词语及编号。

## 旧稿段落录错后的撤回与补录

旧版（证据版）段落由管理员维护：`POST /editions/{code}/paragraphs` 补录段落，`DELETE /editions/{code}/paragraphs/{ref}` 撤回录错段落（另兼容 `POST .../paragraphs/{ref}/retract|withdraw`）。每次增删都会在同一事务内通知所有引用该版的未结案件（`state` 非 `issued`，含以该版为证据版或印批输出版的案件）：

- 旧共现线索 `mined_rules` 立即删除，案件计算态置 `pending`（待算），`clue_generation` 加一，并投递携带该代次的 `mine_word_associations` 任务。
- 撤回的段落即使不含待替词（`old_word`）也照样重跑 Apriori：篮子数、支持度下限与置信度全部按当前段落重判，线索可能入选、落选或变化。
- 证据版有效段落不足四段时，案件置 `insufficient_sample`（样本不足）且不投递任务；补录回到四段及以上后自动重新投递并算到 `updated`（已更新）。
- 连续改稿用代次栅栏：worker 落库前校验任务载荷里的 `generation` 仍等于案件当前代次；旧任务晚完成时只返回 `superseded`，不会把过期线索挂回。
- 重算只对 `affected_passages`、`sense_conflicts` 做幂等 upsert，已核对实印页的 `proof_ticket/checked_page/checked_by` 与已确认词义的 `explicit_wording/verified_by` 一律保留；案件工作流状态停在 `review`，核对接口在重算期间照常可用。已签发（`issued`）的插页冻结，不参与失效重算。
- `GET /errata/{code}` 的 `clue_status`（同 `calc_status`/`compute_status`/`status`，并见 `computation.status`）区分 `pending`、`failed`、`insufficient_sample`、`updated` 四态，`computation` 还带代次、当前任务、错误与段落计数。计算失败时 worker 把案件置 `failed` 并记录 `clue_error`；操作员或管理员可 `POST /errata/{code}/recalculate`（兼容 `/recalc`、`/retry`、`/recompute`）重新投递，失败后即可重试。

新表列与约束由 `backend/migrations/040_case_recompute.sql` 在服务启动时自动迁移。

五服务是 Python 3.11/FastAPI、PostgreSQL、Redis、worker、Nginx。业务在 `backend/domain`，约束在 `backend/migrations`，种子在 `backend/scripts/seed_demo.py`。角色见 `001_core.sql` 及路由依赖，印次处理态见 `020_erratum_comparisons.sql`、`erratum_cases.py`、`printing_release.py`，改稿重算见 `040_case_recompute.sql` 与 `domain/recompute.py`。本地安装依赖并配置存储和 JWT 后从 `backend` 运行 `uvicorn main:app` 及 `python -m core.queue_worker`。许可见 [LICENSE](LICENSE)。
