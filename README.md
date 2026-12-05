# carwithin-zxmoto-ci

把 [CarWithin](https://github.com/xmz28/CarWithin)（AGPL-3.0）在云端 macOS 上编成**未签名 IPA**，专给张雪 500RR（25/26 款）5 寸仪表用。

**为什么不用移植协议**：上游 CarWithin 已经内置张雪档位——
`ZxMotoOutput.swift` 的 `ZxMotoProfile.fiveInch = 800×400 @30fps @4Mbps`，输出模式 `.zxmoto25`（预设 `192.168.13.1`）/ `.zxmoto26`（`192.168.21.1`），ERYLink/EryaNet 走 TCP 11111 视频 + 11113 控制，包头 `AA BB CC <func> 00 00 00 00 <LE32 长度>`。
所以这里只有一个补丁，不是"移植"，是"修一处回连判定"。

## 补丁做了什么

`patches/0001-zxmoto-media-relax.patch`（2 文件、11 增 3 删）：

1. `App/MediaSockets.swift` —— `MediaTCPListener` accept 之后原本有一句

   ```swift
   guard remote.sin_addr.s_addr == allowed.s_addr, let callback = self.onConnection else { close(client); return }
   ```

   源地址与 RTSP 对端不一致就**静默 close**，一行日志都不打。典型症状：控制链路、SETUP 全绿，但视频端口永远等不到 `视频 TCP 通道已连接`，仪表侧只能重放占位帧。现在改成放行并 `NSLog` 留痕。
2. `App/ReceiverViewController.swift` —— 去掉 500RR 两档菜单后面的「（实验）」字样，纯文案。

## 怎么用

1. 建一个 GitHub 仓库，把本目录（含 `.github/`、`patches/`）推上去，分支 `main`。
2. Actions → `Build unsigned IPA (CarWithin + ZXMOTO 500RR)` → Run workflow。
3. 等 10～20 分钟，Artifact 取 `CarWithin-ZXMOTO-ipa`。
4. 用你自己的签名工具签 `Payload/TDSCarKit.app`，装车。

签之前先确认三件事：

- **MFi 三件套必须在**：`certificate.p7b` / `leaf.cer` / `private.x963`。工作流会从上游 `v1.0.10` 的未签名包里取，缺一个 CarPlay 认证就过不去。
- 不要加 `platform-application`。
- 这个 App **不需要 App Group**（上游没有那段代码）。ZXDash 那个「暂未获得 App Group 权限」是第三方加的门槛，这里天然没有。

## 想让 CI 顺手签好（可选）

默认出未签名包。想让它直接用 [zsign](https://github.com/zhlynn/zsign) 签好：

```bash
mkdir -p entitlements
cp entitlements.example.plist entitlements/carwithin.plist
```

推上去再跑一轮，Artifact 里会多一个 `CarWithin-ZXMOTO-signed.ipa`（ad-hoc + 你那份 entitlements），工作流末尾会用 `codesign -d --entitlements` 把实际写进去的权限打印出来。

`entitlements.example.plist` 只声明了读 Wi-Fi 名称、mDNS 和网络收发四条。**别往里加 `platform-application`**：TrollStore 安装时会强加 `com.apple.private.security.container-required`，两者互斥，装完即闪退。

## 参数

| 项 | 值 |
| --- | --- |
| Bundle ID | `com.hanlinzhou.SameDeviceCarPlayPoC` |
| 最低系统 | iOS 16.0 |
| 上游 pin | `8600622`（2026-12-04，补丁验证过可干净应用） |
| MFi 来源 | 上游 `v1.0.10` release 的 unsigned IPA |
| 编码档位 | 800×400 @30fps，4 Mbit/s（`ZxMotoProfile.fiveInch`） |
| 仪表地址 | 25 款 `192.168.13.1` / 26 款 `192.168.21.1` |

## 自己改代码再出包

```bash
git clone https://github.com/xmz28/CarWithin.git upstream
cd upstream && git checkout 8600622466c3a3303a7567604a901c197e16e78f
# 改代码
git diff -- App TDSCarKit.xcodeproj > ../patches/0002-xxx.patch
```

推上去自动重跑。多个补丁按文件名顺序依次 `git apply`。

## 许可

上游 AGPL-3.0，本仓库补丁同协议，二次分发保留协议与署名。
