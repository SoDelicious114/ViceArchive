# 维护者发版流程

普通使用者只需在软件左下角「设置与软件更新 → 检查更新」中获取新版。完整源码构建方法见 [README](README.md)。

## 发布同一运行库的新版

1. 在 `src/package.json` 增加三段式版本号（例如从 `2.1.0` 升到 `2.1.1`），同步更新 [readme.txt](readme.txt)、[README.md](README.md) 下载地址与版本说明。保持固定启动器 `main.cjs`、目录格式和 Electron 43.3.0 运行库兼容。
2. 在已准备好 Electron 43.3.0 的干净目录运行以下命令（将签名密钥路径替换为存放在仓库外的本机 DPAPI 私钥文件实际路径）：

```powershell
node --test tests/update.cjs
python src/backend/gta6_engine.py --selftest
python package.py
node tools/release.cjs sign "<仓库外本机私钥目录>\ViceArchive-ed25519.dpapi"
```

3. 在隔离环境测试完整 ZIP 便携包与 `.vau` 签名应用更新包，确认启动、未保存修改拦截、Ed25519 签名校验、试启动转正、异常自动回退及「恢复随附版本」均正常。
4. 仅提交可公开且不含任何个人路径/账号标识的源码与说明，推送 `main` 主分支和对应的 `vX.Y.Z` 标签。核对版本号、签名、公钥和 SHA-256 后，在 `SoDelicious114/ViceArchive` 发布正式 GitHub Release，附上三个文件：

| 文件 | 用途 |
| --- | --- |
| `ViceArchive-X.Y.Z-Windows-x64.zip` | 首次安装、更换程序目录、升级运行库或手动恢复 |
| `ViceArchive-X.Y.Z.vau` | 兼容启动器使用的 Ed25519 签名应用热更新包 |
| `SHA256SUMS-X.Y.Z.txt` | 两个发布文件的公开 SHA-256 校验值 |

发布后复查 GitHub 最新正式版的标签、下载链接、`sha256` 摘要及旧版客户端检查更新结果。不要篡改已发布标签或替换同版本附件。

## 密钥与兼容性准则

- 客户端仅内置 Ed25519 公钥（`src/release-key.json`）。签名工具 `tools/release.cjs` 使用当前 Windows 用户的 DPAPI 加密保护私钥（`*.dpapi`）。私钥文件、个人存档、测试数据、凭据和本机私有路径均严禁提交进 Git 仓库。
- 常规版本升级不要重新执行 `init` 生成新密钥，否则旧版客户端无法用内置公钥验证新版 `.vau` 签名。
- 更新启动器 `main.cjs`、升级 Electron 运行库或更换信任公钥时，仅发布完整便携 ZIP 包，提示用户重新解压；此类跨运行库版本不提供旧格式更新包。
