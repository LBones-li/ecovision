## 变更摘要

**前端体验治理（F-01 ~ F-08 全部完成）**
- F-01：首页重复实现合并（路由统一至 `pages/home.py`）
- F-02：公共 CSS 抽取至 `styles.py`（stat-card / metric-row / 表格 / 侧边栏 class）；`use_container_width` → `width` 迁移（20 处，9 文件），死代码清理
- F-03：动态文本安全转义（`services/safe_text.py`，上传/实时页动态文本接入，`styles` helper 防御加固）
- F-04：移动端适配（`@media (max-width: 768px)` 响应式：卡片堆叠/表格滚动/列换行）
- F-05：识别结果页优化（上传页批量识别概览 + 识别历史）
- F-06：加载骨架屏（`styles.skeleton_screen` 组件，robust 加载 / 摄像头占位）
- F-07：实时识别功能两栏重构 + 页面内置信度阈值调节（与系统设置联动）
- F-08：夜间模式联动（settings toggle → 全局亮度滤镜）

**真实训练评估接入（B-11 ~ B-14）**
- B-11：真实 YOLO 训练（`services/training_service.py` 后台线程 + results.csv 进度）
- B-12：真实 val 评估（`evaluate.py` + `scripts/run_eval.py`，指标/混淆矩阵/每类指标/PR·F1 曲线）
- B-13：鲁棒性真实化（真实图像扰动 + GPU 推理）
- B-14：人脸检测模型文件管理
- 模型缓存：权重指纹失效 + 推理并发锁（`scripts/verify_cache_concurrency.py` 验证）

**测试与文档**
- 新增 `tests/test_i18n_consistency.py`（T-07 i18n 一致性）；任务台账同步至 `开发文档/开发任务顺序列表.md`

## 验证

在 Conda `waste-yolo-gpu`（Python 3.12 + torch 2.5.1+cu121，RTX 4060）执行：
- 全量 unittest：138 项通过
- 全部页面 AppTest 渲染无异常
- 真实 GPU 推理冒烟：`cuda:0`，val 集 3157 张可用
- 模型缓存并发验证脚本通过；`use_container_width` 迁移后 grep 0 残留

## 未覆盖边界

- GPU 下持续 60 秒真实摄像头长时稳定、文件型 SQLite 高并发压测。
- 训练/评估完整周期。
- 移动端/骨架屏最终视觉（需浏览器 DevTools 模拟手机视口人工抽查）。
