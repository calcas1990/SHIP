# SHIP V1.0 · L0 状态机与工具链 CLI 速查表

日常按需黑盒调用（`P` 为 `skills/ship/scripts/ship.py`，`S` 为 `scripts/`），调用前优先 `--help` 确认参数，禁读源码手工模拟。

## 1. 状态账本、可逆性路由、防空转看门狗与 8 槽位交接

```sh
# 查看完整子命令与参数说明
python3 "$P" --help

# 环境探针与初始化（日常须显式传 --tier）
python3 "$P" --root "$RUN_DIR" preflight --out evidence/01-intake.md
python3 "$P" --root "$RUN_DIR" init "项目目标" --mode feature --tier standard --reversibility reversible

# 状态查看与下一阶段提示
python3 "$P" --root "$RUN_DIR" status
python3 "$P" --root "$RUN_DIR" next

# 跨 AI 8 槽位交接包（支持 codex / claude / chatgpt / antigravity）
python3 "$P" --root "$RUN_DIR" handoff --target codex
python3 "$P" --root "$RUN_DIR" handoff --target antigravity

# 防空转看门狗（连续 2 次同错指纹退出码为 2）
python3 "$P" --root "$RUN_DIR" watchdog build --log /tmp/build.log
python3 "$P" --root "$RUN_DIR" watchdog build --reset --reason "改用 /tmp 最小复现定位根因"

# 阶段结项、勘误刷新哈希与级联重开
python3 "$P" --root "$RUN_DIR" done intake evidence/01-intake.md "完成环境探针与边界核定" --model "主力模型" --effort M
python3 "$P" --root "$RUN_DIR" rehash scope --reason "修正表格排版空白，MUST条目未变"
python3 "$P" --root "$RUN_DIR" reopen scope "新增 MUST-03 离线导入要求"
```

## 2. 配套 L0 专职工具与 `18-learn` 进化门禁

```sh
python3 "$S/ship_log_trim.py" --help
python3 "$S/ship_secrets_scan.py" --help
python3 "$S/ship_dmg_verify.py" --help
python3 "$S/ship_learn_gate.py" --help
python3 "$S/verify_install.py" --help
```
