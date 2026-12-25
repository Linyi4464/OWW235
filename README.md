# OPPO Watch Sport（OWW235）TWRP 3.7.0_11

由 [Stvev25/OWW251-TWRP](https://github.com/Stvev25/OWW251-TWRP) 的 **`crypto-4.1`** 分支
（`a6f49b6`）移植到 OPPO Watch Sport。原树是为 OPPO Watch X2（OWW251）做的，感谢原作者；
Root 方法与交流渠道见文末。

- 机型：OPPO Watch Sport，型号 **OWW235**，固件 **A.81**（`OWW235_11_A.81`，Android 11 / `RKQ1.220916.001.11`）
- 平台：高通 monaco，纯 32 位 arm，eMMC，动态分区在 4 GiB 的 `/super` 内
- TWRP 3.7.0_11（minimal manifest `twrp-11`），带 `/data` 解密（FBE + 硬件包裹密钥 `wrappedkey_v0`）
- 不需要解锁 BL：原厂 vbmeta 链只校验 `boot` / `dtbo`，不校验 `recovery`

## 构建

push 到 `main` / `crypto-4.1` 会自动触发 GitHub Actions；也可以在 Actions 页手动运行，
手动时可选择是否打 crypto 补丁（见下文）。

产物在该次 run 的 Artifacts → `twrp-OWW235-<run>`：

| 文件 | 内容 |
| --- | --- |
| `twrp-OWW235-recovery.img` | 刷入 `recovery` 分区的镜像 |
| `SHA256SUMS` | 镜像的 SHA-256 |
| `verify-report.txt` | CI 对镜像做的校验报告（见下一节） |

CI 在编译完成后会用 `tools/verify_recovery_image.py` 检查镜像，任何一项不过构建就失败：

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
| crypto 补丁 | 从上游分支历史里恢复了 `patches/` 的 4 个补丁（见下） |
| CI | 新增镜像校验步骤；第三方 action 固定到 commit；产物附带 SHA256SUMS 和校验报告 |
| 其它 | 去掉两个文件的 UTF-8 BOM；加 `.gitattributes` 强制 LF（Windows 克隆不再把脚本和补丁变成 CRLF） |

`recovery.fstab` / `twrp.fstab` 的数据行与上游完全相同——已对照 OWW235 原厂 recovery
ramdisk 里的 `recovery.fstab` 逐项核实（/data 为 f2fs + `fileencryption=aes-256-xts:aes-256-cts:v2+emmc_optimized+wrappedkey_v0`，
没有 metadata 加密）。

### 关于 `patches/`

上游在 2026-12-23 把 `patches/` 从仓库里删了（提交说明“按需求删除”），但它仍留在该分支的
历史里（`9f7ae65`）。没有这些补丁，TWRP 11 原版的 crypto 代码会去枚举 `keymaster@4.0`
（本平台 vendor 只声明 `@4.1`），解密不可能工作，枚举失败还会 `CHECK` 崩溃导致反复闪屏。
`crypto-4.1` 这个分支的意义就是解密，所以这里把它们恢复了回来：

| 补丁 | 作用 |
| --- | --- |
| `0001-crypto-keymaster-4.1-direct-and-no-abort.patch` | 直接取 `android.hardware.keymaster@4.1::IKeymasterDevice/default`，不再走会崩的枚举 |
| `0002-crypto-decrypt-flow.patch` | 解密流程改动（默认解用户 0、`upgradeKey` 带空参数重试等） |
| `0003-crypto-hw-wrapped-key.patch` | 硬件包裹密钥（`wrappedkey_v0`）：走 `exportKey` + `FLAG_WRAPPED` 安装 |
| `0004-crypto-keymaster-wait.patch` | 取 keymaster 实例时带重试（最多 20 秒） |

CI 在 `repo sync` 之后用 GNU `patch -p1` 顺序打这 4 个补丁，并检查落点；打不上直接失败。
想要不打补丁的对照构建，在 Actions 页手动运行并取消勾选 `apply_crypto_patches`。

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

恢复原厂 recovery 用同样方式把备份 `dd` 回 `by-name/recovery` 即可。

## 已知限制

- **解密尚未在 OWW235 真机上验证。** 补丁和 crypto 流程来自上游 X2 的实机调通版本，
  本机与之同平台、同一套 vendor 二进制，但 OWW235 上的实际解密结果还需要实测。
  进 TWRP 后可以在终端运行 `twrp-crypto-check.sh`，输出在 `/tmp/crypto-check.log`。
- 原厂系统开机时 `/vendor/bin/install-recovery.sh` 可能会用 `recovery-from-boot.p` 把 recovery
  恢复成原厂；`postrecoveryboot.sh` 会尝试阻止，但 `/vendor` 只读时不一定成功。
- USB / MTP、fastbootd、EDL、备份恢复等行为继承自上游，均未在 OWW235 上验证。

## 致谢

- 设备树与解密流程：[Stvev25/OWW251-TWRP](https://github.com/Stvev25/OWW251-TWRP)（OPPO Watch X2）
- TWRP：[TeamWin](https://github.com/TeamWin)

原作者提供的信息：

- Root 方法：https://www.coolapk.com/feed/75599600?s=YWZiZTZmZmEyYjY3MTBiZzZiMmIyNmQxega1673
- QQ 群：1026923642
- 哔哩哔哩 UID：3546716450064748
