# mange-plugin-center

mange 的官方插件中心。**每个目录 = 一个插件**，根目录 `index.json` 是核心 `/api/plugins/registry` 的注册索引。

## 已收录

| 目录 | 插件 | 能力 | 说明 |
|---|---|---|---|
| `bookmark/` | Kindle 书签 | reader_action | 标注时记录章节、页码与全书百分比，列表一眼看到读到哪了；可加备注 |
| `cinema/` | 剧场朗读 | reader_action | 剧场模式：逐气泡定位放大 + TTS 朗读 + 字幕 + 自动翻页；环境变量 CINEMA_VISION_URL（或 AI_DESCRIBE_URL）配视觉 AI 识别气泡台词，未配置走网格导览无声放映 |

## 安装方式

1. 在 mange「插件」页填入索引：
   `https://github.com/strange-dragon/mange-plugin-center/raw/main/index.json`
2. 点「拉取」→「安装」。核心会下载 `packs/` 里的 zip 包并解压到插件目录。

或手动：把 `bookmark/` 目录整个拷到 mange 的 `plugins/` 下重启。

## 提交新插件

- 新建目录，内含 `manifest.toml` + 可执行 `bridge.py`（协议 v1，Unix socket NDJSON）
- `manifest.toml` 的 `[plugin]` 段：id / name / kind / version / protocol_version / capabilities / entry
- 在 `index.json` 追加条目，`url` 指向 `packs/<id>-<version>.zip`（zip 根含 manifest.toml）
- 插件数据一律写在自己目录的 `data/` 下
