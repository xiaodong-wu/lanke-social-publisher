---
name: lanke-social-publisher
description: 为兰科 CAYAMA / Cayama Hair 从 cayamahair.com/products/ 选品，面向美国消费者撰写英文 Facebook 和 LinkedIn 帖子，每次配当款真人佩戴实拍，以欧美成年男性为主，按授权发布、核验并同步 Google 表格。用于兰科随机或指定产品推广、仅生成草稿、正式发布、历史补登及失败续跑。
---

# 兰科社媒自动发布

每批选择一款设备，分别制作两篇美式英文文案，共用一张含当款真人佩戴实拍的图片。草稿、手动和定时发布都必须满足这项要求，禁止卡通、插画、虚拟试戴或纯产品图替代。用户要求正式发布时，每个平台各发一条，核验后同步登记到指定 Google 表格。仅补登时直接执行第 7 步。创建、审查技能或 dry-run 仅做本地准备。无额外授权时不建定时任务、不投广告、不发布网站文章、不改主页。

| 用途 | 固定目标 |
|---|---|
| 产品 | [CAYAMA 官网英文目录](https://www.cayamahair.com/products/) |
| Facebook | [Cayama Hair](https://www.facebook.com/cayamahair)，身份键为 cayamahair |
| LinkedIn | [Cayama Hair 管理页](https://www.linkedin.com/company/144286659/admin/dashboard/)，公司 ID 为 144286659 |
| 登记 | social-auto-upload 的工作表1，表格 ID 用项目私有配置，详见[登记规范](references/reporting.md) |
| 受众 | 美国个人消费者，人物场景以欧美成年男性为主 |

脚本使用 Python 3.9+、Pillow 和支持文件锁的 macOS/Linux。命令中 `S` 指安装目录内的 scripts 绝对路径，`ROOT` 指当前项目下的 campaign-runs 绝对路径。运行产物应在技能和公开仓库外。

## 执行

1. **先确认任务。** 正常新任务新建一次运行。用户明确续跑时，直接读取原 manifest、history 和 selection，核对已提交情况，按[发布与恢复](references/publishing.md)跳过已核验平台。不要用新批次覆盖未决提交。live 在生成素材前先按该文档核验两边身份及创建权限。
2. **选品。** 运行 `python3 "$S/scrape_product.py" --mode live --output-root "$ROOT"`，预览改为 `--mode dry-run`。指定产品追加 `--product-url 官网详情页`。把返回的 run_dir 和 manifest 绝对路径分别赋给 `R` 和 `M`。抽选时遍历目录和分页，按规范网址去重，随机审查最多十款。指定产品默认不替换。保留 selection.json、可用的 catalog.json、页面原文和主图。
3. **来源与文案。** 对照 `source/product.html`、`product.json` 和 `content-plan.json`，按[内容与图像审核](references/content-spec.md)逐项核实。用个人体验场景解释电源、控制或计时方式，禁止虚构疗效及见证。分别保存 facebook.txt 和 linkedin.txt。两平台正文沿用无网址格式，产品链接放在执行报告中。
4. **配图。** 按内容规范核实原片来源和社媒使用权，每张成图都要清晰展示真人正确佩戴当款设备，以欧美成年男性为主。优先使用实拍四宫格，只有一张合格佩戴照片时可直接用单图。仅选无需 AI 标识的素材，核对产品结构和佩戴方向，写 evidence/review.json。无合格照片时保留文案，禁止提交。
5. **提交前。** 运行 `python3 "$S/validate_campaign.py" "$M"`。仅在通过后继续。dry-run 停在此处并提供本地路径。更换文案或图片后重新审核。随机任务在首次提交前遇到产品证据冲突或该型号没有合格实拍时，可用 `python3 "$S/scrape_product.py" --retry-from "$M" --reason "具体原因"` 在原台账上换品。指定型号不擅自替换。网络或编辑问题不换品。
6. **发布与核验。** 按[发布与恢复](references/publishing.md)依次执行 Facebook、LinkedIn，每次最终提交前记录永久标记，观察真实帖子并保存链接。结果不明时先核对已发布列表，禁止重复点击。脚本只处理公开采集、文件和状态，社媒发布由已登录浏览器完成。
7. **登记和报告。** 双平台核验后立即按[登记规范](references/reporting.md)生成五个值、查重、写入 Google Sheets 并回读唯一匹配行，记录 reported。执行 `python3 "$S/validate_completion.py" "$M"` 通过才算完整成功。表格失败只修复登记，不重复发帖。中文报告产品链接、选品和跳过原因、两个平台状态与真实帖子链接、表格行号与链接、运行目录及台账。说明任何未核实项。公开仓库只能包含可复用的技能、说明、脚本和测试。

## 本地回归

在技能目录执行 `python3 -m unittest discover -s scripts -v`，无需登录或发帖。
