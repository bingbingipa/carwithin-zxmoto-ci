#!/bin/bash
# CarWithin + ZXMOTO(张雪 500RR) 未签名 IPA 构建脚本
# 由 .github/workflows/build-ipa.yml 调用；也可在任意 macOS 上直接跑。
#
# 上游 CarWithin 已内置张雪档位：ZxMotoProfile.fiveInch = 800×400@30 / 4Mbps，
# 输出模式 .zxmoto25（192.168.13.1）/ .zxmoto26（192.168.21.1），
# 所以这里不需要移植协议，只应用 patches/ 下的源码补丁。
set -euo pipefail

UPSTREAM_REPO="${UPSTREAM_REPO:-xmz28/CarWithin}"
UPSTREAM_REF="${UPSTREAM_REF:-8600622466c3a3303a7567604a901c197e16e78f}"
MFI_TAG="${MFI_TAG:-v1.0.10}"
ZSIGN_VER="${ZSIGN_VER:-v1.1.3}"
WORK="$(pwd)"
TMP="${RUNNER_TEMP:-/tmp}"

log() { echo "==== $* ===="; }

log "工具链"
xcodebuild -version
sw_vers

log "拉取上游 $UPSTREAM_REPO @ $UPSTREAM_REF"
rm -rf upstream
git clone --depth 50 "https://github.com/$UPSTREAM_REPO.git" upstream
cd upstream
git checkout "$UPSTREAM_REF" 2>/dev/null || { git fetch --depth 1 origin "$UPSTREAM_REF"; git checkout "$UPSTREAM_REF"; }
git log -1 --oneline

log "应用补丁"
for p in "$WORK"/patches/*.patch; do
  [ -e "$p" ] || continue
  echo "-> $(basename "$p")"
  git apply --verbose "$p"
done
git status --short

log "编译（关闭代码签名）"
xcodebuild \
  -project TDSCarKit.xcodeproj \
  -scheme TDSCarKit \
  -configuration Release \
  -sdk iphoneos \
  -destination 'generic/platform=iOS' \
  -derivedDataPath "$TMP/dd" \
  CODE_SIGNING_ALLOWED=NO \
  CODE_SIGNING_REQUIRED=NO \
  CODE_SIGN_IDENTITY="" \
  CODE_SIGN_ENTITLEMENTS="" \
  DEVELOPMENT_TEAM="" \
  build 2>&1 | tee "$TMP/build.log" | tail -40

log "打包未签名 IPA"
APP="$TMP/dd/Build/Products/Release-iphoneos/TDSCarKit.app"
if [ ! -d "$APP" ]; then
  echo "找不到产物 $APP"
  ls -R "$TMP/dd/Build/Products" || true
  exit 1
fi
cd "$WORK"
rm -rf Payload CarWithin-ZXMOTO-unsigned.ipa
mkdir -p Payload
cp -R "$APP" Payload/
zip -qry CarWithin-ZXMOTO-unsigned.ipa Payload
ls -lh CarWithin-ZXMOTO-unsigned.ipa

log "注入 MFi 三件套（${MFI_TAG}）"
MFI_URL="https://github.com/$UPSTREAM_REPO/releases/download/$MFI_TAG/CarWithin-${MFI_TAG#v}-unsigned.ipa"
curl -fsSL --retry 3 -o "$TMP/mfi.ipa" "$MFI_URL"
rm -rf "$TMP/mfi" && mkdir -p "$TMP/mfi"
unzip -qq "$TMP/mfi.ipa" -d "$TMP/mfi"
SRC_APP="$TMP/mfi/Payload/TDSCarKit.app"
for f in certificate.p7b leaf.cer private.x963; do
  if [ ! -f "$SRC_APP/$f" ]; then echo "上游包缺少 $f"; exit 1; fi
  cp "$SRC_APP/$f" Payload/TDSCarKit.app/
  echo "已注入 $f"
done
rm -f CarWithin-ZXMOTO-unsigned.ipa
zip -qry CarWithin-ZXMOTO-unsigned.ipa Payload

log "自检"
BIN=Payload/TDSCarKit.app/TDSCarKit
/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' Payload/TDSCarKit.app/Info.plist
/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' Payload/TDSCarKit.app/Info.plist
/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' Payload/TDSCarKit.app/Info.plist
otool -f "$BIN" | head -6
echo "补丁命中次数：$(strings -a "$BIN" | grep -c '媒体回连来源' || true)"
unzip -l CarWithin-ZXMOTO-unsigned.ipa | grep -E 'certificate.p7b|leaf.cer|private.x963'

OUTPUTS="CarWithin-ZXMOTO-unsigned.ipa"

log "可选签名"
ENT="$(ls entitlements/*.plist 2>/dev/null | head -1 || true)"
if [ -n "$ENT" ]; then
  echo "用 $ENT 做 ad-hoc 签名"
  curl -fsSL -o "$TMP/zsign.tgz" \
    "https://github.com/zhlynn/zsign/releases/download/$ZSIGN_VER/zsign-macos-arm64.tar.gz"
  mkdir -p "$TMP/zs" && tar xzf "$TMP/zsign.tgz" -C "$TMP/zs"
  ZSIGN="$(find "$TMP/zs" -type f -name zsign | head -1)"
  chmod +x "$ZSIGN"
  if "$ZSIGN" -a -e "$ENT" -o CarWithin-ZXMOTO-signed.ipa CarWithin-ZXMOTO-unsigned.ipa; then
    echo "=== 签名后校验 ==="
    unzip -p CarWithin-ZXMOTO-signed.ipa Payload/TDSCarKit.app/TDSCarKit > "$TMP/signed.bin"
    codesign -dvv "$TMP/signed.bin" 2>&1 | head -8 || true
    codesign -d --entitlements :- "$TMP/signed.bin" 2>/dev/null | head -40 || echo "(entitlements 为空)"
    OUTPUTS="$OUTPUTS CarWithin-ZXMOTO-signed.ipa"
  else
    echo "zsign 失败，只交未签名包"
  fi
else
  echo "没有 entitlements/*.plist，跳过签名"
fi

log "发布到 Release"
shasum -a 256 CarWithin-ZXMOTO-unsigned.ipa
TAG="build-${GITHUB_RUN_NUMBER:-local}"
if [ -n "${GH_TOKEN:-}" ] && [ -n "${GITHUB_REPOSITORY:-}" ]; then
  API="https://api.github.com/repos/$GITHUB_REPOSITORY"
  RELEASE_ID="$(curl -fsSL -X POST "$API/releases" \
    -H "Authorization: Bearer $GH_TOKEN" \
    -H "Accept: application/vnd.github+json" \
    -d "{\"tag_name\":\"$TAG\",\"name\":\"CarWithin ZXMOTO $TAG\",\"body\":\"未签名（可选含 zsign 签名版），基于 CarWithin AGPL-3.0。\"}" \
    | python3 -c 'import json,sys; print(json.load(sys.stdin).get("id",""))' || true)"
  if [ -n "$RELEASE_ID" ]; then
    for f in $OUTPUTS; do
      NAME="$(basename "$f")"
      curl -fsSL -X POST "https://uploads.github.com/repos/$GITHUB_REPOSITORY/releases/$RELEASE_ID/assets?name=$NAME" \
        -H "Authorization: Bearer $GH_TOKEN" \
        -H "Content-Type: application/octet-stream" \
        --data-binary "@$f" > /dev/null && echo "已上传 $NAME"
    done
    echo "Release: https://github.com/$GITHUB_REPOSITORY/releases/tag/$TAG"
  else
    echo "创建 Release 失败，产物留在工作目录"
  fi
else
  echo "本地运行，跳过发布"
fi

log "完成"
ls -lh CarWithin-ZXMOTO-*.ipa 2>/dev/null || true
