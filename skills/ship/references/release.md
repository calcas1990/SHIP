# 构建封装、成品体检与干净交付约束（SHIP V1.0）

1. **渠道与隔离构建基线（`14-package`）**：
   - 先明确允许交付渠道（纯源码、CLI 二进制、Web/容器包或桌面原生安装包），记录基线提交、未提交差异、工具链版本、依赖锁、版本号、目标架构与权限声明。
   - 构建缓存与中间归档一律指向 `/tmp` 隔离路径，严禁污染工作区或覆盖既有正式包。非目标平台环境仅执行当前宿主可验证项，严禁虚报跨平台真机验收。

2. **全字节路径脱敏与可选平台领域包体检（`14-package` / `15-seal`）**：
   - Release 编译须启用路径前缀映射（如 `-ffile-prefix-map` / `-fdebug-prefix-map` / `--remap-path-prefix`），确保成品二进制与资源 **0 处宿主机用户主目录绝对路径（`$HOME`）残留**。
   - 打包与校验全程严禁篡改宿主机桌面或文件管理器用户偏好，临时挂载或解压核验后零残留。
   - **可选平台领域包与 `ship_dmg_verify.py` 黑盒调用**：非桌面安装包或非对应系统环境时，`ship_dmg_verify.py` 自动优雅跳过（`exit_code=0`），绝不强耦合通用内核；当交付物属于 macOS 原生应用/镜像时，按需加载领域包 `../../../domain-packs/macos-swift/README.md` 并以 `--help` 黑盒调用体检器：
```sh
python3 scripts/ship_dmg_verify.py --help
python3 scripts/ship_dmg_verify.py "$ARTIFACT" --sha256sums "$SUMS_FILE"
```

3. **封板双摘要与防回退核对（`15-seal`）**：
   - 封板清单须写明：源码提交 SHA、交付成品与主可执行文件双 SHA-256、隔离测试矩阵与成品体检结果、签名/校验状态、视觉与特性防回退锁死项（铁律 04）、已知限制及上一可用回退版本。变动任一源文件或重制产物均须重走受影响验证。

4. **交付三分离、快照双扫与技能/领域包静态安检（`16-publish` 及外部引入前）**：
   - 源码推送、安装包上传、公开 Release 各自独立核验授权；远端默认 Private，严禁盲目 `git add .`、`git push --force` 或默认附带二进制安装包。
   - 对外或开源导出必须在 `/tmp` 生成**单向白名单快照**：剥离本地私有配置（`local-profile.json`）、`.ship/` 运行账本、内部调度记录及未核权第三方字体/媒体。
   - **黑盒调用 `ship_secrets_scan.py`（双扫 + fail-closed 门禁 + 技能安检）**：
     - 日常单文件预检缺 `gitleaks` 时明确告警放行；`--mode publish`（`16-publish`）强制要求本机安装 `gitleaks` 执行 `gitleaks git` + `gitleaks detect --no-git` 双扫叠加主目录路径/Token/私有订阅正则兜底（缺 `gitleaks` 强制 fail-closed 阻断）。
     - 引入第三方外部 Skill 或合入领域扩展包前，先跑 `--audit-skill <dir>` 拦截远程管道执行、凭据越权读取与提示词注入：
```sh
python3 scripts/ship_secrets_scan.py --help
python3 scripts/ship_secrets_scan.py --file "$EVIDENCE_FILE"
python3 scripts/ship_secrets_scan.py --export-snapshot /tmp/ship-oss-snap --workspace "$REPO_ROOT" --mode publish
python3 scripts/ship_secrets_scan.py --audit-skill "$EXTERNAL_SKILL_OR_PACK_DIR"
```

5. **安全收尾清理（`17-clean`）**：
   - 清理前先列出绝对路径、体积与生成依据；仅允许清理本轮在 `/tmp` 自产的临时构建/快照/日志目录，防符号链接越界与挂载点误删。正式产物、审计证据、源码与未跟踪用户文件一律保留，清理后复核状态与 `SHA256SUMS`。
