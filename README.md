# OPPO Watch Sport（OWW235）TWRP 3.7.0_11

由 [Stvev25/OWW251-TWRP](https://github.com/Stvev25/OWW251-TWRP) 移植到 OPPO Watch Sport。
2026-12-27 起跟随作者在 `main` 上发布的 v4 设计：`patches/` 里 4 个 TWRP 源码补丁（作者自己
恢复的，CI 编译前应用）、5 列 fstab、`fb` 一键切 FastbootD、USB 外设模式强制。原树是为
OPPO Watch X2（OWW251）做的，感谢原作者；Root 方法与交流渠道见文末。

- 机型：OPPO Watch Sport，型号 **OWW235**，固件 **A.81**（`OWW235_11_A.81`，Android 11 / `RKQ1.220916.001.11`）
- 平台：高通 monaco，纯 32 位 arm，eMMC，动态分区在 4 GiB 的 `/super` 内
- TWRP 3.7.0_11（minimal manifest `twrp-11`），crypto 打开；TWRP 源码补丁随 CI 应用（见下）
- 不需要解锁 BL：原厂 vbmeta 链只校验 `boot` / `dtbo`，不校验 `recovery`

## 构建

push 到 `main` / `crypto-4.1` 会自动触发 GitHub Actions，也可以在 Actions 页手动运行。

产物在该次 run 的 Artifacts → `twrp-OWW235-<run>`：

| 文件 | 内容 |
| --- | --- |
| `twrp-OWW235-recovery.img` | 刷入 `recovery` 分区的镜像 |
| `SHA256SUMS` | 镜像的 SHA-256 |
| `verify-report.txt` | CI 对镜像做的校验报告（见下一节） |

CI 在编译完成后会用 `tools/verify_recovery_image.py` 检查镜像，任何一项不过构建就失败
（artifact 名会带 `-UNVERIFIED` 后缀）：

- boot 头与 OWW235 原厂一致（header v2、4096 页、加载地址、cmdline、OS 版本 11.0.0 / 2024-03、含 dtb 与 recovery_dtbo）
- 带 AVB hash footer，vbmeta 参数与 OWW235 原厂 recovery 的 footer 一致：`SHA256_RSA4096`、flags 0、rollback index 1 / location 0
- **签名密钥是 AOSP 测试密钥** `external/avb/test/data/testkey_rsa4096.pem`，且签名用该密钥能验过
- `recovery` 的 hash 描述符与镜像数据吻合；镜像不超过 recovery 分区的 64 MiB

这个脚本只依赖 Python 标准库，本地也能用（不带 `--testkey` 时用内置的密钥指纹判断）：

```sh
python3 tools/verify_recovery_image.py twrp-OWW235-recovery.img --testkey testkey_rsa4096.pem
```

## 为什么必须用测试密钥签名

OWW235 A.81 原厂 `vbmeta` 分区和原厂 `recovery.img` 的 footer，是用 **AOSP 的 AVB 测试密钥**
签的（两者内嵌公钥的模数 SHA-256 都是 `36949b827927c883836897ab67eb01360795186cb81faca37ef7de583a1b65b1`，
与 `testkey_rsa4096.pem` 一致）。ABL 信任的就是这把公钥，所以 TWRP 的 `recovery.img`
也必须用它签。这一点与上游 x2 树的配置相同（`BoardConfig.mk` 的 AVB 一节）。

## 相对上游 `crypto-4.1` 的改动

两台机器同平台（`qcom,msm-id` 0x1e6、`board-id` 0x10022、同一块 RM69090 面板、同一个 FocalTech 触摸），
OWW235 A.81 固件 vendor / system 里的 keymaster、gatekeeper、qseecom 等二进制与上游 prebuilt
**逐字节一致**，所以 crypto 的 prebuilt 和配置原样沿用。改动的只有：

| 项目 | 内容 |
| --- | --- |
| 设备名 | `OWW251` → `OWW235`：路径、`twrp_OWW235.mk`、lunch 目标 `twrp_OWW235-eng`、`ro.twrp.target.devices` |
| 内核 / dtb / recovery_dtbo | 换成 OWW235 A.81 原厂 `recovery.img` 里的三个 section（内核 5.4.210-perf；原厂 `boot.img` 的 kernel / dtb 与之相同）。`recovery_dtbo` 是按 `oplus,project-id` 选的板级覆盖层，必须用本机的 |
| vendor VINTF manifest | 换成 OWW235 A.81 `/vendor/etc/vintf/manifest.xml`（只比 X2 少一个与 crypto 无关的 HAL） |
| 指纹 / 机型 | `OPPO/OWW235/OWW235:11/RKQ1.220916.001.11_A.81.261009234121/01:user/release-keys` |
| 动态分区 | 组上限按实测改成 4294967296；super 里同样只有 system / system_ext / vendor / product（没有 odm） |
| TWRP 源码 | 跟随作者 2026-12-27 的 `main`：`patches/0001–0004`（keymaster@4.1 直连、解密流程调试、硬件包裹密钥、keymaster 等待重试）由 CI 在编译前 `patch -p1` 应用，并为 `watch_mdpi` 主题补一个 fastboot 页面（原主题没有该页面，进 fastbootd 时会报 `Unable to locate page (fastboot)`） |
| CI | 新增镜像校验步骤；第三方 action 固定到 commit；产物附带 SHA256SUMS 和校验报告 |
| 其它 | 去掉两个文件的 UTF-8 BOM；加 `.gitattributes` 强制 LF（Windows 克隆不再把脚本变成 CRLF） |

`recovery.fstab` 的 `/data` 行与作者 2026-12-27 `main` 相同：**5 列**、保留
`fileencryption=aes-256-xts:aes-256-cts:v2+emmc_optimized+wrappedkey_v0` 和 `wrappedkey` 标志、
不写 `keydirectory=`（交给 TWRP 自己找 key，`twrp.fstab` 里保留）。5 列是硬性要求：fs_mgr 的
`ReadDefaultFstab()` 遇到不足 5 列的行就判整份文件失败，TWRP 和 init 都找不到 `/misc`，
BCB 读写全部失效，`adb reboot fastboot` 进不了 fastbootd（2026-12-26 在本机实测确认）。

## 刷入

> ⚠️ 只写 `recovery` 分区，**不要动 boot / vbmeta / super**。刷之前确认手上有原厂 recovery 备份
> （A.81 的 SHA-256 以 `3ebf0da0d324f93b` 开头，64 MiB）。

1. 下载产物，核对 `SHA256SUMS`。
2. 用你现有的临时 root 方式（与备份时相同）取得手表上的 root shell，把镜像 push 到手表。
3. 写入并回读核对：

   ```sh
   sha256sum /data/local/tmp/twrp-OWW235-recovery.img        # 与 SHA256SUMS 一致
   dd if=/data/local/tmp/twrp-OWW235-recovery.img of=/dev/block/bootdevice/by-name/recovery bs=4M
   sync
   sha256sum /dev/block/bootdevice/by-name/recovery           # 回读，应与上面相同
   ```

4. 重启进 recovery（`adb reboot recovery`，或重启时按住组合键）。

恢复原厂 recovery 用同样方式把备份 `dd` 回 `by-name/recovery` 即可；TWRP 里也可以用
`install-twrp.sh` 或 Install → Install Image 重刷（`/recovery` 标了 `flashimg=1`）。

## fastbootd 怎么进

- `adb reboot fastboot`（从 Android；TWRP 从 misc 的 BCB 读 `--fastboot`，进入后
  `postfastboot.sh` 会把 USB 切到 fastboot）。
- 已经在 TWRP 里时：终端执行 `fb`（`sys.usb.config none → configfs → fastboot` 三条切换，
  作者在 X2 上实测有效），或 Reboot 菜单的 Fastboot 项（CI 注入的 fastboot 页面提供了
  Reboot→Fastboot 按钮）。

## 已知限制

- **整套设计（解密 + fastbootd）来自作者在 X2 上的实机验证，在 OWW235 上尚未验证。**
  本机与 X2 同平台、crypto 二进制逐字节一致，作者 2026-12-27 的 v4 就是针对"fstab 读通后
  加密初始化会卡/崩"这条链做的修复（@4.1 直连、拿不到就降级不崩、等服务注册、硬件包裹
  密钥兜底）。进 TWRP 后可以运行 `twrp-crypto-check.sh`，输出在 `/tmp/crypto-check.log`。
- 原厂系统开机时 `/vendor/bin/install-recovery.sh` 会用 `recovery-from-boot.p` 把 recovery
  恢复成原厂（本机已实测确认），所以刷完 TWRP 后要直接 `adb reboot recovery/fastboot`，
  正常重启进一次系统 TWRP 就没了；`postrecoveryboot.sh` 会尝试阻止，但 `/vendor` 只读时不一定成功。
- 补丁里的调试 `printf` 会把 keymaster blob 前若干字节和 appId 十六进制打进 recovery.log
  （作者的调试代码，原样保留）；log-saver 会把它们落到 `/data/local/tmp/`。

## 致谢

- 设备树与 crypto 配置：[Stvev25/OWW251-TWRP](https://github.com/Stvev25/OWW251-TWRP)（OPPO Watch X2）
- TWRP：[TeamWin](https://github.com/TeamWin)

原作者提供的信息：

- Root 方法：https://www.coolapk.com/feed/75599600?s=YWZiZTZmZmEyYjY3MTBiZzZiMmIyNmQxega1673
- QQ 群：1026923642
- 哔哩哔哩 UID：3546716450064748
