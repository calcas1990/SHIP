# SHIP V1.0 可选领域扩展包 · `macos-swift`（Apple 原生桌面工程）

本领域包与 [SHIP 通用内核](../../skills/ship/SKILL.md) 完全解耦：**仅当目标业务工程为 macOS（Swift / SwiftUI / AppKit / 内嵌原生扩展）项目时，按当前所处阶段按需读取对应小节**；Web、后端、跨平台脚本与非 Apple 平台工程无需加载。

## 1. 按阶段挂载速查

| 阶段 | 需加载的领域约束小节 | 配套确定性工具 |
|---|---|---|
| `06-ux` / `11-polish` | 第 2 节：UI 三段门禁、Apple 技能硬联动与 Liquid Glass 降级规范 | `personal-design-taste` + `ui-refinement` + `apple-design` + `macos-craft-auditor`（涉玻璃再加 `apple-liquid-glass`） |
| `07-architecture` / `10-debug` | 第 3 节：高危底层系统边界 `/tmp` 离线探针清单 | `ship-builder` `/tmp` 独立 PoC 沙箱 |
| `09-build` / `14-package` / `15-seal` | 第 4 节：纯 `arm64` 零硬链构建与无损 DMG 交付要点 | `python3 ../../scripts/ship_dmg_verify.py --help` |

## 2. Apple 原生 UI 三段门禁、技能硬联动与 Liquid Glass 降级规范（`06-ux` / `09-build` / `11-polish`）

0. **UI 三段门禁与本机技能硬联动（同步 `skills/ship/references/ui-gate.md`）**：
   - ① `09-build` 先用原生极简占位界面跑通核心逻辑与数据流，核心未通前冻结样式美化；
   - ② 进 UI 前必读 `personal-design-taste` 输出 **1 页视觉定调卡**，等用户拍板后再改界面；
   - ③ `11-polish` 必调 `personal-design-taste` + `ui-refinement`，并叠加 `apple-design` + `macos-craft-auditor`（涉及 Liquid Glass / 透明折射层时再叠加 `apple-liquid-glass`）；本机未安装上述可选外部技能时按 `ui-gate.md` 内置三段门禁与自检清单执行；
   - ④ 真机/运行态必查：明暗主题切换一致、最小窗口无截断重叠、空态/加载态/报错态完整、严禁原始 JSON 或机器日志裸露到界面；**最终视觉验收权归用户，AI 不得单方面宣称视觉通过**。

1. **高留白与静默健康（Silent Healthy）基调**：界面优先服务内容焦点，正常运行时状态克制不打扰；严禁堆砌伪玻璃颗粒噪点、高饱和霓虹渐变或无功能意义的发光装饰。
2. **原生材质 API 与三档降级状态机**：仅调用系统原生材质接口（SwiftUI / AppKit 原生 Glass 与 Material），严禁手写低性能离屏模糊滤镜，并强制提供三档可切换材质策略：
   - **`liquid`（动态折射档）**：在系统支持且硬件帧率充裕的顶层导航/悬浮工具栏启用原生动态玻璃折射；
   - **`frosted`（静态毛玻璃档）**：次级面板、高密度侧边栏或低功耗场景降级为轻量静态系统模糊材质；
   - **`solid`（纯色不透明档）**：高负载渲染或用户开启无障碍降级时切换为高对比度不透明语义背景色，消除合成开销。
3. **无障碍偏好硬联动**：完整响应系统「降低透明度（Reduce Transparency，自动切 `solid`）」与「减弱动态效果（Reduce Motion，禁用弹簧位移与大尺度缩放，改用短时透明度过渡）」。
4. **渲染性能与像素纯净禁区**：
   - 严禁在长滚动列表或高频刷新网格内逐单元格实例化实时玻璃折射层；
   - 严禁将半透明折射层遮挡在活跃视频、相机预览或色彩校对画布像素上方（保障 Level 0 像素纯净度）；
   - 严禁在持续 3D 旋转或透视变换节点上直接叠加实时玻璃材质。

## 3. 高危底层系统边界 `/tmp` 离线探针清单（`07-architecture` / `10-debug`）

凡命中以下高危假设，必须在投入 UI 与品牌精修前，先于 `/tmp` 独立目录编写最小可运行 PoC 探针验证闭环：

1. **特权辅助服务与 XPC / IPC 通信**：验证 `SMAppService` 或后台守护进程的握手鉴权、版本对齐与异常断连自愈；**绝不在系统提权或隐私授权弹窗完成前抢先发起后台联网请求**。
2. **系统网络 / 代理隧道回退护栏**：验证空配置、异常退出或信号中断时的系统网络/DNS 自愈回退，以及跨线程全局锁偏序（严防死锁或导致宿主机断网）。
3. **TCC 隐私权限与签名哈希（CDHash）稳定性**：实测开发重编与正式签名策略对录屏、辅助功能、文件系统等 TCC 权限持久性的影响，并设计权限被拒或失效时的无崩溃恢复引导。
4. **菜单栏（`NSStatusItem`）与全局热键边界**：实测刘海屏与小分辨率屏幕下的菜单栏安全宽度上限及折叠兜底；全局快捷键须具备冲突检测与防抢占状态机，后台闲置时按需挂起事件监听（目标闲置 `0.0% CPU`）。
5. **云盘同步目录存储安全**：当工作数据可能位于 iCloud Drive 等云同步目录时，**严禁多端并发直写 SQLite WAL 数据库**（应采用原子文件包替换，或将活跃数据库置于本地专用沙箱目录并做增量文件导出）。

## 4. 纯 `arm64` 构建与无损 DMG 交付要点（`09-build` / `14-package` / `15-seal`）

1. **纯目标架构与零本地包管理器硬链**：
   - `.app` 包内全部 Mach-O 二进制（主可执行文件、`appex` 扩展、内嵌 CLI、`dylib` / `sidecar`）须 100% 纯 `arm64`（或显式指定的目标架构）；
   - 通过 `/usr/bin/otool -L` 与 `-l` 核验 **0 处 `/opt/homebrew` 或 `/usr/local` 动态库依赖与 `LC_RPATH` 硬链**；高版本新增系统框架（如新版媒体捕获或玻璃组件）按最低部署系统目标配置弱链接（Weak Linking）。
2. **`/tmp` 隔离构建与全字节路径脱敏**：
   - `-derivedDataPath`、临时 Archive 与导出目录一律指向 `/tmp` 独立前缀目录，零触碰宿主机 `/Applications/*.app` 与真实 `Library/Application Support/` 用户数据；
   - Release 编译开启路径前缀映射（C/ObjC `-ffile-prefix-map` / `-fdebug-prefix-map`，Swift `-file-prefix-map`），确保成品二进制与包内资源 **0 处宿主机用户主目录绝对路径残留**。
3. **无损 DMG 访达红线与黑盒体检闭环**：
   - **制作与校验 `.dmg` 全程严禁修改或删除宿主机 `com.apple.finder` 下的 `ShowPathbar` 与 `ShowStatusBar` 偏好设置**；须在双栏开启状态下保证窗口背景与图标零裁切，只读挂载校验后立即卸载并确认 `/Volumes` 零挂载点残留；
   - 封板前黑盒调用 [ship_dmg_verify.py](../../scripts/ship_dmg_verify.py) 完成全自动只读体检（未经当次外发授权严禁调用 `notarytool` 上传公证）：
```sh
python3 scripts/ship_dmg_verify.py --help
python3 scripts/ship_dmg_verify.py --save-finder-baseline /tmp/ship-finder-pre.json
python3 scripts/ship_dmg_verify.py "$DMG_OR_APP" --arch arm64 --finder-baseline /tmp/ship-finder-pre.json --sha256sums "$SUMS_FILE"
```
