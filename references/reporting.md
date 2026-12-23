# 双平台发布后同步 Google Sheets

双平台原帖均已核验的正式任务，必须把同一批次登记在已有的 social-auto-upload 表「工作表1」。仅补登或表格续跑时，从原 manifest 开始，跳过账号切换、选品、素材和社媒提交。单边成功、结果未知、dry-run 都不写在线表。

## 目标和五个值

使用 google-drive:google-sheets 技能和授权连接。项目根目录下与 campaign-runs 同级的 `.lanke-reporting.json` 提供 `spreadsheet_id` 和 `sheet_name`。也支持用环境变量 `LANKE_SHEET_CONFIG` 指向明确指定的本地 JSON 绝对路径。文件只含目标表标识和工作表名，放在公开仓库之外。配置缺失或冲突时不猜测表格，不创建新表。

读取配置指定的表格元数据，核对文件名、可见工作表、实际 sheetId、行数和表头。按下表逐列核对 A1:E1。用命令生成五个字符串，始终使用首次核验时间。

```bash
python3 "$S/validate_completion.py" "$M" --row-only > "$R/evidence/sheet-values.json"
```

| 列 | 表头 | 值 |
|---|---|---|
| A | 域名 | cayamahair.com |
| B | 发布时间 | 两条原帖首次核验时间中的较晚者，上海时区 YYYY-MM-DD HH:mm:ss |
| C | 发布的站内链接 | 不适用（仅社媒） |
| D | Facebook链接 | 当前批次已核验的 Facebook 原帖永久链接 |
| E | LinkedIn链接 | 当前批次已核验的 LinkedIn 原帖永久链接 |

## 查重、写入和核验

1. 分别搜索两条完整链接。对 D:E 按实际网格行数划定范围，分段扫描，单次低于 50,000 格。排除表头，检查返回的扫描行数、截断和分页。遇到跟踪参数等疑似同帖时先核实，不因字符串不同就新增。不要按产品或时间去重。
2. 两条链接都只出现在同一行且五值一致，直接回读该行。单边命中、重复、跨行或值冲突都先停止，禁止覆盖、补第二行或删除原行。
3. 两条链接都不存在时核对表尾相邻行和待写行的实际值、公式、验证及格式。在最后一条记录之后的空白 A:E 用一次 updateCells 写入五值，沿用已有样式，域名及两条帖子链接可点击。写前复查目标行仍为空。不要复制其他品牌的链接，不改表头、列宽或其他行。
4. 立即重读实际的 A:E，确认五值和超链接正确。再次完整搜索两条链接，确认各自唯一且在同一行。断线或结果不明，先查重并核对实际行，不能直接重试写入。
5. 保存原生回读到 `$R/evidence/sheet-readback.json`。填写实际 `spreadsheet_id`、`sheet_name`、数字 `sheet_id`、数字行号 `row`、实际五值数组 `values`、完全匹配数 `matching_rows`、精确查重得到的行号数组 `facebook_rows` 和 `linkedin_rows`。保留查重与单元格证据。不能用待写值替代回读。

```bash
python3 "$S/update_manifest.py" "$M" --channel google_sheet --status reported \
  --evidence "$R/evidence/sheet-readback.json"
python3 "$S/validate_completion.py" "$M"
```

记录失败时使用 `python3 "$S/update_manifest.py" "$M" --channel google_sheet --status blocked --error "实际原因"`，保留原帖成功和历史。报告「双平台已发布，表格待补登」。已登记的成功记录不回退或改写。完成校验通过后报告行号和直接定位该行的链接。
