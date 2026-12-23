# 发布、核验和安全续跑

## 预检

使用已登录的浏览器扩展，按本轮连接列表定位包含目标主页的配置，复用对应标签。重新读取实时页面，不固化连接、标签或元素编号。账号、验证码、权限或已有草稿归属无法确认时保留进度并说明阻塞。不要改用其他品牌或个人账号。

- 在 [Facebook](https://www.facebook.com/cayamahair) 核对地址、Cayama Hair 名称、当前评论身份及创建入口。若显示明确切换到该页的操作，可点击一次并核对弹窗目标后确认，再检查作者。截图或时间线作者本身不足以确认发帖身份。
- 从 [LinkedIn 公司后台](https://www.linkedin.com/company/144286659/admin/dashboard/) 进入公司发布框，核对公司 ID、编辑器作者 Cayama Hair 和面向所有人的受众。侧栏管理员姓名与发帖身份分开核验。

## 逐条执行

先 Facebook 后 LinkedIn。重新检查当前作者，粘贴对应 txt，使用浏览器规定的文件选择器上传本次 social-upload.jpg 一张。检查预览图、完整正文、作者、可见性和平台披露提示。按实际生成方式回应必填问题，记录显示的选项和处理结果。禁止把生成图冒充用户实拍。不要启用广告、跨发至其他账号或自动邀请。

- Facebook 的 /post/create 可能只在右侧预览卡显示完整作者。对 AI 生成的写实产品和人物场景，依[当前帮助中心](https://www.facebook.com/help/7434563519957988/)要求开启本帖的「添加 AI 标签」。不更改公共主页级别的标签。若发布后出现「立即拨打」等附加推广建议，选择「以后再说」并回到时间线核对，不再次点发布。
- LinkedIn 上传时可在图片编辑页补充美式英文替代文字，简述产品、人物和动作，标明 AI 生成的场景。有专用披露要求时另行处理。进入下一页后复核作者和图片。成功提示的「查看动态」可用于定位原帖，去除管理参数后重新打开并确认作者、全局可见性和图文。

紧邻最终提交按钮前执行下列命令，`CH` 取 facebook 或 linkedin。只有本次命令返回成功才点击一次。保留 JPEG 供部分失败时续跑。

```bash
python3 "$S/update_manifest.py" "$M" --channel "$CH" --status pending --submission-started
```

从目标时间线、已发布列表或成功通知打开实际帖子，核对公开作者、正文及图片。记录真实帖子永久链接，避开主页、管理页和追踪参数。不要猜造 URL。将证据写入 `$R/evidence/$CH-public.json`。

| 字段 | 值 |
|---|---|
| author | 观察到的 Cayama Hair 作者名称 |
| identity_id | 字符串，Facebook 用 cayamahair，LinkedIn 用 144286659 |
| observed_at | 带时区 ISO 8601 核验时间，在提交标记与写入核验结果之间 |
| url | 从平台取得并验证的 HTTPS 帖子链接 |
| copy_matched、image_matched | 只有实际对照成功才各记为布尔值 true |
| disclosure | 记录披露选项及实际处理，无提示时明确写明未见提示 |

```bash
python3 "$S/update_manifest.py" "$M" --channel "$CH" --status published \
  --identity-id "$ID" --url "$POST_URL" --evidence "$R/evidence/$CH-public.json"
```

如果平台改变链接格式，必须先查明真实归属，再调整链接规则并补测试。仅有提交提示不能记为已核验。两边均完成后执行完成校验。若需要五列本地台账，运行以下命令。

```bash
python3 "$S/validate_completion.py" "$M" --row-only > "$R/evidence/social-row.json"
```

仅在用户已授权在线登记且指定目标表时，核对表头、域名、上海时间、仅社媒标记和两条链接。在整个已用链接列查重，已存在的唯一匹配行直接回读，两链接均不存在才追加一行并回读。冲突或结果不明先查证，表格重试不重发社媒。在线表标识只留本地。

## 结果不明

记录 `--status blocked --error "具体原因"`，保留提交标记和历史。已经 published 的渠道跳过。有 submission_started_at 却未核验时只做核对，找到对应帖子就按原记录完成核验。无法确认时不要再次提交，也不要重置状态、换产品或删除已有帖子。确有未发证据并需重新提交时，先向用户说明现有状态再决定。尚无提交标记的渠道在明确续跑时沿用原批次和已审核素材。
