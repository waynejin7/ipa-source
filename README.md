# Wayne 的 IPA 源

AltStore / 全能签格式的软件源，聚合我 Star 的几个 iOS 项目的官方 GitHub Release IPA，方便在全能签里直接更新。IPA 不在本仓库托管，下载直链指向各项目自己的 Release。

## 添加源

全能签 → 资源 → 软件源 → 添加：

```
https://raw.githubusercontent.com/waynejin7/ipa-source/main/source.json
```

## 收录

| App | 上游仓库 |
| --- | --- |
| SimpleLive | waynejin7/art_simple_live（我的 fork） |
| NeoMusic | Fab1e2000/NeoMusic |
| Hentai-Park | twobirdsfly/Hentai-Park |
| MeloX | youshen2/MeloX |
| HGhubX | zxsos/HGhubX |
| GestaltX | huami1314/GestaltX |
| Bangumi | czy0729/Bangumi |
| Animeko | open-ani/animeko |
| TauriTavern | Darkatse/TauriTavern |

## 更新机制

GitHub Actions 每天北京时间 04:17 跑 `scripts/update_source.py`：查各上游最新正式 Release 的 IPA，新版出现时下载一次读 Info.plist 的真实包名/版本号并提取图标，更新 `source.json`。收录列表在 `apps.json` 里改；2026-12-30 之后新 Star 的项目只要正式 Release 带 IPA，脚本会自动发现并补进源（排除名单也在 `apps.json`）。
